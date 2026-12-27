"""Turn a Wikitubia XML dump into a new raw snapshot, merged with the current one by id.

    uv run python -m pipeline.import_dump [--xml PATH] [--dump-name NAME] [--dump-date YYYY-MM-DD]

Without --xml, extracts the newest dump in data/dumps/ (see pipeline.dump_fetch) into
data/dumps/x/<name>/ (reused if already there). The dump name and date default to that dump's
file name and Last-Modified day.

Merge rules (by id, never title):
- a previous id whose page is still a namespace-0 article stays tracked and takes the dump's fields,
  even if the page lost its YouTubers category;
- a previous id that is gone (deleted, now a redirect, moved out of namespace 0) keeps every
  last-known field and gets wiki_status "deleted" plus deleted_seen (the first dump that missed it);
- a deleted id that comes back is "live" again, without deleted_seen;
- a new id is admitted only if its page is a creator page (wikidump.is_creator_page);
- a page with zero infobox channels is not a creator: a tracked id whose page has none is dropped
  from the snapshot (live or deleted, not marked deleted), and a new one is not added.

Same dump + same previous snapshot gives byte-identical creators.json. When the merged
creators.json equals the current snapshot's, no snapshot is written ("unchanged": true).
Writes data/runs/import-<name>/report.json (an unchanged re-run leaves an existing one alone). Messages go to stderr; the final JSON line on stdout
is a summary of the report.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
from collections import Counter
from email.utils import parsedate_to_datetime
from pathlib import Path

from pipeline.snapshot import load_current, serialize, with_defaults, write_snapshot
from pipeline.wikidump import is_creator_page, iter_pages, to_record, unknown_fields

_TOKEN = re.compile(r"\w+")


def _pid(rid: str) -> int:
    return int(rid.split("_", 1)[1])


def _no_changes() -> dict[str, list[str]]:
    return {"added": [], "deleted": [], "returned": [], "updated": [], "dropped_no_channels": []}


def merge(previous: list[dict], parsed: dict[str, dict], dump_date: str) -> tuple[list[dict], dict]:
    """Merge parsed dump records into the previous snapshot. Returns (records sorted by pageid, changes).

    parsed maps id -> record for every namespace-0 non-redirect page, each with an `_is_creator` flag.
    changes["deleted"] lists only ids that became deleted in this dump. A tracked id whose page now has
    no channels is removed from the output and listed only in changes["dropped_no_channels"].
    """
    changes = _no_changes()
    out: dict[str, dict] = {}
    for old in map(with_defaults, previous):
        rid = old["id"]
        if rid in parsed and not parsed[rid].get("channels"):
            changes["dropped_no_channels"].append(rid)  # no infobox channel: not a creator
        elif rid in parsed:
            new = {k: v for k, v in parsed[rid].items() if k != "_is_creator"}
            new = with_defaults({**new, "wiki_status": "live"})
            new.pop("deleted_seen", None)
            if old["wiki_status"] == "deleted":
                changes["returned"].append(rid)
            elif new != old:
                changes["updated"].append(rid)
            out[rid] = new
        elif old["wiki_status"] == "deleted":
            out[rid] = old  # keeps the deleted_seen of the first dump that missed it
        else:
            out[rid] = {**old, "wiki_status": "deleted", "deleted_seen": dump_date}
            changes["deleted"].append(rid)
    for rid, rec in parsed.items():
        if rid not in out and rec.get("_is_creator") and rec.get("channels"):
            out[rid] = with_defaults(
                {**{k: v for k, v in rec.items() if k != "_is_creator"}, "wiki_status": "live"}
            )
            changes["added"].append(rid)
    records = [out[rid] for rid in sorted(out, key=_pid)]
    changes = {k: sorted(v, key=_pid) for k, v in changes.items()}
    return records, changes


def token_overlap(new: str, old: str) -> float:
    """Jaccard overlap of the lower-cased word sets of two texts (1.0 when both are empty)."""
    a, b = set(_TOKEN.findall(new.lower())), set(_TOKEN.findall(old.lower()))
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def parse_dump(xml_path: Path, tracked: set[str]) -> tuple[dict[str, dict], Counter]:
    """Records for every namespace-0 non-redirect page, plus unknown infobox field counts over the
    pages that will be live (creator pages and tracked ids)."""
    parsed: dict[str, dict] = {}
    unknown: Counter = Counter()
    for page in iter_pages(xml_path):
        if page.ns != 0 or page.redirect:
            continue
        rec = to_record(page)
        rec["_is_creator"] = is_creator_page(page)
        parsed[rec["id"]] = rec
        if rec["_is_creator"] or rec["id"] in tracked:
            unknown.update(unknown_fields(page.text))
    return parsed, unknown


def import_dump(xml_path: Path, raw_root: Path, dump_name: str, dump_date: str) -> dict:
    """Merge the dump into the current snapshot under raw_root, write a new one if anything changed,
    and write data/runs/import-<dump_name>/report.json (runs/ is a sibling of raw_root). Returns the report."""
    raw_root = Path(raw_root)
    try:
        previous, manifest = load_current(raw_root)
    except FileNotFoundError:
        previous, manifest = [], {}
    parsed, unknown = parse_dump(Path(xml_path), {r["id"] for r in previous})
    records, changes = merge(previous, parsed, dump_date)

    sha = hashlib.sha256(serialize(records)).hexdigest()
    unchanged = sha == manifest.get("sha256")
    if unchanged:
        snapshot = raw_root.joinpath("current").read_text(encoding="utf-8").strip()
    else:
        snapshot = write_snapshot(records, raw_root, source=f"dump:{dump_name}").name

    live = [r for r in records if r["wiki_status"] == "live"]
    old_live = {r["id"]: r for r in previous if r.get("wiki_status", "live") == "live"}
    overlaps = [
        token_overlap(r["description"], old_live[r["id"]]["description"])
        for r in live
        if r["id"] in old_live
    ]
    old_titles = {r["id"]: r["title"] for r in previous}
    dropped = [old_titles[i] for i in changes["dropped_no_channels"]]
    report = {
        "dump": dump_name,
        "dump_date": dump_date,
        "unchanged": unchanged,
        "snapshot": snapshot,
        "previous_snapshot_sha256": manifest.get("sha256"),
        "sha256": sha,
        "counts": {
            "records": len(records),
            "live": len(live),
            "deleted": len(records) - len(live),
            "newly_deleted": len(changes["deleted"]),
            "returned": len(changes["returned"]),
            "added": len(changes["added"]),
            "updated": len(changes["updated"]),
            "channels": sum(len(r["channels"]) for r in live),
        },
        "dropped_no_channels": len(dropped),
        "dropped_no_channels_titles": sorted(dropped),
        "zero_channel_pages": sum(1 for r in live if not r["channels"]),
        "seed_text_overlap": round(statistics.median(overlaps), 4) if overlaps else None,
        "unknown_fields": dict(sorted(unknown.items(), key=lambda kv: (-kv[1], kv[0]))),
        "changes": changes,
    }
    out = raw_root.parent / "runs" / f"import-{dump_name}" / "report.json"
    if unchanged and out.exists():
        return report  # keep the report of the import that wrote this snapshot
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return report


def _extract_latest(dumps_dir: Path, name: str, archive: Path) -> Path:
    from pipeline.dump_fetch import extract_xml

    dest = dumps_dir / "x" / name
    if dest.exists():
        xmls = sorted(dest.rglob("*.xml"))
        if xmls:
            return xmls[0]
    tmp = dest.with_name(name + ".tmp")
    xml = extract_xml(archive, tmp)
    tmp.rename(dest)  # an interrupted extraction never looks finished
    return dest / xml.relative_to(tmp)


def main(argv=None) -> int:
    from pipeline.config import load_settings
    from pipeline.dump_fetch import latest

    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--xml", type=Path, default=None, help="an already extracted dump XML")
    ap.add_argument(
        "--dump-name",
        default=None,
        help="default: the newest dump's file name, e.g. 20261124-cc194de3",
    )
    ap.add_argument(
        "--dump-date", default=None, help="YYYY-MM-DD; default: the newest dump's Last-Modified day"
    )
    a = ap.parse_args(argv)
    data_dir = load_settings().data_dir
    dumps_dir = data_dir / "dumps"

    info = latest(dumps_dir)
    name = a.dump_name or (Path(info.path).name.removesuffix(".xml.7z") if info else None)
    date = a.dump_date or (
        parsedate_to_datetime(info.last_modified).strftime("%Y-%m-%d") if info else None
    )
    if not name or not date or (a.xml is None and info is None):
        print(
            "no dump found (run `make fetch-dump`), or pass --xml with --dump-name and --dump-date",
            file=sys.stderr,
        )
        return 1
    xml = a.xml
    if xml is None:
        print(f"extracting {Path(info.path).name}", file=sys.stderr)
        xml = _extract_latest(dumps_dir, name, Path(info.path))
    print(f"importing {xml} (dump {name}, {date})", file=sys.stderr)
    report = import_dump(xml, data_dir / "raw", name, date)
    c = report["counts"]
    print(
        ("unchanged: " if report["unchanged"] else "new snapshot: ")
        + f"{report['snapshot']} — {c['live']:,} live, {c['deleted']:,} deleted, {c['added']:,} added",
        file=sys.stderr,
    )
    summary = {k: v for k, v in report.items() if k not in ("changes", "unknown_fields")}
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
