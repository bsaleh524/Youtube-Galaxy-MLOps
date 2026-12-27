"""Weekly "Data changes" history for the site.

    uv run python -m pipeline.changes [--date YYYY-MM-DD] [--data-dir DIR]

Turns the newest import report that is not yet in data/changes.json into one entry (who was added to and
removed from the wiki), or a "no change" entry when there is none, and keeps the full history; the site gets the newest 12.
`make publish-changes` uploads the file as galaxy/changes.json.

Only directories named exactly `import-<dump>` whose report's `dump` equals that suffix count, so a renamed
copy such as `import-<dump>.old-rule` is never picked up. `returned` creators count as added.

When several imports are unrecorded (say a week whose run failed), they go into ONE entry, oldest first:
an id added then deleted (or deleted then returned) nets out and appears in neither list; `updated` is the
sum of each report's count; `dump` is the newest dump and `dumps` lists every dump the entry covers.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date as _date
from pathlib import Path

PUBLISH_COUNT = 12  # the site shows the newest 12 weeks; data/changes.json keeps everything


def entry(date: str, dump: str | None, report: dict | None, titles: dict[str, str]) -> dict:
    """One week's entry. `report["first_import"]` (set by main) marks the switch away from the seed scrape."""
    if report is None:
        return {"date": date, "dump": None, "first_import": False, "added": [], "deleted": [], "updated": 0}
    ch = report.get("changes", {})

    def named(ids: list[str]) -> list[dict]:
        return [{"id": i, "title": titles.get(i, i)} for i in ids]

    return {
        "date": date,
        "dump": dump,
        "first_import": bool(report.get("first_import", False)),
        "added": named([*ch.get("added", []), *ch.get("returned", [])]),
        "deleted": named(ch.get("deleted", [])),
        "updated": len(ch.get("updated", [])),
    }


def load(changes_path: Path) -> list[dict]:
    try:
        data = json.loads(Path(changes_path).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return []
    return data if isinstance(data, list) else []


def record(changes_path: Path, new_entry: dict) -> list[dict]:
    """Add the entry (replacing any with the same date), newest first; the full history is written to disk."""
    kept = [e for e in load(changes_path) if e.get("date") != new_entry["date"]]
    out = sorted([new_entry, *kept], key=lambda e: e["date"], reverse=True)
    path = Path(changes_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)
    return out


def published_entries(entries: list[dict], n: int = PUBLISH_COUNT) -> list[dict]:
    """The newest `n` entries, newest first: what galaxy/changes.json carries."""
    return sorted(entries, key=lambda e: e["date"], reverse=True)[:n]


def staged_copy(changes_path: Path) -> Path:
    """Write the published slice of `changes_path` to a temp file (removed at exit); the original is untouched."""
    import atexit
    import shutil
    import tempfile

    d = Path(tempfile.mkdtemp(prefix="galaxy-changes-"))
    atexit.register(shutil.rmtree, d, ignore_errors=True)
    out = d / "changes.json"
    out.write_text(json.dumps(published_entries(load(changes_path)), ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8")
    return out


def import_reports(runs_dir: Path) -> list[dict]:
    """Valid import reports, oldest first (by dump date, then dump name)."""
    found = []
    for d in Path(runs_dir).glob("import-*"):
        try:
            report = json.loads((d / "report.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(report, dict) and d.name == f"import-{report.get('dump')}":
            found.append(report)
    return sorted(found, key=lambda r: (r.get("dump_date", ""), r["dump"]))


def _manifests(snapshots: Path) -> list[dict]:
    out = []
    for m in Path(snapshots).glob("*/manifest.json"):
        try:
            out.append(json.loads(m.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return out


def build(data_dir: Path, date: str, existing: list[dict]) -> dict:
    """The entry for `date`. The same-date entry's dump counts as unrecorded, so a same-day rerun repeats it."""
    recorded = {d for e in existing if e.get("date") != date for d in [e.get("dump"), *e.get("dumps", [])] if d}
    todo = [r for r in import_reports(Path(data_dir) / "runs") if r["dump"] not in recorded]
    if not todo:
        return entry(date, None, None, {})
    snapshots = Path(data_dir) / "raw" / "snapshots"
    manifests = _manifests(snapshots)
    report = merge_reports(todo)
    report["first_import"] = any(
        m.get("source") == "seed" for r in todo for m in manifests
        if m.get("sha256") == r.get("previous_snapshot_sha256"))
    titles: dict[str, str] = {}
    for r in todo:  # oldest first, so the newest snapshot's title wins
        try:
            creators = json.loads((snapshots / r["snapshot"] / "creators.json").read_text(encoding="utf-8"))
            titles.update({c["id"]: c["title"] for c in creators})
        except (KeyError, OSError, ValueError):
            pass  # ids stand in for titles
    e = entry(date, report["dump"], report, titles)
    e["dumps"] = [r["dump"] for r in todo]
    return e


def merge_reports(reports: list[dict]) -> dict:
    """Fold import reports (oldest first) into one: added/deleted net out, updated counts add up.

    The result's `changes.updated` is a list whose length is the summed count (ids may repeat)."""
    added: dict[str, None] = {}
    deleted: dict[str, None] = {}
    updated: list[str] = []
    for r in reports:
        ch = r.get("changes", {})
        for i in [*ch.get("added", []), *ch.get("returned", [])]:
            if i in deleted:
                del deleted[i]  # deleted earlier in the window, back now: no net change
            else:
                added[i] = None
        for i in ch.get("deleted", []):
            if i in added:
                del added[i]  # added earlier in the window, gone again: no net change
            else:
                deleted[i] = None
        updated.extend(ch.get("updated", []))
    return {**reports[-1], "changes": {"added": list(added), "returned": [], "deleted": list(deleted),
                                       "updated": updated}}


def main(argv: list[str] | None = None) -> int:
    from pipeline.config import load_settings

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default=None, help="YYYY-MM-DD; default: today (local)")
    ap.add_argument("--data-dir", type=Path, default=None, help="default: DATA_DIR from settings")
    a = ap.parse_args(argv)
    data_dir = a.data_dir or load_settings().data_dir
    date = a.date or _date.today().isoformat()
    path = Path(data_dir) / "changes.json"
    e = build(data_dir, date, load(path))
    record(path, e)
    print(f"{date}: " + (f"dump {e['dump']}: +{len(e['added'])} -{len(e['deleted'])} ~{e['updated']}"
                         if e["dump"] else "no data changes"), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
