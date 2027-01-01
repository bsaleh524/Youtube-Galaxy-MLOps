"""The `connections` step: label candidate mentions, check quality, write the "hung out with" list.

    uv run python -m pipeline.connections        # or `make connections`

Reads the newest dump (extracting it if needed) and the current snapshot. First scores the
configured model on the hand-labelled test set (eval/connections_labels.yaml), each mention
enriched with the creators' snapshot intros and surrounding sentences; if it misses the bar
(hung_out precision and feud leak, pipeline/connections.yaml) the last good
data/connections/current.json is kept and the step still exits 0. Otherwise it labels every
candidate mention (enriched the same way; cached, resumable), keeps pairs with at least one
`hung_out` mention, and writes current.json plus a report under data/runs/connections-<dump>/.
"""

from __future__ import annotations

import fcntl
import hashlib
import html
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from itertools import zip_longest
from pathlib import Path

import yaml

from pipeline.connections_candidates import DEFAULT_CONFIG, Config, Mention, collect, load_config
from pipeline.connections_label import (
    LabelCache,
    Labeller,
    enrich,
    label_all,
    mention_key,
    mlx_labeller,
)
from pipeline.snapshot import load_current
from pipeline.textprep import cut
from pipeline.wikidump import iter_pages

TESTSET = Path("eval/connections_labels.yaml")
FULL_LIST_CREATORS = ("VanossGaming", "Markiplier", "H3h3Productions", "Mini Ladd")
TOP_N = 25


def _log_stderr(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def default_key(cfg: Config) -> Callable[[Mention], str]:
    return lambda m: mention_key(cfg.model, cfg.prompt_version, m)


# --- pairs ---------------------------------------------------------------------------------


def build_edges(
    mentions: list[Mention],
    labels: dict[str, str],
    key: Callable[[Mention], str],
    blocked: frozenset[frozenset[str]] = frozenset(),
) -> list[dict]:
    """One edge per pair with at least one hung_out mention; every labelled mention is a reason.
    Pairs in `blocked` (cfg.blocked_pairs) are never kept."""
    pairs: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for m in mentions:
        a, b = sorted((m.src, m.dst))
        pairs[(a, b)].append(
            {"from": m.src, "section": m.section, "sentence": m.sentence, "label": labels[key(m)]}
        )
    edges = []
    for (a, b), reasons in sorted(pairs.items()):
        hung = [r for r in reasons if r["label"] == "hung_out"]
        if not hung or frozenset((a, b)) in blocked:
            continue
        edges.append(
            {
                "a": a,
                "b": b,
                "mutual": {r["from"] for r in hung} == {a, b},
                "hung_out": len(hung),
                "reasons": sorted(reasons, key=lambda r: (r["from"], r["section"], r["sentence"])),
            }
        )
    return edges


def neighbours(edges: list[dict], titles: dict[str, str]) -> dict[str, list[str]]:
    """id -> connected ids, strongest first: mutual, then hung_out count, then title."""
    near: dict[str, list[tuple[dict, str]]] = defaultdict(list)
    for e in edges:
        near[e["a"]].append((e, e["b"]))
        near[e["b"]].append((e, e["a"]))
    return {
        cid: [
            other
            for e, other in sorted(
                rows, key=lambda r: (not r[0]["mutual"], -r[0]["hung_out"], titles[r[1]], r[1])
            )
        ]
        for cid, rows in sorted(near.items())
    }


def strength(edge: dict) -> int:
    """1-3: 3 = on both pages and 3+ hung-out sentences; 2 = on both pages or 2+ sentences; 1 = one
    sentence on one page."""
    if edge["mutual"] and edge["hung_out"] >= 3:
        return 3
    return 2 if edge["mutual"] or edge["hung_out"] >= 2 else 1


def connection_lists(edges: list[dict], titles: dict[str, str]) -> dict[str, list[list]]:
    """id -> [[other id, strength level], ...] in `neighbours` order."""
    level: dict[tuple[str, str], int] = {}
    for e in edges:
        level[(e["a"], e["b"])] = level[(e["b"], e["a"])] = strength(e)
    return {
        cid: [[o, level[(cid, o)]] for o in others]
        for cid, others in neighbours(edges, titles).items()
    }


_WIKI_LINK = re.compile(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]")
REAL_SENTENCE = 40  # shorter quotes are bare list items ("SSundee"); used only when nothing better


def plain_quote(text: str | None) -> str:
    """Display text of a wiki sentence: links become their label, bold/italic marks and HTML
    entities are removed, whitespace collapsed. Still plain text (the web sets it via textContent)."""
    text = _WIKI_LINK.sub(r"\1", text or "")
    text = html.unescape(text.replace("'''", "").replace("''", ""))
    return re.sub(r"\s+", " ", text).strip()


def quotes_by_creator(
    edges: list[dict], records: dict[str, dict], cap: int = 2, chars: int = 300
) -> dict[str, dict[str, list[dict]]]:
    """id -> {other id: [{page, url, text}]}: the hung_out sentences of each pair (at most `cap`,
    taken alternately from the two pages, each cleaned of wiki markup and cut to `chars`), stored
    under both creators. Identical texts appear once; within a page real sentences come before
    short list items. `page`/`url` are the wiki page the sentence is on."""
    out: dict[str, dict[str, list[dict]]] = defaultdict(dict)
    for e in edges:
        by_page: dict[str, list[dict]] = {}
        seen: set[str] = set()
        for r in e["reasons"]:
            if r["label"] == "hung_out":
                text = plain_quote(r["sentence"])
                if not text or text in seen:
                    continue
                seen.add(text)
                by_page.setdefault(r["from"], []).append(
                    {
                        "page": records[r["from"]]["title"],
                        "url": records[r["from"]]["url"],
                        "text": text,
                    }
                )
        rows = [
            sorted(g, key=lambda q: len(q["text"]) < REAL_SENTENCE)  # stable: real sentences first
            for g in by_page.values()
        ]
        # round-robin across the pages so both sides show when both have sentences
        quotes = [q for group in zip_longest(*rows) for q in group if q is not None][:cap]
        for q in quotes:
            q["text"] = cut(q["text"], chars)
        if quotes:
            out[e["a"]][e["b"]] = out[e["b"]][e["a"]] = quotes
    return dict(out)


# --- quality check ---------------------------------------------------------------------------


def load_testset(path: Path = TESTSET) -> list[tuple[Mention, str]]:
    """Hand-labelled mentions. Keys: src/dst (or from/to), src_title/dst_title (or from_title/
    to_title), section, sentence, label; extra keys (url) are ignored."""
    rows = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or []
    items = []
    for r in rows:
        m = Mention(
            r.get("src", r.get("from")),
            r.get("dst", r.get("to")),
            r.get("src_title", r.get("from_title")),
            r.get("dst_title", r.get("to_title")),
            r["section"],
            r["sentence"],
        )
        items.append((m, r["label"]))
    return items


def score(items: list[tuple[Mention, str]], labeller: Labeller) -> dict:
    preds = labeller([m for m, _ in items]) if items else []
    confusion: dict[str, Counter] = defaultdict(Counter)
    wrong = []
    for (m, gold), pred in zip(items, preds, strict=True):
        confusion[gold][pred] += 1
        if pred != gold:
            wrong.append({**m.__dict__, "gold": gold, "pred": pred})
    n = len(items)
    true_hung = confusion["hung_out"]["hung_out"]
    predicted_hung = sum(c["hung_out"] for c in confusion.values())
    gold_hung = sum(confusion["hung_out"].values())
    return {
        "n": n,
        "accuracy": (n - len(wrong)) / n if n else 0.0,
        "feud_leak": confusion["feud"]["hung_out"],
        "hung_out_precision": true_hung / predicted_hung if predicted_hung else 0.0,
        "hung_out_recall": true_hung / gold_hung if gold_hung else 0.0,
        "confusion": {g: dict(sorted(c.items())) for g, c in sorted(confusion.items())},
        "wrong": wrong,
    }


def passes(s: dict, cfg: Config) -> bool:
    """Precision of hung_out (what the site shows) and feud leak decide; accuracy is reported only."""
    return (
        s["hung_out_precision"] >= cfg.min_hung_out_precision
        and s["feud_leak"] <= cfg.max_feud_leak
    )


# --- the step --------------------------------------------------------------------------------


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _dumps(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def _progress(log: Callable[[str], None]) -> Callable[[int, int], None]:
    start = last = time.monotonic()

    def report(done: int, total: int) -> None:
        nonlocal last
        now = time.monotonic()
        if done < total and now - last < 30:
            return
        last = now
        rate = done / max(now - start, 1e-9)
        eta = (total - done) / rate if rate else 0
        log(f"labelled {done:,}/{total:,} ({rate:.1f}/s, ETA {eta / 60:.0f} min)")

    return report


def _scored(conn: Path, cfg: Config, items: list[tuple[Mention, str]], make) -> dict:
    """The test-set score, from the eval cache when the same (model, prompt, enriched items and
    gold labels) were scored before."""
    digest = hashlib.sha256(
        "\n".join(
            f"{mention_key(cfg.model, cfg.prompt_version, m)} {gold}" for m, gold in items
        ).encode("utf-8")
    ).hexdigest()
    path = conn / "eval.json"
    cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if digest not in cache:
        cache[digest] = score(items, make())
        _write_atomic(path, _dumps(cache))
    return cache[digest]


def _report_md(report: dict) -> str:
    ev, sc = report["eval"], report["score"]
    lines = [
        f"# Connections check, dump {report['dump']}",
        "",
        f"- model: {report['model']} (prompt {report['prompt_version']})",
        f"- result: {'PASSED' if report['passed'] else 'FAILED, last good list kept'}",
        f"- hung_out precision: {ev['hung_out_precision']:.3f}; feud leak: {ev['feud_leak']}",
        f"- hung_out recall: {ev['hung_out_recall']:.3f}",
        f"- accuracy: {ev['accuracy']:.3f} on {sc['n']} test items",
        "",
        "## Confusion (gold -> predicted)",
        "",
    ]
    lines += [f"- {g}: {c}" for g, c in sc["confusion"].items()]
    lines += ["", f"## Wrong items ({len(sc['wrong'])})", ""]
    lines += [
        f"- {w['gold']} -> {w['pred']}: {w['src_title']} / {w['dst_title']}: {w['sentence']}"
        for w in sc["wrong"]
    ]
    if report["passed"]:
        c = report["counts"]
        lines += [
            "",
            "## Counts",
            "",
            f"- mentions: {c['mentions']:,} (labelled now {c['labelled_now']:,}, cached {c['cached']:,})",
            f"- edges: {c['edges']:,}; creators with a connection: {c['creators_connected']:,}",
            "",
            f"## {TOP_N} most connected creators",
            "",
        ]
        lines += [f"- {t['title']}: {t['connections']}" for t in report["top_creators"]]
        for name, titles in report["full_lists"].items():
            lines += ["", f"## {name} ({len(titles)})", ""] + [f"- {t}" for t in titles]
    return "\n".join(lines) + "\n"


def _log_mlflow(report: dict, data_dir: Path, log: Callable[[str], None]) -> None:
    try:
        from pipeline import tracking

        tracking.log_connections_eval(report, data_dir)
    except Exception as exc:  # noqa: BLE001 - tracking never fails the step
        log(f"MLflow logging failed (continuing): {exc}")


def _write_report(report: dict, data_dir: Path, dump_name: str, log) -> None:
    out = Path(data_dir) / "runs" / f"connections-{dump_name}"
    _write_atomic(out / "report.json", _dumps(report))
    _write_atomic(out / "report.md", _report_md(report))
    _log_mlflow(report, data_dir, log)


def run(
    data_dir: Path,
    xml: Path,
    dump_name: str,
    cfg: Config,
    labeller_factory: Callable[[str], Labeller] = mlx_labeller,
    testset: Path = TESTSET,
    log: Callable[[str], None] = _log_stderr,
    config_path: Path = DEFAULT_CONFIG,
    hours: float | None = None,
) -> dict:
    """hours: stop labelling after this long (a batch). Progress stays in the label cache and no
    list is written until every mention is labelled; the next run carries on where this stopped."""
    deadline = None if hours is None else time.monotonic() + hours * 3600
    data_dir = Path(data_dir)
    conn = data_dir / "connections"
    records, manifest = load_current(data_dir / "raw")
    sha = manifest["sha256"]
    # Editing the config (hubs, blocked pairs, bar) or the test set must re-run the step.
    config_sha = hashlib.sha256(
        Path(config_path).read_bytes() + Path(testset).read_bytes()
    ).hexdigest()
    current = conn / "current.json"
    if current.exists():
        old = json.loads(current.read_text(encoding="utf-8"))
        if (
            old.get("dump"), old.get("snapshot_sha256"), old.get("model"),
            old.get("prompt_version"), old.get("config_sha256"),
        ) == (dump_name, sha, cfg.model, cfg.prompt_version, config_sha):  # fmt: skip
            log("connections unchanged")
            return {"skipped": True}

    labeller: Labeller | None = None

    def make() -> Labeller:
        nonlocal labeller
        if labeller is None:
            log(f"loading {cfg.model}")
            labeller = labeller_factory(cfg.model)
        return labeller

    by_id = {r["id"]: r for r in records}
    gold = load_testset(testset)
    items = list(zip(enrich([m for m, _ in gold], by_id), [g for _, g in gold], strict=True))
    sc = _scored(conn, cfg, items, make)
    ev = {
        "accuracy": round(sc["accuracy"], 4),
        "feud_leak": sc["feud_leak"],
        "hung_out_precision": round(sc["hung_out_precision"], 4),
        "hung_out_recall": round(sc["hung_out_recall"], 4),
    }
    report = {
        "dump": dump_name, "snapshot_sha256": sha, "model": cfg.model,
        "prompt_version": cfg.prompt_version, "eval": ev, "score": sc, "passed": passes(sc, cfg),
    }  # fmt: skip
    if not report["passed"]:
        log(
            f"quality check failed: hung_out precision {sc['hung_out_precision']:.3f} "
            f"(need {cfg.min_hung_out_precision}), feud leak {sc['feud_leak']} "
            f"(max {cfg.max_feud_leak}), accuracy {sc['accuracy']:.3f}; keeping the last good list"
        )
        _write_report(report, data_dir, dump_name, log)
        return report

    live = {r["title"]: r["id"] for r in records if r["wiki_status"] == "live"}
    titles = {v: k for k, v in live.items()}
    mentions = enrich(collect(iter_pages(xml), live, cfg), by_id)
    key = default_key(cfg)
    cache = LabelCache(conn / "labels.jsonl")
    uncached = len({key(m) for m in mentions if cache.get(key(m)) is None})
    total = len({key(m) for m in mentions})
    labels = (
        label_all(mentions, make(), cache, cfg.model, cfg.prompt_version,
                  progress=_progress(log), deadline=deadline)
        if uncached
        else {key(m): cache.get(key(m)) for m in mentions}
    )
    remaining = sum(1 for v in labels.values() if v is None)
    if remaining:
        log(
            f"batch finished: {total - remaining:,} of {total:,} mentions labelled, {remaining:,} "
            "left; run `make connections HOURS=<n>` again to continue (no list written yet)"
        )
        return {"partial": True, "total": total, "remaining": remaining}
    edges = build_edges(mentions, labels, key, cfg.blocked_pairs)
    _write_atomic(
        current,
        _dumps(
            {
                "dump": dump_name,
                "snapshot_sha256": sha,
                "model": cfg.model,
                "prompt_version": cfg.prompt_version,
                "config_sha256": config_sha,
                "eval": ev,
                "edges": edges,
            }
        ),
    )
    near = neighbours(edges, titles)
    by_title = {titles[c]: c for c in near}
    report["counts"] = {
        "mentions": len(mentions), "labelled_now": uncached, "cached": total - uncached,
        "edges": len(edges), "creators_connected": len(near),
    }  # fmt: skip
    report["top_creators"] = [
        {"title": titles[c], "connections": len(v)}
        for c, v in sorted(near.items(), key=lambda kv: (-len(kv[1]), titles[kv[0]]))[:TOP_N]
    ]
    report["full_lists"] = {
        n: [titles[o] for o in near[by_title[n]]] for n in FULL_LIST_CREATORS if n in by_title
    }
    _write_report(report, data_dir, dump_name, log)
    log(f"connections: {len(edges):,} edges, {len(near):,} creators")
    return report


def main(argv=None) -> int:
    import argparse

    from pipeline.config import load_settings

    ap = argparse.ArgumentParser(prog="pipeline.connections")
    ap.add_argument("--hours", type=float, default=None,
                    help="stop labelling after this many hours; the next run resumes")
    args = ap.parse_args(argv)

    data_dir = load_settings().data_dir
    lock_path = data_dir / "connections" / ".lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            _log_stderr("connections already running; skipping")
            return 0
        return _main(data_dir, hours=args.hours)  # the lock is held until the file closes


def _main(data_dir: Path, hours: float | None = None) -> int:
    from pipeline.dump_fetch import latest
    from pipeline.import_dump import _extract_latest

    dumps_dir = data_dir / "dumps"
    info = latest(dumps_dir)
    if info is None:
        print("no dump found (run `make fetch-dump`)", file=sys.stderr)
        return 1
    name = Path(info.path).name.removesuffix(".xml.7z")
    xml = _extract_latest(dumps_dir, name, Path(info.path))
    report = run(data_dir, xml, name, load_config(), hours=hours)
    summary = {k: v for k, v in report.items() if k not in ("score", "full_lists", "top_creators")}
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
