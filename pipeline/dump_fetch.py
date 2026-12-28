"""Fetch the official Wikitubia XML dump when it changes.

    uv run python -m pipeline.dump_fetch [--dumps-dir data/dumps]

Sends a HEAD request, compares the ETag with the newest entry in <dumps-dir>/index.json and
downloads the .7z only when it differs. Files are named <YYYYMMDD>-<etag8>.xml.7z. A download
whose size disagrees with Content-Length is discarded, and one whose sha256 matches a stored
dump is deleted (no new dump). Prints a human message to stderr and a final JSON line
{"new", "path", "etag"} to stdout. Exit 0.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests

DUMP_URL = "https://s3.amazonaws.com/wikia_xml_dumps/y/yo/youtube_pages_current.xml.7z"
USER_AGENT = "youtube-galaxy-bot/0.1"


@dataclass
class DumpInfo:
    path: Path
    etag: str
    last_modified: str
    size: int
    sha256: str
    fetched_at: str
    seen_etags: list[str] = field(default_factory=list)  # ETags whose content was a duplicate


def dump_name(last_modified: str, etag: str) -> str:
    day = parsedate_to_datetime(last_modified).strftime("%Y%m%d")
    return f"{day}-{etag.strip(chr(34))[:8]}.xml.7z"


def _head(url: str) -> dict:
    r = requests.head(url, headers={"User-Agent": USER_AGENT}, allow_redirects=True, timeout=60)
    r.raise_for_status()
    return dict(r.headers)


def _get(url: str, dest: Path) -> None:
    with requests.get(url, headers={"User-Agent": USER_AGENT}, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            f.writelines(r.iter_content(1 << 20))


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _read_index(dumps_dir: Path) -> list[DumpInfo]:
    p = Path(dumps_dir) / "index.json"
    if not p.exists():
        return []
    return [DumpInfo(**{**e, "path": Path(e["path"])}) for e in json.loads(p.read_text())]


def _write_index(dumps_dir: Path, entries: list[DumpInfo]) -> None:
    p = Path(dumps_dir) / "index.json"
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps([{**asdict(e), "path": str(e.path)} for e in entries], indent=2))
    os.replace(tmp, p)


def latest(dumps_dir: Path) -> DumpInfo | None:
    entries = _read_index(dumps_dir)
    return entries[-1] if entries else None


def fetch(dumps_dir: Path, head=_head, get=_get, now=_now) -> DumpInfo | None:
    """Download the dump if its ETag is new. None = nothing new kept."""
    dumps_dir = Path(dumps_dir)
    dumps_dir.mkdir(parents=True, exist_ok=True)
    headers = {k.lower(): v for k, v in head(DUMP_URL).items()}
    etag, lm = headers["etag"], headers["last-modified"]
    entries = _read_index(dumps_dir)
    if any(etag == e.etag or etag in e.seen_etags for e in entries):
        return None
    dest = dumps_dir / dump_name(lm, etag)
    part = dest.with_name(dest.name + ".part")
    try:
        get(DUMP_URL, part)
        size = part.stat().st_size
        expected = headers.get("content-length")
        if expected is not None and int(expected) != size:
            raise ValueError(f"size mismatch: Content-Length {expected}, downloaded {size}")
        h = hashlib.sha256()
        with open(part, "rb") as f:
            while chunk := f.read(1 << 20):
                h.update(chunk)
        sha = h.hexdigest()
        dup = next((e for e in entries if e.sha256 == sha), None)
        if dup is not None:
            part.unlink()
            dup.seen_etags.append(etag)
            _write_index(dumps_dir, entries)
            return None
        os.replace(part, dest)
    finally:
        part.unlink(missing_ok=True)
    info = DumpInfo(dest, etag, lm, size, sha, now())
    _write_index(dumps_dir, [*entries, info])
    return info


def extract_xml(archive: Path, out_dir: Path) -> Path:
    import py7zr

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with py7zr.SevenZipFile(archive) as z:
        z.extractall(path=out_dir)
    xmls = sorted(out_dir.rglob("*.xml"))
    if not xmls:
        raise ValueError(f"no .xml in {archive}")
    return xmls[0]


def main(argv=None) -> int:
    from pipeline.config import load_settings

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dumps-dir", type=Path, default=None)
    args = ap.parse_args(argv)
    dumps_dir = args.dumps_dir or load_settings().data_dir / "dumps"
    info = fetch(dumps_dir)
    if info is None:
        cur = latest(dumps_dir)
        print("no new dump", file=sys.stderr)
        out = {
            "new": False,
            "path": str(cur.path) if cur else None,
            "etag": cur.etag if cur else None,
        }
    else:
        print(f"downloaded {info.path.name} ({info.size:,} bytes)", file=sys.stderr)
        out = {"new": True, "path": str(info.path), "etag": info.etag}
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
