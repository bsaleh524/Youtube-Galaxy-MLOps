import json

import yaml

from pipeline import connections as C
from pipeline.connections_candidates import DEFAULT_CONFIG, Config, Mention, collect, load_config
from pipeline.connections_label import mention_key
from pipeline.snapshot import write_snapshot
from pipeline.wikidump import Page


def M(src, dst, sentence="s", section="Career"):
    return Mention(src, dst, f"T{src}", f"T{dst}", section, sentence)


def key(m):
    return f"{m.src}|{m.dst}|{m.section}|{m.sentence}"


def edges_for(pairs):
    """pairs: list of (mention, label)."""
    return C.build_edges([m for m, _ in pairs], {key(m): lab for m, lab in pairs}, key)


def test_pair_kept_with_one_hung_out_even_with_feud():
    (e,) = edges_for([(M("b", "a", "x"), "feud"), (M("a", "b", "y"), "hung_out")])
    assert (e["a"], e["b"], e["mutual"], e["hung_out"]) == ("a", "b", False, 1)
    assert [r["label"] for r in e["reasons"]] == ["hung_out", "feud"]  # sorted by from: a, b
    assert set(e["reasons"][0]) == {"from", "section", "sentence", "label"}


def test_pair_dropped_when_only_feud_and_mention():
    assert edges_for([(M("a", "b", "x"), "feud"), (M("b", "a", "y"), "mention")]) == []


def test_blocked_pair_dropped_either_order():
    pairs = [(M("a", "b"), "hung_out"), (M("a", "c"), "hung_out")]
    ms = [m for m, _ in pairs]
    labels = {key(m): lab for m, lab in pairs}
    blocked = frozenset({frozenset({"b", "a"})})
    edges = C.build_edges(ms, labels, key, blocked)
    assert [(e["a"], e["b"]) for e in edges] == [("a", "c")]


def test_load_config_blocked_pairs(tmp_path):
    raw = yaml.safe_load(DEFAULT_CONFIG.read_text(encoding="utf-8"))
    assert raw["blocked_pairs"] == [] and load_config().blocked_pairs == frozenset()
    raw["blocked_pairs"] = [["fandom_2", "fandom_1"]]
    p = tmp_path / "c.yaml"
    p.write_text(yaml.safe_dump(raw), encoding="utf-8")
    assert load_config(p).blocked_pairs == frozenset({frozenset({"fandom_1", "fandom_2"})})


def test_mutual_requires_both_directions():
    (one,) = edges_for([(M("a", "b", "x"), "hung_out"), (M("a", "b", "y"), "hung_out")])
    assert one["mutual"] is False and one["hung_out"] == 2
    (both,) = edges_for([(M("a", "b", "x"), "hung_out"), (M("b", "a", "y"), "hung_out")])
    assert both["mutual"] is True and both["hung_out"] == 2


def test_edges_sorted_and_a_less_than_b():
    out = edges_for(
        [(M("c", "a"), "hung_out"), (M("b", "a"), "hung_out"), (M("b", "c"), "hung_out")]
    )
    assert [(e["a"], e["b"]) for e in out] == [("a", "b"), ("a", "c"), ("b", "c")]


def test_neighbours_order():
    edges = [
        {"a": "a", "b": "b", "mutual": False, "hung_out": 5},
        {"a": "a", "b": "c", "mutual": True, "hung_out": 2},
        {"a": "a", "b": "d", "mutual": False, "hung_out": 5},
        {"a": "a", "b": "e", "mutual": False, "hung_out": 1},
    ]
    titles = {"a": "A", "b": "Zed", "c": "C", "d": "Abe", "e": "E"}
    n = C.neighbours(edges, titles)
    assert n["a"] == ["c", "d", "b", "e"]  # mutual, then count desc, then title
    assert n["c"] == ["a"] and n["e"] == ["a"]


def fake(table):
    def labeller(ms):
        return [table[m] for m in ms]

    return labeller


def test_score_and_feud_leak():
    m1, m2, m3, m4 = M("a", "b", "1"), M("a", "b", "2"), M("a", "b", "3"), M("a", "b", "4")
    items = [(m1, "feud"), (m2, "feud"), (m3, "hung_out"), (m4, "mention")]
    s = C.score(items, fake({m1: "hung_out", m2: "feud", m3: "hung_out", m4: "hung_out"}))
    assert s["accuracy"] == 0.5 and s["feud_leak"] == 1 and s["n"] == 4
    assert s["confusion"]["feud"] == {"hung_out": 1, "feud": 1}
    assert {w["sentence"] for w in s["wrong"]} == {"1", "4"}
    assert {w["gold"] for w in s["wrong"]} == {"feud", "mention"}


def test_score_precision_recall():
    m1, m2, m3, m4 = M("a", "b", "1"), M("a", "b", "2"), M("a", "b", "3"), M("a", "b", "4")
    items = [(m1, "hung_out"), (m2, "hung_out"), (m3, "feud"), (m4, "mention")]
    s = C.score(items, fake({m1: "hung_out", m2: "mention", m3: "hung_out", m4: "mention"}))
    assert s["hung_out_precision"] == 0.5 and s["hung_out_recall"] == 0.5
    none = C.score(items, fake({m1: "feud", m2: "mention", m3: "feud", m4: "mention"}))
    assert none["hung_out_precision"] == 0.0 and none["hung_out_recall"] == 0.0


def test_passes_uses_precision_and_leak():
    cfg = load_config()
    assert cfg.min_hung_out_precision == 0.85 and cfg.max_feud_leak == 1
    assert C.passes({"accuracy": 0.10, "hung_out_precision": 0.85, "feud_leak": 1}, cfg)
    assert not C.passes({"accuracy": 0.99, "hung_out_precision": 0.84, "feud_leak": 1}, cfg)
    assert not C.passes({"accuracy": 0.99, "hung_out_precision": 0.95, "feud_leak": 2}, cfg)


# --- the step -----------------------------------------------------------------------------


def rec(pid, title):
    return {
        "id": f"fandom_{pid}", "title": title, "description": f"{title} makes videos.", "thumbnail": "t",
        "youtube_url": "u", "url": f"https://x/{pid}", "channels": [], "wiki_status": "live",
    }  # fmt: skip


GOLD = [
    ("Alpha", "Beta", "Career", "Alpha and Beta collabed.", "hung_out"),
    ("Alpha", "Beta", "Career", "Alpha sued Beta.", "feud"),
    ("Alpha", "Cee", "Career", "Alpha saw Cee.", "mention"),
]


def setup(tmp_path, accuracy_ok=True):
    data_dir = tmp_path / "data"
    write_snapshot([rec(1, "Alpha"), rec(2, "Beta"), rec(3, "Cee")], data_dir / "raw", "test")
    pages = [
        Page(1, 0, "Alpha", False, "", "== Career ==\nAlpha and [[Beta]] collabed on videos.\n\nAlpha was inspired by [[Cee]]."),
        Page(2, 0, "Beta", False, "", "== Career ==\nBeta feuded with [[Alpha]]."),
        Page(3, 0, "Cee", False, "", "Nothing."),
    ]  # fmt: skip
    cfg = load_config()
    mentions = collect(pages, {"Alpha": "fandom_1", "Beta": "fandom_2", "Cee": "fandom_3"}, cfg)
    testset = tmp_path / "labels.yaml"
    testset.write_text(
        yaml.safe_dump(
            [
                {
                    "src": "fandom_1", "dst": "fandom_2", "src_title": a, "dst_title": b,
                    "section": sec, "sentence": s, "label": lab, "url": "u",
                }
                for a, b, sec, s, lab in GOLD
            ]
        ),
        encoding="utf-8",
    )  # fmt: skip
    gold_pred = {m.sentence: lab for m, lab in C.load_testset(testset)}
    table = {m.sentence: ("hung_out" if "collab" in m.sentence else "mention") for m in mentions}
    for m in mentions:
        if "feuded" in m.sentence:
            table[m.sentence] = "feud"
    table.update({s: lab if accuracy_ok else "mention" for s, lab in gold_pred.items()})
    if not accuracy_ok:
        table["Alpha sued Beta."] = "hung_out"
        table["Alpha and Beta collabed."] = "mention"
    return data_dir, pages, testset, table


class Factory:
    def __init__(self, table):
        self.table, self.created, self.seen = table, 0, []

    def __call__(self, model):
        self.created += 1

        def labeller(ms):
            self.seen += [m.sentence for m in ms]
            return [self.table[m.sentence] for m in ms]

        return labeller


def do_run(monkeypatch, tmp_path, data_dir, pages, testset, factory, dump="d1", cfg=None):
    monkeypatch.setattr(C, "iter_pages", lambda xml: iter(pages))
    monkeypatch.setattr(C, "_log_mlflow", lambda report, data_dir, log: None)
    return C.run(
        data_dir, tmp_path / "x.xml", dump, cfg or loose_cfg(), factory, testset, log=lambda s: None
    )


def loose_cfg():
    c = load_config()
    return Config(c.drama, c.not_content, c.hubs, c.model, c.prompt_version, 0.5, 1)


def test_load_testset(tmp_path):
    _, _, testset, _ = setup(tmp_path)
    items = C.load_testset(testset)
    assert len(items) == 3 and isinstance(items[0][0], Mention) and items[0][1] == "hung_out"


def test_run_writes_current_and_report(tmp_path, monkeypatch):
    data_dir, pages, testset, table = setup(tmp_path)
    out = do_run(monkeypatch, tmp_path, data_dir, pages, testset, Factory(table))
    assert out["passed"] is True
    cur = json.loads((data_dir / "connections" / "current.json").read_text(encoding="utf-8"))
    assert set(cur) == {
        "dump", "snapshot_sha256", "model", "prompt_version", "config_sha256", "eval", "edges"
    }
    assert cur["dump"] == "d1" and set(cur["eval"]) == {
        "accuracy", "feud_leak", "hung_out_precision", "hung_out_recall"
    }
    (e,) = cur["edges"]
    assert (e["a"], e["b"], e["hung_out"], e["mutual"]) == ("fandom_1", "fandom_2", 1, False)
    assert [r["label"] for r in e["reasons"]] == ["hung_out", "feud"]
    run_dir = data_dir / "runs" / "connections-d1"
    assert (run_dir / "report.json").exists() and (run_dir / "report.md").exists()
    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "Alpha" in md and "accuracy" in md.lower() and "precision" in md.lower()


def test_run_enriches_mentions(tmp_path, monkeypatch):
    data_dir, pages, testset, table = setup(tmp_path)
    seen = []

    def factory(model):
        def labeller(ms):
            seen.extend(ms)
            return [table[m.sentence] for m in ms]

        return labeller

    do_run(monkeypatch, tmp_path, data_dir, pages, testset, factory)
    assert seen and all(m.src_intro and m.dst_intro for m in seen)
    assert {m.src_intro for m in seen} >= {"Alpha makes videos."}


def test_run_skips_when_inputs_unchanged(tmp_path, monkeypatch):
    data_dir, pages, testset, table = setup(tmp_path)
    do_run(monkeypatch, tmp_path, data_dir, pages, testset, Factory(table))
    again = Factory(table)
    assert do_run(monkeypatch, tmp_path, data_dir, pages, testset, again) == {"skipped": True}
    assert again.created == 0


def test_config_change_reruns_and_blocked_pair_applies(tmp_path, monkeypatch):
    from dataclasses import replace

    data_dir, pages, testset, table = setup(tmp_path)
    cfg_path = tmp_path / "connections.yaml"
    cfg_path.write_text("a: 1\n", encoding="utf-8")

    def go(cfg, factory):
        monkeypatch.setattr(C, "iter_pages", lambda xml: iter(pages))
        monkeypatch.setattr(C, "_log_mlflow", lambda report, data_dir, log: None)
        return C.run(data_dir, tmp_path / "x.xml", "d1", cfg, factory, testset,
                     log=lambda s: None, config_path=cfg_path)  # fmt: skip

    go(loose_cfg(), Factory(table))
    cur = data_dir / "connections" / "current.json"
    assert len(json.loads(cur.read_text(encoding="utf-8"))["edges"]) == 1
    assert go(loose_cfg(), Factory(table)) == {"skipped": True}
    cfg_path.write_text("a: 1\nblocked_pairs: [[fandom_1, fandom_2]]\n", encoding="utf-8")
    cfg = replace(loose_cfg(), blocked_pairs=frozenset({frozenset({"fandom_1", "fandom_2"})}))
    again = Factory(table)
    assert go(cfg, again).get("skipped") is None
    assert json.loads(cur.read_text(encoding="utf-8"))["edges"] == []
    assert again.created == 0  # everything came from the caches


def test_failed_check_keeps_last_good(tmp_path, monkeypatch):
    data_dir, pages, testset, table = setup(tmp_path, accuracy_ok=False)
    cur = data_dir / "connections" / "current.json"
    cur.parent.mkdir(parents=True)
    cur.write_bytes(b'{"old": true}\n')
    cfg = load_config()  # real bar: precision 0.85
    out = do_run(monkeypatch, tmp_path, data_dir, pages, testset, Factory(table), cfg=cfg)
    assert out["passed"] is False
    assert cur.read_bytes() == b'{"old": true}\n'
    report = json.loads((data_dir / "runs" / "connections-d1" / "report.json").read_text())
    assert report["passed"] is False


def test_eval_score_cached(tmp_path, monkeypatch):
    data_dir, pages, testset, table = setup(tmp_path)
    first = Factory(table)
    do_run(monkeypatch, tmp_path, data_dir, pages, testset, first, dump="d1")
    assert "Alpha sued Beta." in first.seen
    second = Factory(table)
    do_run(monkeypatch, tmp_path, data_dir, pages, testset, second, dump="d2")
    assert second.seen == [] and second.created == 0  # nothing new to score or label
    assert (data_dir / "connections" / "eval.json").exists()


def test_output_byte_identical(tmp_path, monkeypatch):
    data_dir, pages, testset, table = setup(tmp_path)
    do_run(monkeypatch, tmp_path, data_dir, pages, testset, Factory(table))
    cur = data_dir / "connections" / "current.json"
    before = cur.read_bytes()
    cur.unlink()
    do_run(monkeypatch, tmp_path, data_dir, pages, testset, Factory(table))
    assert cur.read_bytes() == before
    assert before.endswith(b"\n")


def test_main_no_dump_exits_1(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(
        "pipeline.config.load_settings", lambda: type("S", (), {"data_dir": tmp_path})()
    )
    assert C.main([]) == 1
    assert "no dump found" in capsys.readouterr().err


def test_main_skips_when_another_run_holds_the_lock(tmp_path, monkeypatch, capsys):
    import fcntl

    monkeypatch.setattr(
        "pipeline.config.load_settings", lambda: type("S", (), {"data_dir": tmp_path})()
    )
    (tmp_path / "connections").mkdir()
    with open(tmp_path / "connections" / ".lock", "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert C.main([]) == 0  # would be 1 ("no dump found") if it ran
    assert "connections already running; skipping" in capsys.readouterr().err
    assert C.main([]) == 1  # lock released: runs normally


def test_mention_key_used_by_default(tmp_path):
    cfg = load_config()
    m = M("a", "b")
    assert C.default_key(cfg)(m) == mention_key(cfg.model, cfg.prompt_version, m)


def test_time_limited_batch_writes_no_list_then_the_next_run_resumes(tmp_path, monkeypatch):
    data_dir, pages, testset, table = setup(tmp_path)
    monkeypatch.setattr(C, "iter_pages", lambda xml: iter(pages))
    monkeypatch.setattr(C, "_log_mlflow", lambda report, data_dir, log: None)
    first = Factory(table)
    out = C.run(data_dir, tmp_path / "x.xml", "d1", loose_cfg(), first, testset,
                log=lambda s: None, hours=0)
    assert out["partial"] is True and out["remaining"] == out["total"] > 0
    assert not (data_dir / "connections" / "current.json").exists()
    second = Factory(table)
    out = C.run(data_dir, tmp_path / "x.xml", "d1", loose_cfg(), second, testset,
                log=lambda s: None)
    assert out["passed"] is True
    assert (data_dir / "connections" / "current.json").exists()


def test_main_passes_hours(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(
        "pipeline.config.load_settings", lambda: type("S", (), {"data_dir": tmp_path})()
    )
    monkeypatch.setattr(C, "_main", lambda data_dir, hours=None: seen.setdefault("h", hours) and 0)
    C.main(["--hours", "6"])
    assert seen["h"] == 6.0


def test_strength_levels():
    assert C.strength({"mutual": True, "hung_out": 3}) == 3
    assert C.strength({"mutual": True, "hung_out": 1}) == 2
    assert C.strength({"mutual": False, "hung_out": 2}) == 2
    assert C.strength({"mutual": False, "hung_out": 1}) == 1


def test_connection_lists_keep_neighbour_order_with_levels():
    edges = edges_for(
        [(M("a", "c", "x"), "hung_out")]
        + [(M("a", "b", f"s{i}"), "hung_out") for i in range(3)]
        + [(M("b", "a", f"t{i}"), "hung_out") for i in range(1)]
    )
    titles = {"a": "A", "b": "B", "c": "C"}
    assert C.connection_lists(edges, titles)["a"] == [["b", 3], ["c", 1]]
    assert C.connection_lists(edges, titles)["c"] == [["a", 1]]


def _quote_fixture():
    long = "word " * 80  # 400 chars
    mentions = [
        (M("a", "b", "one"), "hung_out"),
        (M("b", "a", "two"), "hung_out"),
        (M("a", "b", "a" + long), "hung_out"),
        (M("a", "b", "four"), "hung_out"),
        (M("a", "b", "feud sentence"), "feud"),
    ]
    records = {
        "a": {"title": "TA", "url": "https://w/TA"},
        "b": {"title": "TB", "url": "https://w/TB"},
    }
    return edges_for(mentions), records


def test_quotes_both_sides_hung_out_only_capped_and_cut():
    edges, records = _quote_fixture()
    q = C.quotes_by_creator(edges, records, cap=3)
    assert len(q["a"]["b"]) == 3 and q["a"]["b"] == q["b"]["a"]
    assert all(x["text"] != "feud sentence" for x in q["a"]["b"])
    assert max(len(x["text"]) for x in q["a"]["b"]) <= 300 and any(x["text"].endswith("…") for x in q["a"]["b"])
    assert set(q["a"]["b"][0]) == {"page", "url", "text"}
    assert {(x["page"], x["url"]) for x in q["b"]["a"]} == {
        ("TA", "https://w/TA"),
        ("TB", "https://w/TB"),
    }


def test_quotes_default_cap_is_two():
    edges, records = _quote_fixture()
    assert len(C.quotes_by_creator(edges, records)["a"]["b"]) == 2


def test_quotes_alternate_between_the_two_pages():
    mentions = [(M("a", "b", f"a{i}"), "hung_out") for i in range(3)] + [(M("b", "a", "b0"), "hung_out")]
    records = {"a": {"title": "TA", "url": "u/a"}, "b": {"title": "TB", "url": "u/b"}}
    q = C.quotes_by_creator(edges_for(mentions), records, cap=2)["a"]["b"]
    assert [(x["page"], x["text"]) for x in q] == [("TA", "a0"), ("TB", "b0")]


_SENT = "They have hung out together in many videos and streams over the years."


def test_quotes_prefer_real_sentences_over_bare_names_within_a_page():
    mentions = [(M("a", "b", "SSundee"), "hung_out"), (M("a", "b", _SENT), "hung_out"), (M("a", "b", "Cry"), "hung_out")]
    records = {"a": {"title": "TA", "url": "u/a"}, "b": {"title": "TB", "url": "u/b"}}
    q = C.quotes_by_creator(edges_for(mentions), records, cap=2)["a"]["b"]
    assert q[0]["text"] == _SENT and q[1]["text"] in {"SSundee", "Cry"}


def test_quotes_dedupe_identical_text_within_a_pair():
    mentions = [(M("a", "b", _SENT), "hung_out"), (M("b", "a", _SENT), "hung_out"), (M("b", "a", _SENT + " Also."), "hung_out")]
    records = {"a": {"title": "TA", "url": "u/a"}, "b": {"title": "TB", "url": "u/b"}}
    q = C.quotes_by_creator(edges_for(mentions), records, cap=2)["a"]["b"]
    assert [x["text"] for x in q] == [_SENT, _SENT + " Also."]


def test_quotes_strip_wiki_markup_and_entities():
    raw = "[[a|Alpha]] and [[Beta]] with [[w:c:bfdi:Battle for Dream Island|Battle for Dream Island]], '''bold''' ''it'' R&amp;D"
    mentions = [(M("a", "b", raw), "hung_out")]
    records = {"a": {"title": "TA", "url": "u/a"}, "b": {"title": "TB", "url": "u/b"}}
    q = C.quotes_by_creator(edges_for(mentions), records)["a"]["b"]
    assert q[0]["text"] == "Alpha and Beta with Battle for Dream Island, bold it R&D"
