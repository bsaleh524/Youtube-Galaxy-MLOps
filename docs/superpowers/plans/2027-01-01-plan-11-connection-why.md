# Plan 11: Connection Strength + "Why" Box Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The "Hung out with" list fades by link strength, carries an AI-mistakes fine print, and opens a "why" box of quoted wiki sentences when a name is tapped.

**Architecture:** `build_artifacts` turns `data/connections/current.json` edges into `[id, level]` lists (connections.json) and per-creator quotes (detail shards). The web panel shades buttons by level and renders the why box from the already-loaded detail.

**Tech Stack:** Python 3.11 + pytest (pipeline), TypeScript + Vitest/happy-dom (web).

**Spec:** `docs/superpowers/specs/2027-01-01-plan-11-connection-why-design.md`

## Global Constraints

- Level rule: 3 = `mutual` and `hung_out >= 3`; 2 = `mutual` or `hung_out >= 2`; 1 = otherwise.
- Order unchanged: mutual first, then hung_out count desc, then title (`neighbours`).
- connections.json: `{id: [[other_id, level], ...]}`, live creators only on both ends.
- Quotes: hung_out sentences only, max 3 per pair, each ≤ 300 chars (cut with "…"), fields `page`, `url`, `text`.
- Fine print exact text: `Read from the YouTube Wiki by an AI; may include mistakes.`
- Box attribution exact text: `Quoted from the YouTube Wiki (CC BY-SA)`; each quote ends `— <page>'s page`.
- Wiki text is untrusted: `textContent` only; URLs through `safeUrl`.
- No tier names or numbers on the page. No new AI run. No data/JSON files committed.
- Detail shards grow ≤ 5 MB in total (size table); else cap 2 quotes per pair.

## Review Focus

- A pair whose quotes are all on the *other* creator's page: the box must still show them (quotes are stored on both creators).
- Opening creator B via "Go to B" while A's box is open: B's panel opens with no box open.
- Old build without `hung_out` in details: box shows only the Go button, no crash.
- A sentence containing `<script>` or an `&` renders literally.
- Level-1 text contrast ≥ 4.5:1 on `--panel-solid`.

---

### Task 1: Strength levels + quotes in the build

**Files:**
- Modify: `pipeline/connections.py` (add `strength`, `connection_lists`, `quotes_by_creator`)
- Modify: `pipeline/build_artifacts.py:103-117, 200-212, 321-334`
- Test: `tests/test_connections.py`, `tests/test_build_artifacts.py`

**Interfaces:**
- Produces: `strength(edge: dict) -> int` (1–3); `connection_lists(edges, titles) -> dict[str, list[list]]` (`[[other, level]]`, `neighbours` order); `quotes_by_creator(edges, records: dict[str, dict], cap=3, chars=300) -> dict[str, dict[str, list[dict]]]`.
- `build(..., connections: dict[str, list[list]] | None, quotes: dict | None = None)`; detail entry gains `hung_out` only when the creator has quotes.

- [ ] **Step 1: Write failing tests**

```python
def test_strength_levels():
    assert C.strength({"mutual": True, "hung_out": 3}) == 3
    assert C.strength({"mutual": True, "hung_out": 1}) == 2
    assert C.strength({"mutual": False, "hung_out": 2}) == 2
    assert C.strength({"mutual": False, "hung_out": 1}) == 1

def test_connection_lists_keep_neighbour_order_with_levels():
    # reuse edges_for(): a<->b mutual x3 (level 3), a->c once (level 1)
    ...
    assert C.connection_lists(edges, titles)["a"] == [["b", 3], ["c", 1]]

def test_quotes_both_sides_hung_out_only_capped_and_cut():
    # 4 hung_out sentences + 1 feud for pair (a, b); one sentence 400 chars
    q = C.quotes_by_creator(edges, records)
    assert len(q["a"]["b"]) == 3 and q["a"]["b"] == q["b"]["a"]
    assert all(x["text"] != "feud sentence" for x in q["a"]["b"])
    assert max(len(x["text"]) for x in q["a"]["b"]) <= 300 and q["a"]["b"][-1]["text"].endswith("…")
    assert set(q["a"]["b"][0]) == {"page", "url", "text"}
```

In `tests/test_build_artifacts.py`: update `test_build_writes_connections` / `test_connections_only_for_live_creators` to the `[[id, level]]` shape (dead ids still dropped), and add `test_detail_carries_hung_out_quotes` (creator with quotes has `hung_out`; one without has no key; quotes for removed creators dropped).

- [ ] **Step 2: Run, expect FAIL** — `uv run pytest -q tests/test_connections.py tests/test_build_artifacts.py` → AttributeError / shape mismatches.

- [ ] **Step 3: Implement.** `quotes_by_creator` walks `reasons` with `label == "hung_out"` in the edge's stored order, maps `from` → `page` (title) and `url` from `records`, cuts with `pipeline.textprep.cut` if it fits the "…" contract (else a local helper), and stores the same list under both ids. `build_artifacts.main` computes both from `current.json` and passes them; `build` filters both to live creators and adds `hung_out` to `_detail` output.

- [ ] **Step 4: Run, expect PASS**, then `uv run pytest -q` (whole suite) and `uv run ruff check pipeline tests`.

- [ ] **Step 5: Size check.** `uv run python -m pipeline.build_artifacts --out <scratch dir>` with the real data; compare detail shard total against the last build in `data/artifacts/galaxy/`. Record both numbers in NOTES. Over 5 MB → cap 2 and re-test.

- [ ] **Step 6: Commit + push** (`pipeline/connections.py pipeline/build_artifacts.py tests/...`).

### Task 2: Web — fading list, why box, fine print

**Files:**
- Modify: `web/src/data.ts` (connections type; `Detail.hung_out?`), `web/src/main.ts:68-100, 186-191`, `web/src/ui/detail.ts:1-14, 129-153`, `web/src/style.css` (~`.detail` rules)
- Test: `web/test/data.test.ts`, `web/test/detail.test.ts` (or the existing detail test file), `web/test/main*.test.ts` where connections are faked

**Interfaces:**
- Consumes: Task 1's shapes.
- `DetailView.connections: { id: string; title: string; level: 1 | 2 | 3 }[] | null`; `Detail.hung_out?: Record<string, { page: string; url: string; text: string }[]>`.

- [ ] **Step 1: Write failing tests** (happy-dom, render `renderDetail` with a fake view):
  - each connection `li` has class `s3`/`s2`/`s1` from its level; no text "Close friends"/"Collabed" anywhere;
  - fine print `p.conn-note` text equals the Global Constraints string, present only when the list is non-empty;
  - clicking a name: that button `aria-expanded="true"`, a `.why` box appears with one `p` per quote (text set literally — a quote `"<b>x</b> & y"` yields that exact `textContent` and no `b` element), each with a link to `url` and `— <page>'s page`, plus the attribution line; `onSelect` NOT called;
  - clicking the same name again removes the box; clicking another name switches it;
  - "Go to <title> →" calls `onSelect(id)`;
  - detail `"loading"` → box shows `Loading…`; detail without `hung_out` → box has only the Go button;
  - "Show all" keeps an open box open;
  - `data.test.ts`: loader returns the `[[id, level]]` shape; map highlight helper in main still gets plain ids.

- [ ] **Step 2: Run, expect FAIL** — `cd web && npx vitest run`.

- [ ] **Step 3: Implement.** Keep the open id in the panel's closure (reset whenever a different creator is rendered). CSS: three shades on `.neighbours li.s1/.s2/.s3 button` (border + background + text; verify level-1 contrast ≥ 4.5:1 with a quick computed check in the test or a comment with the ratio), `.why` box and `.conn-note` (~0.68rem, muted).

- [ ] **Step 4: Run, expect PASS** — `npx vitest run` and `npx tsc --noEmit`.

- [ ] **Step 5: Look at it.** `make preview` (or `npm run dev` against a local build), screenshot Markiplier's panel: closed, box open on Muyskerm, show-all; send to the owner.

- [ ] **Step 6: Commit + push.** Docs: NOTES Plan 11 section, README panel line.

### Finish (owner go required for each)

- PR → merge to main.
- `make pipeline` (rebuild with connections) → `make publish` (full galaxy publish).
- Then set `WEEKLY_CONNECTIONS = True` in `dags/galaxy_refresh.py` (its test asserts False today: flip the test too) in a small follow-up PR.
