import json
from pathlib import Path

import numpy as np
import pytest

from pipeline import clusterlib
from pipeline.build_artifacts import BIO_CHARS, SNIPPET_CHARS, build, cut, make_version, size_report
from pipeline.galaxy_model import GalaxyModel
from pipeline.index_format import read_centroids, read_index, read_meta_record
from pipeline.search import two_stage_search

FIXTURE = Path(__file__).parent / "fixtures" / "creators_small.json"
K, DIM = 3, 16


@pytest.fixture
def built(tmp_path):
    recs = json.loads(FIXTURE.read_text(encoding="utf-8"))
    # make one bio very long, with multi-byte characters near both caps
    recs[2]["description"] = ("ねくろ " * 300) + "🎮" * 50
    records = {r["id"]: r for r in recs}
    ids = [r["id"] for r in recs]
    rng = np.random.default_rng(0)
    X = rng.normal(size=(len(ids), DIM)).astype(np.float32)
    X /= np.linalg.norm(X, axis=1, keepdims=True)
    labels = np.array([i % K for i in range(len(ids))], dtype=np.int32)  # interleaved, not sorted
    centroids = np.stack([X[labels == c].mean(axis=0) for c in range(K)])
    centroids /= np.linalg.norm(centroids, axis=1, keepdims=True)
    keys = ["c001", "c002", "c004"]
    registry = {"next_key": 5, "clusters": {
        "c001": {"name": "Gaming", "colour": "#ff0000", "source": "seed", "active": True},
        "c002": {"name": "a · b · c", "colour": "#00ff00", "source": "placeholder", "active": True},
        "c003": {"name": "Old", "colour": "#0000ff", "source": "seed", "active": False},
        "c004": {"name": "Music", "colour": "#ffff00", "source": "seed", "active": True},
    }}
    model = GalaxyModel(
        meta={"cluster_keys": keys, "embedding_model": "fake", "silhouette": 0.1},
        centroids=centroids.astype(np.float32), ids=ids, hashes=["h"] * len(ids), labels=labels,
        xy2=rng.normal(size=(len(ids), 2)).astype(np.float32),
        xyz3=rng.normal(size=(len(ids), 3)).astype(np.float32),
        neighbors=clusterlib.top_neighbors(X, 5), registry=registry,
    )
    out = build(records, X, model, {"c002": "Owner Named"}, tmp_path, "20261118-000000-abcdef12")
    return out, records, X, model


def load(out, name):
    return json.loads((out / name).read_text(encoding="utf-8"))


def test_every_id_once_in_nodes_with_valid_cluster(built):
    out, records, _, _ = built
    nodes = load(out, "nodes.json")
    assert sorted(nodes["id"]) == sorted(records) and len(set(nodes["id"])) == len(records)
    columns = {k: v for k, v in nodes.items() if not k.startswith("alias") and k != "removed"}
    assert {len(v) for v in columns.values()} == {len(records)}
    clusters = load(out, "clusters.json")
    assert all(0 <= c < len(clusters) for c in nodes["cluster"])
    assert all(v == round(v, 3) for v in nodes["x2"])


def test_same_title_pair_both_present_as_distinct_ids(built):
    out, records, _, _model = built
    nodes = load(out, "nodes.json")
    titles = dict(zip(nodes["id"], nodes["title"], strict=True))
    assert titles["fandom_449281"] == "TARGET" and titles["fandom_372805"] == "Target"
    meta = (out / "worker" / "meta.bin").read_bytes()
    meta_ids = [read_meta_record(meta, r)["id"] for r in range(len(records))]
    assert "fandom_449281" in meta_ids and "fandom_372805" in meta_ids


def test_neighbors_are_known_ids(built):
    out, records, _, _ = built
    nb = load(out, "neighbors.json")
    assert set(nb) == set(records)
    assert all(v in records and v != rid for rid, vs in nb.items() for v in vs)


def test_clusters_use_owner_names_leaders_and_ids(built):
    out, _, _, _model = built
    clusters = load(out, "clusters.json")
    assert [c["key"] for c in clusters] == ["c001", "c002", "c004"]
    assert [c["name"] for c in clusters] == ["Gaming", "Owner Named", "Music"]
    assert sum(c["size"] for c in clusters) == 12
    nodes = load(out, "nodes.json")
    cl_of = dict(zip(nodes["id"], nodes["cluster"], strict=True))
    for pos, c in enumerate(clusters):
        assert cl_of[c["leader_id"]] == pos


def test_index_rows_match_cluster_offsets_and_meta(built):
    out, records, X, model = built
    idx = read_index(out / "worker" / "index.bin")
    meta = (out / "worker" / "meta.bin").read_bytes()
    clusters = load(out, "clusters.json")
    assert idx.offsets.tolist() == [0, 4, 8, 12]
    pos = {rid: i for i, rid in enumerate(model.ids)}
    for c in range(K):
        for r in range(idx.offsets[c], idx.offsets[c + 1]):
            rec = read_meta_record(meta, r)
            assert model.labels[pos[rec["id"]]] == c
            assert rec["cluster"] == clusters[c]["name"]
            assert rec["url"] == records[rec["id"]]["url"]
            # row r's vector is that id's vector
            approx = idx.q[r].astype(np.float32) * idx.scales[r] / 127
            assert np.allclose(approx, X[pos[rec["id"]]], atol=0.02)
    man = load(out, "worker/index_manifest.json")
    assert man == {"version": "20261118-000000-abcdef12", "n": 12, "dim": DIM, "k": K, "model": "fake", "aliases": []}
    assert read_centroids(out / "worker" / "centroids.bin").shape == (K, DIM)


def test_exact_copy_query_is_top1(built):
    out, _, X, model = built
    idx = read_index(out / "worker" / "index.bin")
    cents = read_centroids(out / "worker" / "centroids.bin")
    meta = (out / "worker" / "meta.bin").read_bytes()
    for i, rid in enumerate(model.ids):
        hits = two_stage_search(X[i], cents, idx, k=1, probe_min=1, min_candidates=1, max_probe=K)
        assert read_meta_record(meta, hits[0][0])["id"] == rid


def test_bio_caps_and_details(built):
    out, records, _, _ = built
    clusters = load(out, "clusters.json")
    seen = {}
    for c in clusters:
        seen.update(load(out, f"details/cluster_{c['key']}.json"))
    assert set(seen) == set(records)
    long_bio = seen["fandom_500338"]["bio"]
    assert len(long_bio) <= BIO_CHARS and long_bio.endswith("…")
    long_bio.encode("utf-8")  # whole characters only
    assert all(d["source_url"] for d in seen.values())
    assert seen["fandom_106"]["youtube_url"] is None
    meta = (out / "worker" / "meta.bin").read_bytes()
    snippets = [read_meta_record(meta, r)["snippet"] for r in range(12)]
    assert max(len(s) for s in snippets) <= SNIPPET_CHARS


def test_cut_word_boundary_and_short_text():
    assert cut("short  text\n here", 50) == "short text here"
    s = cut("alpha beta gamma delta epsilon", 14)
    assert s == "alpha beta…" and len(s) <= 14
    assert cut(None, 10) == ""
    assert len(cut("x" * 100, 10)) == 10


def test_manifest_sizes_match_disk(built):
    out, *_ = built
    man = load(out, "manifest.json")
    assert man["files"] and "manifest.json" not in man["files"]
    for rel, size in man["files"].items():
        assert (out / rel).stat().st_size == size
    assert man["creators"] == 12 and man["clusters"] == 3
    assert man["attribution"]["license"] == "CC BY-SA 3.0"
    rep = size_report(out)
    assert rep["worker"][0] == sum(s for r, s in man["files"].items() if r.startswith("worker/"))


def test_version_format_and_no_overwrite(built, tmp_path):
    out, records, X, model = built
    from datetime import UTC, datetime

    assert make_version("abcdef1234", datetime(2026, 11, 18, 1, 2, 3, tzinfo=UTC)) == "20261118-010203-abcdef12"
    with pytest.raises(FileExistsError):
        build(records, X, model, {}, out.parent, out.name)


def test_details_pass_through_missing_flag(tmp_path, built):
    _, records, X, model = built
    records = {k: dict(v) for k, v in records.items()}
    flagged = model.ids[1]
    records[flagged]["missing_from_wiki_since"] = "2026-12-01"
    out2 = build(records, X, model, {}, tmp_path / "again", "20261118-000001-abcdef12")
    details = {}
    for f in (out2 / "details").glob("*.json"):
        details.update(json.loads(f.read_text(encoding="utf-8")))
    assert details[flagged]["missing_from_wiki_since"] == "2026-12-01"
    assert all("missing_from_wiki_since" not in d for rid, d in details.items() if rid != flagged)


def test_attribution_has_license_url(built):
    att = load(built[0], "manifest.json")["attribution"]
    # fandom.com/licensing: "Creative Commons Attribution-Share Alike License 3.0 (Unported)" (owner, 2026-11-22)
    assert att["license"] == "CC BY-SA 3.0"
    assert att["license_url"] == "https://creativecommons.org/licenses/by-sa/3.0/"


def test_manifest_has_no_chat_key_without_a_worker_url(built):
    out, *_ = built
    assert "chat" not in load(out, "manifest.json")


def test_manifest_chat_url_and_topic_words(tmp_path, built):
    _, records, X, model = built
    out = build(records, X, model, {}, tmp_path / "chat", "20261118-000002-abcdef12",
                chat_url="https://x.workers.dev", topic_words=["Minecraft", "Pokémon", "music"])
    assert load(out, "manifest.json")["chat"] == {"url": "https://x.workers.dev/api/chat"}
    # folded the way worker/src/names.ts foldName folds titles
    assert load(out, "worker/index_manifest.json")["topic_words"] == ["minecraft", "music", "pokemon"]


def _build_with(tmp_path, built, edits, name="x"):
    _, records, X, model = built
    records = {k: dict(v) for k, v in records.items()}
    for rid, patch in edits.items():
        records[rid].update(patch)
    return build(records, X, model, {}, tmp_path / name, f"20261118-0000{len(name):02d}-abcdef12")


def _all_details(out):
    details = {}
    for f in (out / "details").glob("*.json"):
        details.update(json.loads(f.read_text(encoding="utf-8")))
    return details


CH = lambda name, status="live": {"name": name, "url": f"https://www.youtube.com/@{name}", "thumbnail": None, "status": status}


def test_details_carry_channels_and_status(tmp_path, built):
    chans = [CH("Alpha"), CH("Beta", "deleted")]
    out = _build_with(tmp_path, built, {"fandom_102": {"channels": chans}})
    d = _all_details(out)
    assert d["fandom_102"]["channels"] == chans and d["fandom_102"]["wiki_status"] == "live"
    assert "deleted_seen" not in d["fandom_102"]
    assert d["fandom_103"]["channels"] == [] and d["fandom_103"]["wiki_status"] == "live"  # seed-era defaults


def test_deleted_source_is_archive_link(tmp_path, built):
    out = _build_with(tmp_path, built, {"fandom_103": {
        "url": "https://youtube.fandom.com/wiki/SDomingo", "wiki_status": "deleted", "deleted_seen": "2026-12-20"}})
    d = _all_details(out)["fandom_103"]
    assert d["source_url"] == "https://web.archive.org/web/https://youtube.fandom.com/wiki/SDomingo"
    assert d["wiki_status"] == "deleted" and d["deleted_seen"] == "2026-12-20"
    assert _all_details(out)["fandom_102"]["source_url"].startswith("https://youtube.fandom.com/")


def test_nodes_removed_and_aliases(tmp_path, built):
    out = _build_with(tmp_path, built, {
        "fandom_102": {"channels": [CH("Minecraft Builder"), CH("Brick Man"), CH("Brick Man"), CH("Blöck Pal")]},
        "fandom_101": {"channels": [CH("Other")]},
        "fandom_103": {"wiki_status": "deleted", "deleted_seen": "2026-12-20"},
    })
    nodes = load(out, "nodes.json")
    assert nodes["removed"] == [nodes["id"].index("fandom_103")]
    # title == channel name -> no alias; duplicates collapse; rows ascending then channel order
    assert nodes["alias_row"] == [3, 4, 4]
    assert nodes["alias"] == ["Other", "Brick Man", "Blöck Pal"]


def test_worker_aliases_use_meta_row_order(tmp_path, built):
    out = _build_with(tmp_path, built, {
        "fandom_102": {"channels": [CH("Brick Man")]},
        "fandom_101": {"channels": [CH("Other"), CH("Another")]},
    })
    aliases = load(out, "worker/index_manifest.json")["aliases"]
    meta = (out / "worker" / "meta.bin").read_bytes()
    assert [a[1] for a in aliases] == ["Other", "Another", "Brick Man"]
    assert [a[0] for a in aliases] == sorted(a[0] for a in aliases)
    owner = {a[1]: read_meta_record(meta, a[0])["id"] for a in aliases}
    assert owner == {"Other": "fandom_101", "Another": "fandom_101", "Brick Man": "fandom_102"}
    nodes = load(out, "nodes.json")
    assert nodes["alias_row"] != [a[0] for a in aliases]  # nodes rows differ from worker rows here


def test_manifest_counts_removed(tmp_path, built):
    out = _build_with(tmp_path, built, {"fandom_103": {"wiki_status": "deleted"}})
    assert load(out, "manifest.json")["removed"] == 1
    assert load(built[0], "manifest.json")["removed"] == 0


def test_manifest_records_layout(tmp_path, built):
    out, records, X, model = built
    assert load(out, "manifest.json")["layout"] is None
    layout = {"method": "tsne", "perplexity": 30, "metric": "cosine", "lineage": "L1", "cold": True}
    model.meta["layout"] = layout
    out2 = build(records, X, model, {}, tmp_path / "lay", "20261118-000003-abcdef12")
    assert load(out2, "manifest.json")["layout"] == layout


def test_build_writes_connections(tmp_path, built):
    _, records, X, model = built
    a, b = model.ids[:2]
    out = build(records, X, model, {}, tmp_path / "c", "20261118-000001-abcdef12",
                connections={a: [[b, 3], ["ghost", 1]], "ghost": [[a, 1]], b: [[a, 2]]})
    assert load(out, "connections.json") == {a: [[b, 3]], b: [[a, 2]]}
    assert "connections.json" in load(out, "manifest.json")["files"]


def test_connections_only_for_live_creators(tmp_path, built):
    _, records, X, model = built
    a, b, c = model.ids[:3]
    records = {k: dict(v) for k, v in records.items()}
    records[c]["wiki_status"] = "deleted"
    out = build(records, X, model, {}, tmp_path / "live", "20261118-000004-abcdef12",
                connections={a: [[b, 3], [c, 1]], b: [[a, 3], [c, 1]], c: [[a, 1]]})  # fmt: skip
    assert load(out, "connections.json") == {a: [[b, 3]], b: [[a, 3]]}


def test_build_without_connections_file(tmp_path, built):
    out = _build_with(tmp_path, built, {}, name="nc")
    assert load(out, "connections.json") == {}
    assert "connections.json" in load(out, "manifest.json")["files"]


def test_detail_carries_hung_out_quotes(tmp_path, built):
    _, records, X, model = built
    a, b, c = model.ids[:3]
    records = {k: dict(v) for k, v in records.items()}
    records[c]["wiki_status"] = "deleted"
    q = {"page": "P", "url": "https://w/P", "text": "they met"}
    out = build(records, X, model, {}, tmp_path / "q", "20261118-000005-abcdef12",
                quotes={a: {b: [q], c: [q]}, b: {a: [q]}, c: {a: [q]}})
    d = _all_details(out)
    assert d[a]["hung_out"] == {b: [q]}  # the removed creator's quote is dropped
    assert d[b]["hung_out"] == {a: [q]}
    assert "hung_out" not in d[c]
    other = next(i for i in model.ids if i not in (a, b, c))
    assert "hung_out" not in d[other]
