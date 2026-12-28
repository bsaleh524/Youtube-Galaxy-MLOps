# Plan 8: Chat Safeguards Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make chat fail gracefully at Cloudflare's daily cap, document the approximate rate limits (#9), and measure where the Worker's slow-CPU tail comes from (#1).

**Architecture:**
- The web chat panel gets a friendlier `offline` message.
- The Worker logs one line per chat request with its request number in the isolate.
- A small Python script reads `wrangler tail --format json` output and splits CPU times into the isolate's first request and later ones.
- A final, controller-run task deploys, measures and reports. The fix for #1 is chosen by the owner afterwards.

**Tech Stack:** TypeScript (vitest) for web and worker, Python 3 (pytest) for the script, wrangler.

**Spec:** `docs/superpowers/specs/2026-12-28-plan-8-chat-safeguards-design.md`

## Global Constraints

- No paid services. Cloudflare free plan only. No Durable Objects, no DNS moves (spec non-goals).
- New `offline` message, exactly: `Search can't be reached right now. It may be resting for today: try again later, or search by name above.`
- `resting`, `rate_limited`, `error` and `forbidden` messages stay unchanged.
- The Worker log line never contains the IP, the question or any header. The object it logs is exactly `{ isolate_req: <integer> }`.
- Rate-limit numbers stay: `PER_IP` 10/60 s, `GLOBAL` 300/60 s, per-isolate fallback 10/60 s.
- Deploying to the live Worker happens only on the owner's go (Task 4).
- Commits are small, staged by path (never `.env`, `data/`, `node_modules/`), and pushed to `plan-8-chat-safeguards` after each commit. Each commit message ends with:
  ```
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_015qDmVLumbqjirrha4iSU2w
  ```

## Review Focus

1. **Pretty-printed tail output.** `wrangler tail --format json` may print each event over several lines. The parser must read concatenated, multi-line JSON objects, not just one object per line. (Task 3: `test_parses_multiline_concatenated_events`.)
2. **Non-search events.** OPTIONS preflights, `/health`, and 429 or other non-200 answers must not be counted as searches, or the medians come out too low. (Task 3: `test_rows_keep_only_200_chat_posts`.)
3. **Events with no `cpuTime`.** These are skipped, not counted as 0 ms. (Task 3: `test_rows_skip_events_without_cpu`.)
4. **Privacy of the log line.** It must not leak the IP or the question, even on refused requests. (Task 2: `logs only the isolate request number`.)
5. **A capture with no chat requests.** The script prints a clear message and exits 1, with no traceback. (Task 3: `test_main_empty_capture_exits_1`.)

---

### Task 1: Friendlier offline message

**Files:**
- Modify: `web/src/ui/chat-panel.ts:10` (the `offline` entry in `MESSAGES`)
- Test: `web/test/chat-panel.test.ts` (the `explains every failure in plain words` case list)
- Modify: `docs/DEPLOY.md`, the "What visitors might see" list in the Cloudflare Worker section

**Interfaces:** none (copy change only).

- [ ] **Step 1: Update the test.** In `explains every failure in plain words`, change the `offline` case's expected text to the new message from Global Constraints. Keep the `error` case as `"Search is unavailable right now."`.
- [ ] **Step 2: Run it and watch it fail.** Run `cd web && npx vitest run test/chat-panel.test.ts`. Expected: FAIL on the offline case.
- [ ] **Step 3: Change the `offline` string** in `MESSAGES` to the exact new message.
- [ ] **Step 4: Run the web suite.** Run `cd web && npm test && npm run typecheck`. Expected: all pass.
- [ ] **Step 5: Update `docs/DEPLOY.md` "What visitors might see".**
  - Add a bullet for the new message: chat can't be reached. Either the Worker is down or slow (more than 10 s), or Cloudflare's daily cap of 100,000 Worker requests is used up; the cap resets 00:00 UTC. The browser can't tell these apart. The map keeps working.
  - Keep a bullet for `"Search is unavailable right now"` (any other Worker error).
  - Change the "Too many questions" bullet: the limits are approximate. Cloudflare counts per data centre and per Worker instance, so bursts get through (issue #9, closed as accepted). A refused request still counts toward the 100,000/day.
- [ ] **Step 6: Commit and push.**
  ```bash
  git add web/src/ui/chat-panel.ts web/test/chat-panel.test.ts docs/DEPLOY.md
  git commit -m "web: offline chat message mentions the daily rest (Plan 8)"   # plus the trailer lines
  git push
  ```

### Task 2: Isolate request number in the Worker log

**Files:**
- Modify: `worker/src/handler.ts` (`createHandler`)
- Test: `worker/test/chat.test.ts` (new `describe("request log")`)

**Interfaces:**
- Produces: for every `POST /api/chat`, including refused ones, one `console.log({ isolate_req: n })`. `n` starts at 1 for the first request of any route the handler sees. Task 3 reads this as a log message whose first element is an object with key `isolate_req`.

**Ruling (in the plan):** the counter counts every `fetch` the handler sees (so `/health` and preflights advance it), but only `POST /api/chat` logs. The first request after startup is what pays any startup cost, whatever its route. Cost if wrong: one miscounted request per isolate.

- [ ] **Step 1: Write the failing tests** in `worker/test/chat.test.ts`. Use `vi.spyOn(console, "log")` and a fresh `setup()` per test.
  - `logs only the isolate request number`: two chat POSTs log `[{ isolate_req: 1 }]` then `[{ isolate_req: 2 }]`. Assert with `toHaveBeenNthCalledWith`, and assert that `JSON.stringify(spy.mock.calls)` contains neither the question text nor the test IP.
  - `counts other routes but logs only chat`: `GET /health`, then a chat POST. Exactly one log call, `{ isolate_req: 2 }`.
  - `logs refused requests too`: with the `PER_IP` binding saying no, the answer is 429 and `{ isolate_req: 1 }` is logged.
- [ ] **Step 2: Run them and watch them fail.** Run `cd worker && npx vitest run test/chat.test.ts`. Expected: the 3 new tests FAIL (no log calls).
- [ ] **Step 3: Implement.** Add `let served = 0` in the `createHandler` closure. At the top of `fetch`, run `served++`. On the `/api/chat` POST path, call `console.log({ isolate_req: served })` before the rate-limit check. Add a one-line comment: why (issue #1, startup vs GC) and that it holds nothing personal.
- [ ] **Step 4: Run the worker suite.** Run `cd worker && npm test && npm run typecheck`. Expected: all pass, including the existing rate-limit tests.
- [ ] **Step 5: Commit and push.**
  ```bash
  git add worker/src/handler.ts worker/test/chat.test.ts
  git commit -m "worker: log each chat request's number within its isolate (issue #1)"   # plus the trailer lines
  git push
  ```

### Task 3: `scripts/tail_cpu.py` (CPU split from a tail capture)

**Files:**
- Create: `scripts/tail_cpu.py`
- Test: `tests/test_tail_cpu.py`. Load the script with `importlib.util.spec_from_file_location`, since `scripts/` is not a package.
- Modify: `docs/DEPLOY.md` "Checking the speed"; `docs/NOTES.md` (one row in the facts table)

**Interfaces:**
- Consumes: the Task 2 log shape, `logs[i].message[0] == {"isolate_req": n}`.
- Produces: CLI `uv run python scripts/tail_cpu.py CAPTURE_FILE [--limit-ms 10]`.
  - `parse_events(text: str) -> list[dict]`: reads concatenated JSON objects (one per line or pretty-printed) with `json.JSONDecoder.raw_decode` in a loop, skipping whitespace. Non-JSON text between objects (wrangler banners) is skipped up to the next `{`.
  - `rows(events: list[dict]) -> list[tuple[int | None, float]]`: one `(isolate_req, cpu_ms)` per event where `event.request.method == "POST"`, the URL path is `/api/chat`, `event.response.status == 200`, and `cpuTime` is present. `isolate_req` is `None` when no such log exists. `cpu_ms` is `float(cpuTime)`, which tail already reports in ms.
  - `summary(rs, limit_ms=10.0) -> dict`: keys `all`, `first` (`isolate_req == 1`) and `later` (`isolate_req > 1`). Each is `{"count", "p50", "p90", "p99"}`, using `numpy.percentile` with values rounded to 0.1, or `None` quantiles when the count is 0. Also `slow`: `{"count": k, "first": j}`, where `k` is rows over `limit_ms` and `j` is those with `isolate_req == 1`.
  - `main(argv) -> int`: prints a small table and the slow line, and returns 0. With no rows, it prints `no successful chat searches with CPU time in <file>` and returns 1.

- [ ] **Step 1: Write the failing tests** in `tests/test_tail_cpu.py`, using small inline event dicts built by a helper `ev(method, path, status, cpu, n)`.
  - `test_parses_multiline_concatenated_events`: two events, one `json.dumps(indent=2)` and one single-line, with a non-JSON banner line before them, give 2 events.
  - `test_rows_keep_only_200_chat_posts`: a 200 chat POST is kept; an OPTIONS, a GET `/health` and a 429 chat POST are dropped.
  - `test_rows_skip_events_without_cpu`.
  - `test_rows_missing_log_gives_none`.
  - `test_summary_splits_first_and_later`: rows `[(1, 20.0), (2, 2.0), (3, 3.0), (1, 25.0)]` give `first.count == 2`, `later.count == 2`, `slow == {"count": 2, "first": 2}`, and `all.p50 == 11.5`.
  - `test_main_empty_capture_exits_1`: `main([str(empty_file)]) == 1`, and capsys shows `no successful chat searches`.
- [ ] **Step 2: Run them and watch them fail.** Run `uv run pytest tests/test_tail_cpu.py -q`. Expected: FAIL (file not found).
- [ ] **Step 3: Implement `scripts/tail_cpu.py`** to the interface above. Give it a module docstring with the usage, the capture command (`cd worker && npx wrangler tail galaxy-chat --format json > <scratch file>`) and a note that `cpuTime` is in ms.
- [ ] **Step 4: Run the tests.** Run `uv run pytest tests/test_tail_cpu.py -q && uv run ruff check scripts/tail_cpu.py tests/test_tail_cpu.py`. Expected: 6 passed, ruff clean.
- [ ] **Step 5: Update the docs.**
  - `docs/DEPLOY.md` "Checking the speed": the primary method becomes capture with `wrangler tail --format json`, load with `SLEEP=7 scripts/chat_load.sh $WORKER_URL 60`, stop the tail, then run `scripts/tail_cpu.py`. `worker_cpu.py` stays as the alternative; it needs a valid `CLOUDFLARE_API_TOKEN`.
  - `docs/NOTES.md` facts table: correct the "CPU time measurement" row. Tail events carry `cpuTime`/`wallTime` in ms. Mark it "to verify in Task 4", and Task 4 updates it with the verified date.
- [ ] **Step 6: Run the full Python suite.** Run `uv run pytest -q`. Expected: all pass.
- [ ] **Step 7: Commit and push.**
  ```bash
  git add scripts/tail_cpu.py tests/test_tail_cpu.py docs/DEPLOY.md docs/NOTES.md
  git commit -m "scripts: tail_cpu.py splits Worker CPU into first and later isolate requests (issue #1)"   # plus the trailer lines
  git push
  ```

### Task 4: Deploy, measure, report (controller, owner's go)

This task is run by the controller, not an implementer subagent: it deploys to the live Worker and touches GitHub issues.

- [ ] **Step 1: Ask for the deploy go.** Confirm that `make publish-chat` would deploy the live build's index: the newest build's version must equal the live `/health` version. If they differ, stop and tell the owner.
- [ ] **Step 2: Deploy.** Run `make publish-chat`. Expected: `/health` reports the same version as before.
- [ ] **Step 3: Capture and load.**
  - Start `cd worker && npx wrangler tail galaxy-chat --format json > <scratchpad>/tail.json` in the background.
  - Run `SLEEP=7 scripts/chat_load.sh $WORKER_URL 60` (spaced, so mostly cold isolates), then `scripts/chat_load.sh $WORKER_URL 10` (a back-to-back burst).
  - Stop the tail.
  - If the capture has no `cpuTime`, stop. Tell the owner the fallback: a valid API token for `worker_cpu.py`, which gives quantiles only, with no per-isolate split.
- [ ] **Step 4: Analyse.** Run `uv run python scripts/tail_cpu.py <scratchpad>/tail.json`, and record the table.
- [ ] **Step 5: Write it up.**
  - Add a `docs/NOTES.md` section "Plan 8 — chat safeguards (2026-12-28)": the table, the conclusion (startup vs GC), and the verified tail-CPU fact row.
  - Commit and push.
  - Comment on #1 with the numbers. Close #9 with the reasoning from the spec ("approximate by design; graceful at the daily cap; firewall rule in reserve").
- [ ] **Step 6: Report to the owner.** Give the numbers and the fix options from the spec (shrink or split startup work, cut per-request allocation, or accept the tail), with a recommendation. #1 stays open until the owner picks.
