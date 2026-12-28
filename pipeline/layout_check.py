"""Layout lineage checks: how far did the map move, and has the owner approved a new layout?

    uv run python -m pipeline.layout_check approve [--version V]
    uv run python -m pipeline.layout_check compare OLD_BUILD NEW_BUILD

A build's manifest records the layout lineage (the cold t-SNE fit it descends from). Builds
with the same lineage as the live build must stay put (movement after alignment, see
`movement`). A new lineage is a different map: it needs the owner's approval, recorded in
data/layout_approvals.json by `approve` (`make approve-layout`).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from pipeline import clusterlib


def movement(new_ids, new_pos, old_ids, old_pos) -> dict | None:
    """Per-creator move after aligning new onto old, as a share of the old map's width."""
    new_pos, old_pos = np.asarray(new_pos, float), np.asarray(old_pos, float)
    old_index = {i: n for n, i in enumerate(old_ids)}
    pairs = [(n, old_index[i]) for n, i in enumerate(new_ids) if i in old_index]
    if len(pairs) < new_pos.shape[1] + 1:
        return None
    sn = np.array([a for a, _ in pairs])
    so = np.array([b for _, b in pairs])
    aligned = clusterlib.procrustes_align(new_pos, old_pos, sn, so)
    shared_old = old_pos[so]
    width = float(np.ptp(shared_old, axis=0).max())
    d = np.linalg.norm(aligned[sn] - shared_old, axis=1) / width
    return {
        "shared": len(pairs),
        "median": float(np.median(d)),
        "p95": float(np.percentile(d, 95)),
        "max": float(d.max()),
    }


def load_build_layout(build_dir: Path):
    build_dir = Path(build_dir)
    nodes = json.loads((build_dir / "nodes.json").read_text(encoding="utf-8"))
    manifest = json.loads((build_dir / "manifest.json").read_text(encoding="utf-8"))
    xy2 = np.column_stack([nodes["x2"], nodes["y2"]]).astype(float)
    xyz3 = np.column_stack([nodes["x3"], nodes["y3"], nodes["z3"]]).astype(float)
    return list(nodes["id"]), xy2, xyz3, manifest.get("layout")


def _lineage(layout: dict | None) -> str | None:
    return (layout or {}).get("lineage")


def _approvals(path: Path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("approved", [])


def status(build_dir: Path, live_dir: Path | None, approvals: Path) -> dict:
    ids, xy2, xyz3, layout = load_build_layout(build_dir)
    lineage = _lineage(layout)
    out = {
        "lineage": lineage,
        "live_lineage": None,
        "live_version": None,
        "live_missing": False,
        "approved": lineage is not None and any(a.get("lineage") == lineage for a in _approvals(approvals)),
        "move2d": None,
        "move3d": None,
    }
    if live_dir is None:
        return out
    live_dir = Path(live_dir)
    out["live_version"] = live_dir.name
    if not (live_dir / "nodes.json").exists() or not (live_dir / "manifest.json").exists():
        out["live_missing"] = True
        return out
    old_ids, old2, old3, old_layout = load_build_layout(live_dir)
    out["live_lineage"] = _lineage(old_layout)
    if lineage is not None and lineage == out["live_lineage"]:
        out["move2d"] = movement(ids, xy2, old_ids, old2)
        out["move3d"] = movement(ids, xyz3, old_ids, old3)
    return out


def approve(build_dir: Path, approvals: Path, live_dir: Path | None) -> str | None:
    """Record the build's lineage as owner-approved. No-op if it has none or is the live one."""
    build_dir = Path(build_dir)
    _, _, _, layout = load_build_layout(build_dir)
    lineage = _lineage(layout)
    if lineage is None:
        return None
    live_manifest = Path(live_dir) / "manifest.json" if live_dir is not None else None
    if live_manifest and live_manifest.exists() and _lineage(load_build_layout(live_dir)[3]) == lineage:
        return None
    version = json.loads((build_dir / "manifest.json").read_text(encoding="utf-8"))["version"]
    entries = _approvals(approvals)
    entries.append({
        "lineage": lineage,
        "version": version,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    })
    Path(approvals).write_text(json.dumps({"approved": entries}, indent=1), encoding="utf-8")
    return lineage


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("approve", help="approve the build's new layout lineage")
    p.add_argument("--version", help="build version (default: newest build)")
    c = sub.add_parser("compare", help="print movement between two build directories")
    c.add_argument("old_build", type=Path)
    c.add_argument("new_build", type=Path)
    a = ap.parse_args(argv)

    if a.cmd == "compare":
        oi, o2, o3, _ = load_build_layout(a.old_build)
        ni, n2, n3, _ = load_build_layout(a.new_build)
        print(json.dumps({"2d": movement(ni, n2, oi, o2), "3d": movement(ni, n3, oi, o3)}, indent=1))
        return 0

    from pipeline.config import load_settings
    from pipeline.gate import previous_publish
    from pipeline.publish import newest_build

    data_dir = load_settings().data_dir
    galaxy = data_dir / "artifacts" / "galaxy"
    build = galaxy / a.version if a.version else newest_build(galaxy)
    prev = previous_publish(data_dir)
    live = galaxy / prev["version"] if prev else None
    lineage = approve(build, data_dir / "layout_approvals.json", live)
    if lineage is None:
        print(f"nothing to approve for {build.name}: no layout lineage, or it is the live one",
              file=sys.stderr)
        return 0
    print(f"approved layout {lineage} (build {build.name})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
