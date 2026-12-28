"""Split the chat Worker's per-request CPU time into each isolate's first request and later ones (issue #1).

Capture, send load, then stop the tail (Ctrl-C):

    cd worker && npx wrangler tail galaxy-chat --format json > <scratch file>
    SLEEP=7 scripts/chat_load.sh $WORKER_URL 60
    uv run python scripts/tail_cpu.py <scratch file> [--limit-ms 10]

The Worker logs `{ isolate_req: n }` once per chat request, so n == 1 is an isolate's first request.
Tail reports `cpuTime` and `wallTime` in milliseconds. Only successful (200) POST /api/chat events count.
"""

from __future__ import annotations

import argparse
import json
import sys
from urllib.parse import urlparse

import numpy as np


def parse_events(text: str) -> list[dict]:
    """Read concatenated JSON objects (one per line or pretty-printed), skipping any text between them."""
    dec = json.JSONDecoder()
    out: list[dict] = []
    i = 0
    while True:
        i = text.find("{", i)
        if i < 0:
            return out
        try:
            obj, i = dec.raw_decode(text, i)
        except json.JSONDecodeError:
            i += 1
            continue
        if isinstance(obj, dict):
            out.append(obj)


def _fields(e: dict) -> tuple[str | None, str, int | None, object, int | None, str | None]:
    """The only place that knows the tail event shape: (method, path, status, cpuTime, isolate_req, outcome)."""
    event = e.get("event") or {}
    req = event.get("request") or {}
    method = req.get("method")
    path = urlparse(req.get("url") or "").path
    status = (event.get("response") or {}).get("status")
    n = None
    for log in e.get("logs") or []:
        msg = log.get("message") if isinstance(log, dict) else None
        first = msg[0] if isinstance(msg, list) and msg else None
        if isinstance(first, dict) and isinstance(first.get("isolate_req"), int):
            n = first["isolate_req"]
            break
    return method, path, status, e.get("cpuTime"), n, e.get("outcome")


def rows(events: list[dict]) -> list[tuple[int | None, float]]:
    out = []
    for e in events:
        method, path, status, cpu, n, _ = _fields(e)
        if method == "POST" and path == "/api/chat" and status == 200 and cpu is not None:
            out.append((n, float(cpu)))
    return out


def failed_rows(events: list[dict]) -> list[int | None]:
    """isolate_req of each chat POST whose outcome is present and not "ok" (e.g. exceededCpu), often with no response."""
    out = []
    for e in events:
        method, path, _, _, n, outcome = _fields(e)
        if method == "POST" and path == "/api/chat" and outcome is not None and outcome != "ok":
            out.append(n)
    return out


def _stats(vals: list[float]) -> dict:
    if not vals:
        return {"count": 0, "p50": None, "p90": None, "p99": None}
    p50, p90, p99 = (round(float(np.percentile(vals, q)), 1) for q in (50, 90, 99))
    return {"count": len(vals), "p50": p50, "p90": p90, "p99": p99}


def summary(rs: list[tuple[int | None, float]], limit_ms: float = 10.0, failed: list[int | None] = ()) -> dict:
    slow = [(n, c) for n, c in rs if c > limit_ms]
    return {
        "all": _stats([c for _, c in rs]),
        "first": _stats([c for n, c in rs if n == 1]),
        "later": _stats([c for n, c in rs if n is not None and n > 1]),
        "slow": {"count": len(slow), "first": sum(1 for n, _ in slow if n == 1)},
        "failed": {"count": len(failed), "first": sum(1 for n in failed if n == 1)},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("capture")
    ap.add_argument("--limit-ms", type=float, default=10.0)
    a = ap.parse_args(argv)
    with open(a.capture, encoding="utf-8") as f:
        events = parse_events(f.read())
    rs, failed = rows(events), failed_rows(events)
    if not rs and not failed:
        print(f"no successful chat searches with CPU time in {a.capture}")
        return 1
    s = summary(rs, a.limit_ms, failed)
    print(f"{'':8}{'count':>7}{'p50':>8}{'p90':>8}{'p99':>8}   (ms)")
    for name in ("all", "first", "later"):
        d = s[name]
        cells = "".join(f"{'-' if d[k] is None else d[k]:>8}" for k in ("p50", "p90", "p99"))
        print(f"{name:8}{d['count']:>7}{cells}")
    print(f"over {a.limit_ms:g} ms: {s['slow']['count']} of {len(rs)}, {s['slow']['first']} of them first requests")
    print(f"failed (exceededCpu etc.): {s['failed']['count']}, {s['failed']['first']} of them first requests")
    if rs and all(c == 0 for _, c in rs):
        print("warning: every CPU time is 0 — check the capture")
    return 0


if __name__ == "__main__":
    sys.exit(main())
