"""Run the local pipeline once: embed → cluster (assign) → build → evaluate → gate. Never publishes.
Each step runs in its own process (torch and numba segfault when they share one).

    uv run python -m pipeline.run [--force]

Skips everything and prints "nothing changed" when the newest build made from the same inputs
(the current snapshot's sha256, data/cluster_names.json and the model's fit run; each build
records these in its manifest under "inputs") also passed its quality gate. If that build failed
the gate or has no gate result, it stops with exit 1 instead: a rerun must never turn a failed
gate into a green "skipped" run. `--force` always rebuilds.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path


def file_sha256(path: Path) -> str | None:
    path = Path(path)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def current_inputs(data_dir: Path) -> dict:
    from pipeline.snapshot import load_current

    data_dir = Path(data_dir)
    _, manifest = load_current(data_dir / "raw")
    model_json = data_dir / "model" / "galaxy" / "model.json"
    fit_run = json.loads(model_json.read_text(encoding="utf-8")).get("fit_run_id") if model_json.exists() else None
    return {
        "snapshot_sha256": manifest["sha256"],
        "cluster_names_sha256": file_sha256(data_dir / "cluster_names.json"),
        "fit_run_id": fit_run,
        "connections_sha256": file_sha256(data_dir / "connections" / "current.json"),
    }


def _builds_newest_first(artifacts: Path) -> list[tuple[str, dict]]:
    """(version, manifest) for every build with a manifest, newest first."""
    builds = sorted(p for p in Path(artifacts).glob("*") if p.is_dir() and not p.name.startswith("."))
    out = []
    for b in reversed(builds):
        m = b / "manifest.json"
        if m.exists():
            manifest = json.loads(m.read_text(encoding="utf-8"))
            out.append((manifest.get("version") or b.name, manifest))
    return out


def matching_build(artifacts: Path, inputs: dict) -> str | None:
    """The version of the newest build made from `inputs`, or None."""
    return next((v for v, m in _builds_newest_first(artifacts) if m.get("inputs") == inputs), None)


Step = tuple[str, Callable[[list[str]], int]]
STEP_NAMES = ["embed", "cluster", "build", "evaluate", "gate"]
STEP_MODULES = ["embed", "cluster", "build_artifacts", "evaluate", "gate"]


def subprocess_steps(runner=subprocess.run) -> list[Step]:
    """One step per module, each in its own Python process.

    Torch (embed) and numba (cluster) crash with a segfault when they share a process,
    so no step may run in the same process as another. `runner` is injectable for tests.
    """

    def make(module: str) -> Callable[[list[str]], int]:
        def step(argv: list[str]) -> int:
            return runner([sys.executable, "-m", f"pipeline.{module}", *argv]).returncode

        return step

    return list(zip(STEP_NAMES, (make(m) for m in STEP_MODULES), strict=True))


def run(data_dir: Path, steps: list[Step], force: bool = False, log=print) -> dict:
    """Run steps in order unless inputs match the last build. Returns a summary."""
    data_dir = Path(data_dir)
    if not force and (data_dir / "model" / "galaxy" / "model.json").exists():
        version = matching_build(data_dir / "artifacts" / "galaxy", current_inputs(data_dir))
        if version is not None:
            from types import SimpleNamespace

            from pipeline.publish import gate_ok  # stdlib-only module; no torch/numba here

            ok, why = gate_ok(SimpleNamespace(data_dir=data_dir), version)
            if not ok:
                hint = ""
                gate_file = data_dir / "runs" / f"eval-{version}" / "gate.json"
                if gate_file.exists():
                    failed = [c["name"] for c in json.loads(gate_file.read_text(encoding="utf-8")).get("checks", [])
                              if not c.get("passed")]
                    if failed == ["layout"]:
                        hint = (" It is only waiting for layout review: preview it, then "
                                "`make approve-layout` (docs/DEPLOY.md, New layout review).")
                raise SystemExit(
                    f"the last build from these inputs ({version}) did not pass the gate ({why}); "
                    "fix it (`make eval`, `make gate`, or rebuild with --force), "
                    "or publish it by hand with --no-gate." + hint)
            log(f"nothing changed since build {version} (gate passed); skipping (use --force to rebuild)")
            return {"skipped": True, "seconds": {}}
    seconds = {}
    for name, fn in steps:
        t = time.perf_counter()
        code = fn([])
        seconds[name] = round(time.perf_counter() - t, 1)
        if code:
            raise SystemExit(f"step {name} failed with exit code {code}")
        log(f"{name}: {seconds[name]} s")
    return {"skipped": False, "seconds": seconds}


def main(argv: list[str] | None = None) -> int:
    from pipeline.config import load_settings

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="run even if nothing changed")
    a = ap.parse_args(argv)
    settings = load_settings()
    steps = subprocess_steps()  # a failing gate stops the run with exit 1
    log = lambda s: print(s, file=sys.stderr)
    summary = run(settings.data_dir, steps, force=a.force, log=log)
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
