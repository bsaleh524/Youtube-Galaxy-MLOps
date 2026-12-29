# Plan 9 — "Hung out with" connections Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every creator on the galaxy gets a "Hung out with" list, built weekly from the Wikitubia dump by rules plus a local AI model that labels each candidate sentence, checked automatically against a hand-labelled test set.

**Architecture:** A new `connections` step (between `import_dump` and `pipeline`) streams the extracted dump, turns creator-to-creator wikilinks into candidate *mentions* (rules), labels uncached mentions with MLX-LM (Qwen2.5 Instruct, on-device), scores the model on `eval/connections_labels.yaml`, and, if it passes, writes `data/connections/current.json`. The build turns that into `connections.json` for the site, and the creator panel shows it.

**Tech Stack:** Python 3.11 (uv), mwparserfromhell, mlx-lm (new, Apple silicon), MLflow, PyYAML; TypeScript + Vitest for the site.

**Spec:** `docs/superpowers/specs/2026-12-28-plan-9-connections-design.md`

## Global Constraints

- $0: everything runs on the owner's Mac. The model runs on-device; no online AI calls. (Downloading the model weights from Hugging Face once is fine; send no personal details.)
- Creators are referenced by stable id (`fandom_<pageid>`), never title or array position.
- `data/` is gitignored; never commit generated files. `eval/connections_labels.yaml` *is* committed.
- Heavy imports (`mlx_lm`, `mlflow`) happen lazily inside functions; unit tests never load a real model (use a fake labeller). The `ci` dependency group stays torch- and mlx-free.
- Labels are exactly `hung_out`, `feud`, `mention`. Unparseable model output = `mention`.
- Model ids: `mlx-community/Qwen2.5-7B-Instruct-4bit` (default), `mlx-community/Qwen2.5-3B-Instruct-4bit` (allowed if it meets the same bar). Greedy decoding.
- Quality bar: accuracy ≥ 0.90 **and** at most 1 `feud` test item labelled `hung_out`. A failed check never replaces `current.json` and exits 0.
- A pair is kept when at least one mention (either direction) is `hung_out`; `feud` mentions do not remove it.
- Site shows names only (no wiki sentences). Panel: heading "Hung out with", above "Similar creators", max 12 then "Show all (N)", hidden when empty.
- Commit small, push to `plan-9-connections` after every commit; stage specific paths. Commit trailers:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_015qDmVLumbqjirrha4iSU2w`.

## Review Focus

1. **A link to a redirect, a lowercase first letter, `_` for spaces or a `#section` anchor** must still resolve to the creator (Task 1 test `test_resolves_redirects_and_title_variants`).
2. **A page that links the same creator several times, or links itself,** gives one mention per occurrence and none for itself (Task 1 test `test_self_links_ignored_repeats_kept`).
3. **The run is killed halfway through labelling** — a rerun must reuse every label already written and not double-write lines, including a half-written last line (Task 2 test `test_cache_survives_truncated_last_line`).
4. **The model or prompt version changes** — cached labels from the old one must not be reused (Task 2 test `test_key_changes_with_model_and_prompt`).
5. **No `data/connections/current.json` yet (first build, or the check never passed)** — the build still succeeds and the panel simply shows no "Hung out with" (Task 5 test `test_build_without_connections_file`; Task 6 test `hides section when there are none`).

---

## File Structure

| File | Responsibility |
|---|---|
| `pipeline/connections.yaml` (create) | Word lists (drama, not-content headings), hub ids, model id, prompt version, bar |
| `pipeline/connections_candidates.py` (create) | Pure rules: wikitext → mentions; title/redirect resolution |
| `pipeline/connections_label.py` (create) | Prompt, label parsing, JSONL cache, labelling loop, MLX labeller factory |
| `pipeline/connections.py` (create) | Pairs, test-set scoring, the step (`run`, skip logic, outputs, report), CLI |
| `pipeline/tracking.py` (modify) | `log_connections_eval` into experiment `connections` |
| `eval/connections_labels.yaml` (create) | ~150 hand-labelled mentions |
| `pipeline/run.py`, `pipeline/build_artifacts.py`, `Makefile`, `dags/galaxy_refresh.py`, `pyproject.toml` (modify) | Wiring |
| `web/src/data.ts`, `web/src/main.ts`, `web/src/ui/detail.ts`, `web/src/style.css` (modify) | Panel |
| Tests: `tests/test_connections_candidates.py`, `tests/test_connections_label.py`, `tests/test_connections.py`, `tests/test_connections_testset.py`, plus edits to `tests/test_build_artifacts.py`, `tests/test_run.py`, `tests/test_dag.py`, `tests/test_tracking.py`, `web/test/detail.test.ts`, `web/test/data.test.ts` |

---

### Task 1: Candidate mentions (rules)

**Files:**
- Create: `pipeline/connections.yaml`, `pipeline/connections_candidates.py`
- Test: `tests/test_connections_candidates.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Mention: src: str; dst: str; src_title: str; dst_title: str; section: str; sentence: str` (ids are creator ids).
  - `@dataclass(frozen=True) class Config: drama: re.Pattern; not_content: re.Pattern; hubs: frozenset[str]; model: str; prompt_version: str; min_accuracy: float; max_feud_leak: int`
  - `load_config(path: Path = DEFAULT_CONFIG) -> Config` (`DEFAULT_CONFIG = Path(__file__).with_name("connections.yaml")`).
  - `normalize_title(t: str) -> str` (strip, `_`→space, drop `#…`, upper-case first char).
  - `title_index(live: dict[str, str], redirects: dict[str, str]) -> Callable[[str], str | None]` — `live` is title→id; follows redirects up to 3 hops; returns id or None.
  - `page_links(wikitext: str, cfg: Config) -> list[tuple[str, str, str]]` — `(raw_target_title, section_path, sentence)` for every surviving wikilink.
  - `collect(pages: Iterable[Page], live: dict[str, str], cfg: Config) -> list[Mention]` — two passes over `pages` are not allowed (the dump is streamed): collect redirects and raw links in one pass, resolve after. Sorted by (src, dst, section, sentence).

- [ ] **Step 1: Write `pipeline/connections.yaml`** with keys `drama_words` (controvers, feud, lawsuit, allegation, scandal, drama, beef, accus, criticis, backlash, incident, diss, exposé/expose, response), `not_content_words` (favorite, favourite, my favorite pages, references, gallery, notes, licensing, see also, related), `hubs: []` (ids; filled in Task 7), `model: mlx-community/Qwen2.5-7B-Instruct-4bit`, `prompt_version: "1"`, `min_accuracy: 0.90`, `max_feud_leak: 1`. Words compile to one case-insensitive alternation each.

- [ ] **Step 2: Write the failing tests** (synthetic wikitext, no dump):

```python
def test_drama_and_not_content_sections_skipped():
    txt = "Intro with [[Bob]].\n== Controversies ==\n=== Feud with Carl ===\n[[Carl]] dissed.\n== Favorite YouTubers ==\n* [[Dan]]\n== Content ==\nHe collabed with [[Eve]]."
    got = [t for t, _, _ in page_links(txt, load_config())]
    assert got == ["Bob", "Eve"]

def test_nested_heading_inherits_parent():          # "=== Round 2 ===" under "== Feud with X ==" is skipped
def test_templates_tables_refs_galleries_stripped(): # links inside {{Infobox|friends=[[A]]}}, {| table |}, <ref>, <gallery> -> none
def test_list_item_is_its_own_sentence():            # "* Played with [[A]] and [[B]]" -> both, same sentence "Played with A and B"
def test_sentence_split_and_cut():                   # two sentences -> each link gets only its own; sentence <= 300 chars, contains the link label
def test_non_main_namespace_links_ignored():         # [[File:x.png]], [[Category:YouTubers]], [[User:Z]] -> none
def test_resolves_redirects_and_title_variants():
    idx = title_index({"Mini Ladd": "fandom_1"}, {"MiniLadd": "Mini Ladd", "Minilad": "MiniLadd"})
    assert idx("Mini_Ladd#Career") == "fandom_1"
    assert idx("mini_Ladd") == "fandom_1"           # only the first letter is case-folded
    assert idx("mini_ladd") is None
    assert idx("minilad") == "fandom_1"             # redirect chain, 2 hops
    assert idx("Nobody") is None
def test_self_links_ignored_repeats_kept():          # page A links A twice and B twice -> two Mentions to B, none to A
def test_hubs_and_non_live_dropped():                # dst in cfg.hubs or not in live -> no Mention
def test_collect_is_sorted_and_deterministic():      # same pages in another order -> identical list
```
- [ ] **Step 3: Run** `uv run pytest tests/test_connections_candidates.py -v` — Expected: FAIL (module not found).

- [ ] **Step 4: Implement** `pipeline/connections_candidates.py`. Use mwparserfromhell to drop templates/tags (`ref`, `gallery`, tables) and to read headings; render a link's sentence with labels (`[[A|the A]]` → "the A"). Sentence split: `(?<=[.!?])\s+` or newline; list lines (`*`, `#`) are one sentence each with the marker removed. Section path is `"Parent / Child"`; a section is skipped if any part matches `drama` or `not_content`.

- [ ] **Step 5: Run** the tests — Expected: PASS. Then `uv run ruff check pipeline tests`.

- [ ] **Step 6: Commit** `pipeline/connections.yaml pipeline/connections_candidates.py tests/test_connections_candidates.py` — "feat(connections): candidate mentions from wiki links". Push.

---

### Task 2: Labeller, prompt and cache

**Files:**
- Create: `pipeline/connections_label.py`
- Modify: `pyproject.toml` (add `"mlx-lm>=0.20; sys_platform == 'darwin' and platform_machine == 'arm64'"` to the `pipeline` group only), `uv.lock` (via `uv lock`)
- Test: `tests/test_connections_label.py`

**Interfaces:**
- Consumes: `Mention`, `Config` (Task 1).
- Produces:
  - `LABELS = ("hung_out", "feud", "mention")`
  - `Labeller = Callable[[list[Mention]], list[str]]` (one label per mention, same order)
  - `mention_key(model: str, prompt_version: str, m: Mention) -> str` — sha256 hex of model, prompt version, src_title, dst_title, section, sentence (joined with `\x1f`).
  - `build_prompt(m: Mention) -> list[dict]` — chat messages (system with the three label definitions from the spec §2 and 4–6 short examples covering collab, group member, feud outside a drama heading, passing mention; user with A, B, section, sentence). Ends asking for exactly one label word.
  - `parse_label(text: str) -> str` — first of LABELS found as a whole word (case-insensitive) in the output, else `"mention"`.
  - `class LabelCache: __init__(path: Path); get(key) -> str | None; put(key, label) -> None` (append + flush one JSON line `{"k":…, "l":…}`; on load, skip a malformed last line).
  - `label_all(mentions: list[Mention], labeller: Labeller, cache: LabelCache, model: str, prompt_version: str, batch: int = 16, progress: Callable[[int, int], None] | None = None) -> dict[str, str]` — key → label for every mention; only uncached keys go to `labeller`; identical keys are sent once.
  - `mlx_labeller(model_id: str) -> Labeller` — lazy `from mlx_lm import load, generate`; applies the tokenizer chat template, greedy, `max_tokens=4`; returns `parse_label` of each output. Not unit-tested (needs the real model); exercised in Task 7.

- [ ] **Step 1: Write the failing tests:**

```python
def test_key_changes_with_model_and_prompt():
    m = Mention("fandom_1","fandom_2","A","B","Content","A collabed with B.")
    assert mention_key("m1","1",m) != mention_key("m2","1",m) != mention_key("m1","2",m)
    assert mention_key("m1","1",m) == mention_key("m1","1",m)

def test_parse_label():
    assert parse_label(" Hung_out.") == "hung_out"
    assert parse_label("feud") == "feud"
    assert parse_label("I think: mention") == "mention"
    assert parse_label("???") == "mention"

def test_prompt_contains_both_names_and_sentence():  # user message has "A", "B", section, sentence; system lists the 3 labels
def test_only_uncached_sent_and_duplicates_once():   # fake labeller records calls; 3 mentions, 1 cached, 2 identical -> called with 1
def test_cache_persists_across_instances(tmp_path):  # put, new LabelCache(path).get -> same
def test_cache_survives_truncated_last_line(tmp_path):
    p = tmp_path / "labels.jsonl"
    p.write_text('{"k": "a", "l": "feud"}\n{"k": "b", "l": "hu', encoding="utf-8")
    c = LabelCache(p)
    assert c.get("a") == "feud" and c.get("b") is None
    c.put("b", "mention")
    assert LabelCache(p).get("b") == "mention"     # new line is valid even after the broken one
def test_progress_reports_done_and_total():          # progress called with (done, total), last call done == total
```

- [ ] **Step 2: Run** `uv run pytest tests/test_connections_label.py -v` — Expected: FAIL.

- [ ] **Step 3: Implement**, then `uv lock` and `uv sync`. `put` writes after a newline guard: if the file does not end in `\n`, write one first (this is how the truncated-line test stays valid).

- [ ] **Step 4: Run** the tests — Expected: PASS. `uv run python -c "import pipeline.connections_label"` must not import mlx (check `'mlx_lm' not in sys.modules`).

- [ ] **Step 5: Commit** `pipeline/connections_label.py tests/test_connections_label.py pyproject.toml uv.lock` — "feat(connections): local AI labeller with resumable cache". Push.

---

### Task 3: Pairs, scoring and the `connections` step

**Files:**
- Create: `pipeline/connections.py`
- Modify: `pipeline/tracking.py` (`_experiment_id(client, data_dir, name=EXPERIMENT)`; new `CONNECTIONS_EXPERIMENT = "connections"`; `log_connections_eval(report: dict, data_dir: Path) -> str`), `Makefile` (target `connections` = `$(PY) pipeline.connections`, add to `.PHONY` and help)
- Test: `tests/test_connections.py`, `tests/test_tracking.py`

**Interfaces:**
- Consumes: Tasks 1–2.
- Produces:
  - `build_edges(mentions: list[Mention], labels: dict[str, str], key: Callable[[Mention], str]) -> list[dict]` — `{a, b, mutual, hung_out, reasons:[{from, section, sentence, label}]}` with `a < b`; kept iff `hung_out >= 1`; `mutual` iff both directions have a `hung_out`; sorted by (a, b); reasons sorted by (from, section, sentence).
  - `neighbours(edges: list[dict], titles: dict[str, str]) -> dict[str, list[str]]` — id → connected ids, strongest first: mutual, then `hung_out` count desc, then title.
  - `load_testset(path: Path = TESTSET) -> list[tuple[Mention, str]]` (`TESTSET = Path("eval/connections_labels.yaml")`).
  - `score(items: list[tuple[Mention, str]], labeller: Labeller) -> dict` — `{n, accuracy, feud_leak, confusion: {gold: {pred: n}}, wrong: [{…mention, gold, pred}]}`; `feud_leak` = count of gold `feud` predicted `hung_out`.
  - `passes(s: dict, cfg: Config) -> bool`.
  - `run(data_dir: Path, xml: Path, dump_name: str, cfg: Config, labeller_factory: Callable[[str], Labeller] = mlx_labeller, testset: Path = TESTSET, log=…) -> dict` — the step (below). Returns the report.
  - `main(argv=None) -> int` — finds/extracts the newest dump the way `pipeline.import_dump.main` does (reuse `_extract_latest` and `dump_fetch.latest`), loads config, calls `run`, prints the report's summary JSON as the last stdout line, returns 0 (also on a failed check).
  - Output `data/connections/current.json` exactly as spec §5: `{dump, snapshot_sha256, model, prompt_version, eval: {accuracy, feud_leak}, edges}`, `json.dumps(…, ensure_ascii=False, indent=1, sort_keys=True)` + newline, written via tmp + rename.

`run` does, in order:
1. If `current.json` exists and its `dump`, `snapshot_sha256`, `model`, `prompt_version` all match → log "connections unchanged", return `{"skipped": True}`.
2. Score: eval cache `data/connections/eval.json` keyed by sha256(model + prompt_version + testset file bytes); on a miss, `score(load_testset(), labeller)`, store. Labeller is created lazily (only if scoring or labelling is needed).
3. If not `passes` → write the report with `"passed": false`, log the reason, leave `current.json` untouched, return.
4. `collect` mentions from `iter_pages(xml)` and the live titles of the current snapshot; `label_all` with a `LabelCache(data_dir/"connections"/"labels.jsonl")` and a progress logger (done/total, rate, ETA to stderr every ~30 s).
5. `build_edges`, write `current.json`.
6. Write `data/runs/connections-<dump_name>/report.json` and `report.md` (scores, confusion, wrong items, counts: mentions, labelled now vs cached, edges, creators with ≥ 1; the 25 highest-degree creators; full lists for VanossGaming, Markiplier, H3h3Productions, Mini Ladd if present), and `tracking.log_connections_eval(report, data_dir)` (params: model, prompt_version, dump; metrics: accuracy, feud_leak, edges, creators_connected; artifacts: report.json, report.md). MLflow errors are logged and do not fail the step.

- [ ] **Step 1: Write the failing tests** (fake labeller = a dict from sentence → label; fake pages = `Page` objects; tmp `data_dir` with a minimal snapshot via `pipeline.snapshot.write_snapshot`; a tiny test set YAML in tmp):

```python
def test_pair_kept_with_one_hung_out_even_with_feud():   # A->B hung_out, B->A feud -> kept, mutual False, hung_out 1
def test_pair_dropped_when_only_feud_and_mention():
def test_mutual_requires_both_directions():
def test_neighbours_order():                              # mutual first, then count, then title
def test_score_and_feud_leak():
    items = [(m1,"feud"),(m2,"feud"),(m3,"hung_out"),(m4,"mention")]
    s = score(items, fake({m1:"hung_out", m2:"feud", m3:"hung_out", m4:"hung_out"}))
    assert s["accuracy"] == 0.5 and s["feud_leak"] == 1 and s["n"] == 4
def test_passes_bar():                                    # 0.90 & leak 1 -> True; 0.89 -> False; leak 2 -> False
def test_run_writes_current_and_report(tmp_path):         # keys exactly as spec; a < b; report.md exists
def test_run_skips_when_inputs_unchanged(tmp_path):       # second run -> {"skipped": True}, labeller factory never called
def test_failed_check_keeps_last_good(tmp_path):          # existing current.json unchanged byte-for-byte; report passed False; exit code 0 from main
def test_eval_score_cached(tmp_path):                     # second run with a new dump name: test set not re-scored (factory labeller sees only new mentions)
def test_output_byte_identical(tmp_path):                 # delete current.json, rerun from the label cache -> identical bytes
```

`tests/test_tracking.py`: `test_log_connections_eval_separate_experiment` — run is in experiment "connections", has metrics accuracy and feud_leak.

- [ ] **Step 2: Run** `uv run pytest tests/test_connections.py tests/test_tracking.py -v` — Expected: FAIL.

- [ ] **Step 3: Implement** `pipeline/connections.py`, the tracking change and the Makefile target.

- [ ] **Step 4: Run** `uv run pytest -q` and `uv run ruff check .` — Expected: all pass.

- [ ] **Step 5: Commit** `pipeline/connections.py pipeline/tracking.py Makefile tests/test_connections.py tests/test_tracking.py` — "feat(connections): pairs, test-set check and the connections step". Push.

---

### Task 4: The hand-labelled test set

**Files:**
- Create: `eval/connections_labels.yaml`, `scripts/connections_candidates_sample.py` (helper: draws candidates for labelling; not part of the pipeline)
- Test: `tests/test_connections_testset.py`

**Interfaces:**
- Consumes: `collect`, `load_config`, `load_testset` (Tasks 1, 3).
- Produces: `eval/connections_labels.yaml`:

```yaml
# Hand-labelled candidate mentions for the connections check (pipeline/connections.py).
# Sentences are quoted from the YouTube Wiki (Fandom), CC BY-SA 3.0; each item links its source page.
# Labels: hung_out | feud | mention. Labelled 2026-12-28 by Claude; owner may correct.
items:
  - src: fandom_123
    dst: fandom_456
    src_title: VanossGaming
    dst_title: Terroriser
    section: "Content / Grand Theft Auto V"
    sentence: "…exact sentence as produced by collect()…"
    label: hung_out
    source: https://youtube.fandom.com/wiki/VanossGaming
```

- [ ] **Step 1: Write the failing test** `tests/test_connections_testset.py`:

```python
def test_testset_shape():
    items = load_testset()
    assert 140 <= len(items) <= 170
    counts = Counter(l for _, l in items)
    assert set(counts) == {"hung_out", "feud", "mention"}
    assert min(counts.values()) >= 40
    assert len({mention_key("x","x",m) for m, _ in items}) == len(items)   # no duplicates
def test_testset_has_sources_and_known_cases():   # every item has a fandom source URL; includes VanossGaming, Markiplier, H3h3Productions items
```

- [ ] **Step 2: Run it** — Expected: FAIL (file missing).

- [ ] **Step 3: Write the helper** `scripts/connections_candidates_sample.py --n 400 --seed 9 --out <scratch file>`: runs `collect` on the real extracted dump and prints candidates as YAML items (label blank), stratified: ~35% sentences with collab/group/co-host words, ~35% with conflict words outside drama sections, ~30% random; plus every candidate between the known pairs (VanossGaming's crew, Markiplier ↔ Bob/Wade pages, H3h3Productions ↔ Jordan B Peterson / Keffals / HasanAbi, Mini Ladd ↔ Terroriser). Output goes outside the repo (scratchpad), never `data/` commits.

- [ ] **Step 4: Label ~150 items by hand** (reading each sentence; this is judgement, not a model run) into `eval/connections_labels.yaml`, roughly a third per label, both directions of a few pairs, several list items. Label by the spec's definitions: a sentence about a past collab that also mentions a later feud is `hung_out` only if it states they made content/were in a group together; "reacted to", "responded to", "criticised", "exposed" are `feud`; "inspired by", "compared to", "subscribed to", "same event" are `mention`.

- [ ] **Step 5: Run** the test — Expected: PASS.

- [ ] **Step 6: Commit** `eval/connections_labels.yaml scripts/connections_candidates_sample.py tests/test_connections_testset.py` — "eval: hand-labelled connections test set". Push.

---

### Task 5: Pipeline wiring and the build file

**Files:**
- Modify: `pipeline/run.py` (`current_inputs` adds `"connections_sha256": file_sha256(data_dir / "connections" / "current.json")`), `pipeline/build_artifacts.py` (new `build(..., connections: dict[str, list[str]] | None = None)` writing `connections.json`; `main` loads `current.json` and passes `neighbours(edges, titles)`; docstring lists the file), `Makefile` (`refresh: fetch-dump import-dump connections pipeline record-changes`; top comment), `dags/galaxy_refresh.py` (task `connections` = `_make("connections", "connections", execution_timeout=timedelta(hours=12))` between `import_dump` and `pipeline`), `README.md`/`docs/DEPLOY.md` only where they list the weekly steps.
- Test: `tests/test_run.py`, `tests/test_build_artifacts.py`, `tests/test_dag.py`

**Interfaces:**
- Consumes: `neighbours` (Task 3), `current.json` format.
- Produces: build file `connections.json` = `{id: [ids]}` (only creators with ≥ 1; ids not in the model are dropped), listed in `manifest.json` `files`. Published automatically (publish uploads every non-worker build file).

- [ ] **Step 1: Write the failing tests:**

```python
# test_run.py
def test_current_inputs_includes_connections(tmp_path):   # key present; None without file; changes when file changes
# test_build_artifacts.py
def test_build_writes_connections(tmp_path):              # {id:[ids]} filtered to model ids, in manifest files
def test_build_without_connections_file(tmp_path):        # connections=None -> connections.json == {} and build succeeds
# test_dag.py: order becomes
#   ["fetch_dump", "import_dump", "connections", "pipeline", "record_changes", "publish"]
def test_connections_task_timeout(dag):                    # execution_timeout == timedelta(hours=12)
```

- [ ] **Step 2: Run** `uv run pytest tests/test_run.py tests/test_build_artifacts.py -v` and `make test-dag` — Expected: FAIL.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run** `uv run pytest -q`, `uv run ruff check .`, `make test-dag` — Expected: all pass.

- [ ] **Step 5: Commit** the modified files — "feat(connections): wire the step into refresh, DAG and build". Push.

---

### Task 6: "Hung out with" on the creator panel

**Files:**
- Modify: `web/src/data.ts` (`paths().connections`, `Loader.connections(): Promise<Record<string, string[]>>`, memoised like `neighbors`; a 404 resolves to `{}` so older builds without the file still work), `web/src/main.ts` (`app.connections` loaded lazily next to `loadNeighboursLater`; `showDetail` passes `connections` the same way as `neighbours`, visible creators only), `web/src/ui/detail.ts` (`connections: {id, title}[] | null` in the view), `web/src/style.css` (reuse the `neighbours` list style)
- Test: `web/test/detail.test.ts`, `web/test/data.test.ts`

**Interfaces:**
- Consumes: build file `connections.json` (Task 5).

- [ ] **Step 1: Write the failing tests** (Vitest, existing helpers):

```ts
it("shows Hung out with above Similar creators", ...)   // h3 order: "Hung out with", then "Similar creators"; buttons call onSelect(id)
it("hides section when there are none", ...)            // connections [] -> no "Hung out with" heading; null (still loading) -> no heading either
it("shows 12 then Show all (N)", ...)                   // 15 connections -> 12 buttons + "Show all (15)"; click -> 15 buttons, button gone
// data.test.ts
it("loads connections.json lazily and treats 404 as empty", ...)
```

- [ ] **Step 2: Run** `cd web && npx vitest run test/detail.test.ts test/data.test.ts` — Expected: FAIL.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run** `cd web && npm test && npx tsc --noEmit` — Expected: all pass, clean.

- [ ] **Step 5: Commit** — "feat(web): Hung out with list on the creator panel". Push.

---

### Task 7: First real run, model choice, owner summary

This task runs on the owner's Mac with the real dump and model; the controller does it (long-running, judgement).

**Files:**
- Modify: `pipeline/connections.yaml` (hub ids; `model` if 3B wins), `docs/NOTES.md` (new section "Plan 9 — connections"), `docs/TO_DELETE.md` (scratch outputs, if any)

- [ ] **Step 1: Score both models on the test set** (no full run yet): a one-off `uv run python -c` calling `score(load_testset(), mlx_labeller(<id>))` for 7B and 3B; record accuracy, feud leak and seconds per item in NOTES. Pick 3B only if it meets the bar *and* its feud leak is not worse than 7B's; else 7B. If neither meets the bar, revise the prompt (bump `prompt_version`), re-score; after 3 prompt rounds without passing, stop and report to the owner.
  Expected: chosen model passes (accuracy ≥ 0.90, feud leak ≤ 1).

- [ ] **Step 2: Fill the hub list:** run `collect` once, list the 40 highest-degree destination pages; add ids of pages that are platforms, games, companies or events (not people/groups) to `hubs`. Commit config — "chore(connections): hub list and model choice". Push.

- [ ] **Step 3: First full run:** `make connections` (background; hours). Expected: report `passed: true`, `current.json` written, counts in the report.

- [ ] **Step 4: Rebuild and preview:** `make pipeline` (Expected: a new build, gate passes), then `make preview`; check VanossGaming and Markiplier panels show "Hung out with". Rerun `make connections` — Expected: "connections unchanged".

- [ ] **Step 5: NOTES + owner summary:** add the numbers (mentions, labelled, edges, creators connected, model, scores, run time) to `docs/NOTES.md`; commit and push. Send the owner the path to `data/runs/connections-<dump>/report.md`. Publishing stays on the owner's go.

---

## Self-review notes

- Spec coverage: candidates §1 → T1; labels/cache/progress §2 → T2; pairs §3 → T3; quality check §4 → T3 (scoring, bar, keep-last-good, MLflow) + T4 (test set); outputs/wiring §5 → T3 (current.json, skip), T5 (inputs, refresh, DAG timeout, build file, missing file), T6 (panel); first full run + model choice → T7.
- The 3B-vs-7B measurement and the hub list are data-dependent, so they live in T7, not in code tasks.
