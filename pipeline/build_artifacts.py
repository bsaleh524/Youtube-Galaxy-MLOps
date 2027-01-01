"""Build one versioned set of site + Worker files from the current snapshot, embeddings and model.

    uv run python -m pipeline.build_artifacts [--out data/artifacts/galaxy]

Writes data/artifacts/galaxy/<version>/ (version = YYYYMMDD-HHMMSS-<first 8 hex of the
embeddings sha256>):

    manifest.json              version, built_at, counts, model, metrics, attribution, inputs
                               (what it was built from; `make pipeline` skips if unchanged), files + sizes
    nodes.json                 columnar {id, title, cluster, x2, y2, x3, y3, z3, removed,
                               alias_row, alias}; cluster = position in clusters.json; removed = rows of
                               wiki-deleted creators; alias_row/alias = channel names that differ from the title
    neighbors.json             {id: [10 ids]}
    connections.json           {id: [[id, level 1-3]]} "hung out with" links, strongest first (creators with >= 1 only)
    clusters.json              [{key, name, colour, size, leader_id, cx2, cy2, cx3, cy3, cz3}]
    details/cluster_<key>.json {id: {bio, source_url, youtube_url, thumbnail,
                               channels, wiki_status, deleted_seen?,
                               hung_out?: {other id: [{page, url, text}]}}}
    worker/index.bin, centroids.bin, meta.bin, index_manifest.json   (pipeline/index_format.py)

Everything references creators by id; no consumer should rely on row order. Owner names in
data/cluster_names.json are overlaid on the registry, so a rename needs only a rebuild.
The last stdout line is a JSON summary; a size table goes to stderr.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import shutil
import sys
import unicodedata
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from pipeline import clusterlib
from pipeline.galaxy_model import GalaxyModel
from pipeline.index_format import IndexData, quantize_rows, write_centroids, write_index, write_meta
from pipeline.name_lookup import fold_name
from pipeline.snapshot import with_defaults

BIO_CHARS = 500
SNIPPET_CHARS = 400
WORKER_WARN_BYTES = 20 * 1000 * 1000  # issue #1: CPU tail grows with bundle size
WORKER_MAX_BYTES = 60 * 1024 * 1024  # Workers Free script limit is 64 MiB uncompressed
ATTRIBUTION = {
    "source": "YouTube Wiki (Fandom)",
    "source_url": "https://youtube.fandom.com/",
    # https://www.fandom.com/licensing: "Creative Commons Attribution-Share Alike License 3.0 (Unported)"
    # (read by the owner 2026-11-22; Fandom blocks automated fetches of that page).
    "license": "CC BY-SA 3.0",
    "license_url": "https://creativecommons.org/licenses/by-sa/3.0/",
    "note": "Creator text comes from the YouTube Wiki; each creator links its source page.",
}


def cut(text: str | None, limit: int) -> str:
    """Collapse whitespace; if longer than limit, cut on a word boundary and end with '…'."""
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= limit:
        return text
    head = text[: limit - 1]
    space = head.rfind(" ")
    if space > limit // 2:
        head = head[:space]
    return head.rstrip(" ,;:-") + "…"


def fold_word(w: str) -> str:
    """Fold like worker/src/names.ts foldName for a single word: NFKD, drop marks, lowercase."""
    return "".join(c for c in unicodedata.normalize("NFKD", w) if not unicodedata.combining(c)).lower()


def make_version(embeddings_sha256: str, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    return f"{now.strftime('%Y%m%d-%H%M%S')}-{embeddings_sha256[:8]}"


def _dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


ARCHIVE_PREFIX = "https://web.archive.org/web/"


def _aliases(r: dict) -> list[str]:
    """Channel names worth searching by: fold differs from the title's, one per fold, channel order."""
    seen = {fold_name(r["title"])}
    out = []
    for ch in r["channels"]:
        f = fold_name(ch["name"])
        if f not in seen:
            seen.add(f)
            out.append(ch["name"])
    return out


def _detail(r: dict, hung_out: dict | None = None) -> dict:
    deleted = r["wiki_status"] == "deleted"
    d = {
        "bio": cut(r.get("description"), BIO_CHARS),
        "source_url": ARCHIVE_PREFIX + r["url"] if deleted else r["url"],
        "youtube_url": r.get("youtube_url"),
        "thumbnail": r.get("thumbnail"),
        "channels": r["channels"],
        "wiki_status": r["wiki_status"],
    }
    if r.get("deleted_seen"):
        d["deleted_seen"] = r["deleted_seen"]
    if r.get("missing_from_wiki_since"):  # page vanished from the wiki; kept and flagged (issue #4)
        d["missing_from_wiki_since"] = r["missing_from_wiki_since"]
    if hung_out:
        d["hung_out"] = hung_out
    return d


def _round(a: np.ndarray) -> list[float]:
    return [round(float(v), 3) for v in a]


def build(
    records: dict[str, dict],
    X: np.ndarray,
    model: GalaxyModel,
    owner_names: dict[str, str],
    out_root: Path,
    version: str,
    inputs: dict | None = None,
    chat_url: str | None = None,
    topic_words: list[str] | None = None,
    connections: dict[str, list[list]] | None = None,
    quotes: dict[str, dict[str, list[dict]]] | None = None,
) -> Path:
    """Write <out_root>/<version>/ atomically and return it.

    chat_url (the Worker's base URL) adds `chat.url` to manifest.json, which turns on the site's
    chat panel. topic_words go into the Worker's index_manifest.json: titles equal to one of them
    never count as creator names in the chat's name lookup (worker/src/names.ts)."""
    ids = model.ids
    records = {rid: with_defaults(r) for rid, r in records.items()}  # seed-era snapshots lack channels
    missing = [rid for rid in ids if rid not in records]
    if missing:
        raise ValueError(f"{len(missing)} model ids missing from the snapshot (e.g. {missing[0]})")
    if len(X) != len(ids):
        raise ValueError(f"embeddings have {len(X)} rows but the model has {len(ids)} ids")
    if model.registry is None or not all(model.meta.get("cluster_keys") or [None]):
        raise ValueError("model has no cluster keys/registry; run `pipeline.cluster --mode fit` first")

    keys = model.meta["cluster_keys"]
    k = len(keys)
    labels = np.asarray(model.labels)
    reg = model.registry["clusters"]
    leaders = clusterlib.leaders(X, labels, model.centroids)

    out_root = Path(out_root)
    final = out_root / version
    tmp = out_root / f".{version}.tmp"
    if final.exists():
        raise FileExistsError(final)
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    try:
        clusters = []
        for c, key in enumerate(keys):
            members = labels == c
            size = int(members.sum())
            centre = (
                [*_round(model.xy2[members].mean(axis=0)), *_round(model.xyz3[members].mean(axis=0))]
                if size
                else [None] * 5
            )
            clusters.append({
                "key": key,
                "name": owner_names.get(key, reg[key]["name"]),
                "colour": reg[key]["colour"],
                "size": size,
                "leader_id": ids[leaders[c]] if c in leaders else None,
                **dict(zip(("cx2", "cy2", "cx3", "cy3", "cz3"), centre, strict=True)),
            })
        _dump(tmp / "clusters.json", clusters)

        removed = [i for i, rid in enumerate(ids) if records[rid]["wiki_status"] == "deleted"]
        alias_pairs = [(i, name) for i, rid in enumerate(ids) for name in _aliases(records[rid])]
        _dump(tmp / "nodes.json", {
            "id": list(ids),
            "title": [records[rid]["title"] for rid in ids],
            "cluster": labels.astype(int).tolist(),
            "x2": _round(model.xy2[:, 0]),
            "y2": _round(model.xy2[:, 1]),
            "x3": _round(model.xyz3[:, 0]),
            "y3": _round(model.xyz3[:, 1]),
            "z3": _round(model.xyz3[:, 2]),
            "removed": removed,
            "alias_row": [i for i, _ in alias_pairs],
            "alias": [name for _, name in alias_pairs],
        })
        _dump(tmp / "neighbors.json", {rid: [ids[j] for j in model.neighbors[i]] for i, rid in enumerate(ids)})

        known = {rid for rid in ids if records[rid]["wiki_status"] == "live"}  # no links to removed creators
        _dump(tmp / "connections.json", {
            cid: kept
            for cid, others in (connections or {}).items()
            if cid in known and (kept := [[o, lv] for o, lv in others if o in known])
        })
        live_quotes = {
            cid: kept
            for cid, by_other in (quotes or {}).items()
            if cid in known and (kept := {o: q for o, q in by_other.items() if o in known and q})
        }

        for c, key in enumerate(keys):
            _dump(tmp / "details" / f"cluster_{key}.json", {
                ids[i]: _detail(records[ids[i]], live_quotes.get(ids[i])) for i in np.flatnonzero(labels == c)
            })

        # Worker: rows grouped by cluster (stable within a cluster), meta in the same row order.
        order = np.argsort(labels, kind="stable")
        offsets = np.zeros(k + 1, dtype=np.uint32)
        offsets[1:] = np.cumsum(np.bincount(labels, minlength=k))
        worker_row = {int(i): w for w, i in enumerate(order)}
        worker_aliases = sorted(([worker_row[i], name] for i, name in alias_pairs), key=lambda a: a[0])  # stable
        q, scales = quantize_rows(X[order])
        w = tmp / "worker"
        w.mkdir()
        write_index(w / "index.bin", IndexData(q, scales, offsets))
        write_centroids(w / "centroids.bin", model.centroids.astype(np.float32))
        write_meta(w / "meta.bin", [
            {
                "id": ids[i],
                "title": records[ids[i]]["title"],
                "cluster": clusters[labels[i]]["name"],
                "url": records[ids[i]]["url"],
                "snippet": cut(records[ids[i]].get("description"), SNIPPET_CHARS),
            }
            for i in order
        ])
        _dump(w / "index_manifest.json", {
            "version": version, "n": len(ids), "dim": int(X.shape[1]), "k": k,
            "model": model.meta["embedding_model"],
            "aliases": worker_aliases,
            **({"topic_words": sorted({fold_word(w) for w in topic_words})} if topic_words else {}),
        })

        files = {
            p.relative_to(tmp).as_posix(): p.stat().st_size for p in sorted(tmp.rglob("*")) if p.is_file()
        }
        _dump(tmp / "manifest.json", {
            "version": version,
            "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "creators": len(ids),
            "removed": len(removed),
            "clusters": sum(c["size"] > 0 for c in clusters),
            "embedding_model": model.meta["embedding_model"],
            "layout": model.meta.get("layout"),
            "metrics": {
                "silhouette": model.meta.get("silhouette"),
                "sizes": clusterlib.size_stats(labels, k),
            },
            "attribution": ATTRIBUTION,
            **({"chat": {"url": f"{chat_url.rstrip('/')}/api/chat"}} if chat_url else {}),
            "inputs": inputs or {},
            "files": files,
        })
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    os.rename(tmp, final)
    return final


def size_report(build_dir: Path) -> dict:
    rows, site, worker = [], [0, 0], [0, 0]
    for p in sorted(Path(build_dir).rglob("*")):
        if not p.is_file():
            continue
        data = p.read_bytes()
        raw, gz = len(data), len(gzip.compress(data, 6))
        rel = p.relative_to(build_dir).as_posix()
        tot = worker if rel.startswith("worker/") else site
        tot[0] += raw
        tot[1] += gz
        if not rel.startswith("details/"):
            rows.append((rel, raw, gz))
    n_details = sum(1 for _ in (Path(build_dir) / "details").glob("*.json"))
    return {"files": rows, "details_files": n_details, "site": site, "worker": worker}


def _mb(b: int) -> str:
    return f"{b / 1e6:8.2f} MB"


def print_sizes(rep: dict) -> None:
    out = sys.stderr
    print(f"{'file':34} {'raw':>11} {'gzip':>11}", file=out)
    for rel, raw, gz in rep["files"]:
        print(f"{rel:34} {_mb(raw)} {_mb(gz)}", file=out)
    print(f"{'(details/: ' + str(rep['details_files']) + ' files, in site total)':34}", file=out)
    print(f"{'SITE total':34} {_mb(rep['site'][0])} {_mb(rep['site'][1])}", file=out)
    print(f"{'WORKER bundle total':34} {_mb(rep['worker'][0])} {_mb(rep['worker'][1])}", file=out)


def main(argv: list[str] | None = None) -> int:
    from pipeline.config import load_settings
    from pipeline.embed import load_embeddings
    from pipeline.galaxy_model import load_model
    from pipeline.snapshot import load_current

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=None, help="default: <DATA_DIR>/artifacts/galaxy")
    a = ap.parse_args(argv)
    settings = load_settings()
    out = a.out or settings.data_dir / "artifacts" / "galaxy"

    X, ids, rows = load_embeddings(settings.data_dir / "embeddings")
    model = load_model(settings.data_dir / "model" / "galaxy")
    if model.meta.get("embeddings_sha256") != rows["embeddings_sha256"] or model.ids != ids:
        ap.error("model is out of date with the embeddings; run `python -m pipeline.cluster` first")
    all_records = load_current(settings.data_dir / "raw")[0]
    records = {r["id"]: r for r in all_records}
    names_file = settings.data_dir / "cluster_names.json"
    owner = json.loads(names_file.read_text(encoding="utf-8")) if names_file.exists() else {}

    conn_file = settings.data_dir / "connections" / "current.json"
    connections = quotes = None
    if conn_file.exists():
        from pipeline.connections import connection_lists, quotes_by_creator

        edges = json.loads(conn_file.read_text(encoding="utf-8"))["edges"]
        connections = connection_lists(edges, {rid: r["title"] for rid, r in records.items()})
        quotes = quotes_by_creator(edges, records)

    version = make_version(rows["embeddings_sha256"])
    from pipeline.run import current_inputs
    from pipeline.textprep import protected_words

    path = build(records, X, model, owner, out, version, inputs=current_inputs(settings.data_dir),
                 chat_url=settings.worker_url, topic_words=sorted(protected_words(all_records)), connections=connections, quotes=quotes)
    rep = size_report(path)
    print_sizes(rep)
    if rep["worker"][0] > WORKER_MAX_BYTES:
        print(f"ERROR: Worker bundle {rep['worker'][0]} bytes exceeds {WORKER_MAX_BYTES}", file=sys.stderr)
        return 1
    if rep["worker"][0] > WORKER_WARN_BYTES:
        print("WARNING: Worker bundle over 20 MB (see issue #1, CPU tail)", file=sys.stderr)
    print(json.dumps({"version": version, "path": str(path), "site_bytes": rep["site"][0],
                      "worker_bytes": rep["worker"][0]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
