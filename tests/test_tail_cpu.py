import importlib.util
import json
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "tail_cpu", Path(__file__).resolve().parent.parent / "scripts" / "tail_cpu.py"
)
tc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tc)


def ev(method, path, status, cpu, n, outcome=None):
    e = {
        "event": {
            "request": {"url": f"https://galaxy-chat.example.workers.dev{path}", "method": method},
            "response": {"status": status},
        },
        "logs": [],
    }
    if outcome is not None:
        e["outcome"] = outcome
    if status is None:
        del e["event"]["response"]
    if cpu is not None:
        e["cpuTime"] = cpu
        e["wallTime"] = cpu
    if n is not None:
        e["logs"] = [{"message": [{"isolate_req": n}], "level": "log", "timestamp": 1}]
    return e


def test_parses_multiline_concatenated_events():
    a = ev("POST", "/api/chat", 200, 3.0, 1)
    b = ev("POST", "/api/chat", 200, 4.0, 2)
    text = "Successfully created tail, expires at ...\nConnected to galaxy-chat\n" + json.dumps(a, indent=2) + "\n" + json.dumps(b) + "\n"
    assert len(tc.parse_events(text)) == 2


def test_rows_keep_only_200_chat_posts():
    events = [
        ev("POST", "/api/chat", 200, 3.0, 1),
        ev("OPTIONS", "/api/chat", 204, 0.5, None),
        ev("GET", "/health", 200, 0.5, None),
        ev("POST", "/api/chat", 429, 1.0, 2),
    ]
    assert tc.rows(events) == [(1, 3.0)]


def test_rows_skip_events_without_cpu():
    assert tc.rows([ev("POST", "/api/chat", 200, None, 1)]) == []


def test_rows_missing_log_gives_none():
    assert tc.rows([ev("POST", "/api/chat", 200, 2.5, None), {}]) == [(None, 2.5)]


def test_summary_splits_first_and_later():
    s = tc.summary([(1, 20.0), (2, 2.0), (3, 3.0), (1, 25.0)])
    assert s["first"]["count"] == 2
    assert s["later"]["count"] == 2
    assert s["slow"] == {"count": 2, "first": 2}
    assert s["all"]["p50"] == 11.5


def test_main_empty_capture_exits_1(tmp_path, capsys):
    f = tmp_path / "empty.json"
    f.write_text("")
    assert tc.main([str(f)]) == 1
    assert "no successful chat searches" in capsys.readouterr().out


def test_summary_counts_failed_outcomes():
    events = [
        ev("POST", "/api/chat", 200, 3.0, 2, "ok"),
        ev("POST", "/api/chat", None, 10.0, 1, "exceededCpu"),
        ev("POST", "/api/chat", None, None, 3, "exception"),
        ev("GET", "/health", None, 0.1, None, "exception"),
        ev("OPTIONS", "/api/chat", None, 0.1, None, "exceededCpu"),
    ]
    assert tc.rows(events) == [(2, 3.0)]
    s = tc.summary(tc.rows(events), failed=tc.failed_rows(events))
    assert s["failed"] == {"count": 2, "first": 1}
    assert s["all"]["count"] == 1


def test_summary_failed_defaults_to_zero():
    assert tc.summary([(1, 2.0)])["failed"] == {"count": 0, "first": 0}


def test_main_prints_table(tmp_path, capsys):
    events = [
        ev("POST", "/api/chat", 200, 25.0, 1, "ok"),
        ev("POST", "/api/chat", 200, 2.0, 2, "ok"),
        ev("POST", "/api/chat", 200, 3.0, 3, "ok"),
        ev("POST", "/api/chat", None, 10.0, 1, "exceededCpu"),
    ]
    f = tmp_path / "cap.json"
    f.write_text("\n".join(json.dumps(e, indent=2) for e in events))
    assert tc.main([str(f)]) == 0
    out = capsys.readouterr().out
    assert "first" in out and "later" in out
    assert "over 10 ms: 1 of 3, 1 of them first requests" in out
    assert "failed (exceededCpu etc.): 1, 1 of them first requests" in out
    assert "warning" not in out


def test_main_warns_when_all_cpu_zero(tmp_path, capsys):
    f = tmp_path / "cap.json"
    f.write_text(json.dumps(ev("POST", "/api/chat", 200, 0, 1, "ok")))
    assert tc.main([str(f)]) == 0
    assert "warning: every CPU time is 0 — check the capture" in capsys.readouterr().out
