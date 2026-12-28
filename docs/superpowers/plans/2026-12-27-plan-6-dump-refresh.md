# Plan 6: Wikitubia Dump Refresh Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refresh the creator data from the official Wikitubia XML dump with deterministic code, every Sunday.

- Deleted creators stay on the map, marked.
- Every channel on a page is shown and searchable.
- The map has a removed-creators toggle and a weekly "Data changes" panel.

**Architecture:**

1. `dump_fetch` stores each unique dump under `data/dumps/`.
2. `wikidump` holds the pure parsing functions: XML → pages → creator records with channels.
3. `import_dump` merges the parsed records with the previous snapshot by id, marks deleted creators, and writes a normal raw snapshot plus a report.
4. Everything downstream (embed → cluster assign → build → eval → gate → publish) is the existing pipeline, extended to carry `channels` and `wiki_status` through to the site and the Worker.
5. `changes` keeps a weekly history that the site shows.
6. A thin Airflow DAG runs it all on Sundays.

**Tech Stack:**
- Python 3.11, with `py7zr` and `mwparserfromhell` (both new and pinned), `xml.etree.ElementTree.iterparse` and `requests`.
- TypeScript (web: Vite + deck.gl; Worker: Cloudflare), with vitest for tests.
- Airflow 3.4.0 (its own venv), via the existing scripts.

**Spec:** `docs/superpowers/specs/2026-12-27-plan-6-dump-refresh-design.md`

## Global Constraints

- **Dump URL:** `https://s3.amazonaws.com/wikia_xml_dumps/y/yo/youtube_pages_current.xml.7z`. The only requests to Fandom are a weekly HEAD on it and a GET when its `ETag` changed.
- **User-Agent:** `youtube-galaxy-bot/0.1`. No personal details in any request.
- **Determinism:** the same dump plus the same previous snapshot gives a byte-identical `creators.json`. No LLM decides what a page says or which pages are creators.
- **Storage:** dumps live in `data/dumps/`, kept once per unique sha256. Never commit `data/` or dumps. Synology is issue #3, not this plan.
- **Creator rule:** a namespace-0, non-redirect page with a category ending in `YouTubers` admits a new id. Ids already in the previous snapshot stay tracked while the page exists as an article.
- **Deleted creators:** they keep every last-known field and get `wiki_status: "deleted"` and `deleted_seen: <dump date YYYY-MM-DD>`. A deleted id that comes back becomes `"live"` again.
- **Ids:** `fandom_<pageid>`, never by position. Channels belong to their page's creator: no dot per channel.
- **Name removal:** channel names are removed from embedding text, with the same rules as titles (length ≥ 3, not a protected topic word).
- **Archive link:** a deleted creator's source link is `https://web.archive.org/web/<wiki url>`, labelled "Archived wiki page". Badge copy: `Removed from Wikitubia (noticed <date>)`.
- **Footer copy:** `Updates weekly, every Sunday · Data changes`. A quiet week reads `No data changes this week`.
- **Toggle:** "Removed creators", off by default, remembered with the other settings.
- **First import:** published with `--no-gate` (owner, 2026-12-27; recall drift is issue #15). Becoming champion afterwards is a documented manual step. Later weekly runs are gated.
- **Rules carried over:**
  - $0/month; Hostinger stays static-only;
  - the Python and Worker name lookups must agree (shared fixture);
  - Fandom text is CC BY-SA, so credit Wikitubia;
  - commit small, push to `plan-6-dump-refresh` after each commit, never to `main`;
  - real uploads and deploys only on the owner's explicit go.

## Review Focus

1. **Malformed or odd wikitext:** an unclosed template, a `<gallery>` with no "YouTube Icon" entry, an empty infobox, or a page with 107 infoboxes. Parsing never raises. The fields come out best effort (null/empty), and the import report lists unrecognised infobox fields. *(Task 2 test `test_odd_pages_never_raise`.)*
2. **Name lookup collisions:** an alias equals another creator's title, or two pages share a channel name. A title always beats an alias, and the lowest row wins among equal aliases. Python and TypeScript must agree. *(Task 6 fixture cases.)*
3. **A creator deleted, then restored, then deleted again across imports:** `deleted_seen` is the first noticed date of the current deletion, and `wiki_status` follows the latest dump. *(Task 3 test `test_delete_restore_delete`.)*
4. **The removed toggle is off while a link points at a removed creator** (from the URL, the Data changes panel or a chat result). The creator opens and the toggle turns on. *(Task 8 test.)*
5. **A week with no new dump, or a gate failure.** No new dump gives a "no change" entry and only `changes.json` is uploaded. A gate failure records no entry and publishes nothing. A rerun on the same Sunday replaces that day's entry instead of adding a second one. *(Task 9 test `test_same_day_rerun_replaces_entry`.)*

---

### Task 1: Fetch and store dumps

**Files:**
- Create: `pipeline/dump_fetch.py`, `tests/test_dump_fetch.py`
- Modify:
  - `pyproject.toml`, `uv.lock`: add `py7zr==<resolved>` and `mwparserfromhell==<resolved>` to the `pipeline` group, with exact pins;
  - `.gitignore`: add `data/dumps/` as an explicit guard;
  - `Makefile`: add a `fetch-dump` target.

**Interfaces:**
- Produces:
  ```python
  DUMP_URL: str
  USER_AGENT = "youtube-galaxy-bot/0.1"
  @dataclass class DumpInfo: path: Path; etag: str; last_modified: str; size: int; sha256: str; fetched_at: str
  def dump_name(last_modified: str, etag: str) -> str        # "20261124-cc194de3.xml.7z"
  def fetch(dumps_dir: Path, head=..., get=..., now=...) -> DumpInfo | None   # None = no new dump
  def latest(dumps_dir: Path) -> DumpInfo | None            # newest entry in index.json
  def extract_xml(archive: Path, out_dir: Path) -> Path     # py7zr; returns the .xml path
  ```
- `index.json` is a list of `DumpInfo` dicts, oldest first. `head(url) -> dict` and `get(url, dest)` are injectable, so the tests do no network.

- [ ] **Step 1: Write the failing tests** in `tests/test_dump_fetch.py`:
  - `test_dump_name_from_headers`:
    ```python
    assert dump_name("Tue, 24 Nov 2026 06:10:18 GMT", '"cc194de3fccbf9e8781fd0521936c823"') == "20261124-cc194de3.xml.7z"
    ```
  - `test_same_etag_is_no_new_dump`: `fetch` returns `None` when the HEAD `ETag` equals `latest().etag`, and `get` is never called.
  - `test_new_etag_downloads_and_records`: a fake `get` writes bytes. `index.json` gains one entry with the sha256 and size, and the file sits at `dump_name(...)`.
  - `test_size_mismatch_raises_and_leaves_nothing`: `Content-Length` ≠ bytes written gives a ValueError, with no file and no index entry.
  - `test_duplicate_content_is_not_kept_twice`: a new ETag with the same sha256 as a stored dump deletes the new file, adds no entry, and returns `None`.
  - `test_extract_xml_roundtrip`: build a tiny `.7z` with `py7zr` in `tmp_path`, and `extract_xml` returns the xml path with the same text.
- [ ] **Step 2: Run** `uv run pytest tests/test_dump_fetch.py -q`. Expected: FAIL (module missing). Then `uv add --group pipeline py7zr mwparserfromhell`, edit them to `==` pins, and `uv sync`.
- [ ] **Step 3: Implement `pipeline/dump_fetch.py`.**
  - Download to `<name>.part`, then `os.replace`.
  - `main()`: `--dumps-dir` (default `<DATA_DIR>/dumps`). Prints `no new dump` or the new file name, then a JSON line `{"new": bool, "path": ..., "etag": ...}`. Exit 0.
  - Makefile: `fetch-dump: ## check for a new Wikitubia dump; download it if new (data/dumps/)` runs `$(PY) pipeline.dump_fetch`.
- [ ] **Step 4: Run** `uv run pytest tests/test_dump_fetch.py -q`. Expected: PASS. Then `make fetch-dump` for real: it downloads `20261124-cc194de3.xml.7z` (61,562,776 bytes). Running `make fetch-dump` again prints `no new dump`.
- [ ] **Step 5: Commit** (`pyproject.toml uv.lock .gitignore Makefile pipeline/dump_fetch.py tests/test_dump_fetch.py`): "dump: fetch the Wikitubia dump when its ETag changes; keep unique files". Push.

### Task 2: Parse pages, creators, descriptions and channels

**Files:**
- Create: `pipeline/wikidump.py`, `tests/test_wikidump.py`, `tests/fixtures/wikidump/mini.xml`
- `mini.xml` is a MediaWiki export 0.11 with about 8 pages, each with a CC BY-SA note in an XML comment:
  - excerpts of PaperPlane (one `YouTuber1` box with a gallery) and Anything4views (4 boxes over 2 variants);
  - a redirect, a user page in namespace 2, a page with no category;
  - a page with 0 infoboxes, and one with odd markup (unclosed template, empty gallery).

**Interfaces:**
- Produces:
  ```python
  @dataclass(frozen=True) class Page: id: int; ns: int; title: str; redirect: bool; timestamp: str; text: str
  def iter_pages(xml_path: Path) -> Iterator[Page]            # streaming iterparse, clears elements
  def is_creator_page(p: Page) -> bool                        # ns 0, not redirect, category ending "YouTubers"
  def description(wikitext: str) -> str
  def channels(wikitext: str, page_title: str) -> list[dict]  # [{name, url, thumbnail, status}], page order
  def thumbnail_url(file_name: str) -> str
  def youtube_url(fields: dict[str, str]) -> str | None
  def to_record(p: Page) -> dict   # {id, title, description, thumbnail, youtube_url, url, channels}
  INFOBOX_TEMPLATES = ("YouTuber1", "YouTuber2", "YouTuber", "Infobox YouTuber")   # compared case-insensitive, _ == space
  KNOWN_FIELDS: frozenset[str]     # fields read or knowingly ignored; others are reported
  def unknown_fields(wikitext: str) -> set[str]
  ```

- [ ] **Step 1: Write the failing tests**:
  - `test_iter_pages_streams_all_namespaces`: ids, ns, redirect flags and titles of `mini.xml`.
  - `test_is_creator_page`: PaperPlane and Anything4views are creators. The redirect, the user page and the uncategorised page are not.
  - `test_description_matches_seed_style`:
    ```python
    d = description(paperplane_text)
    assert d.startswith("PaperPlane, also known online as PaperPlaneTF, is a British YouTuber who uploads animations")
    assert "<ref" not in d and "{{" not in d and "==" not in d and "[[" not in d
    assert "Transformers series" in d          # {{w|Transformers}} → Transformers
    ```
  - `test_channels_anything4views`:
    ```python
    ch = channels(a4v_text, "Anything4views")
    assert [c["name"] for c in ch] == ["anything4views", "Cold Ones", "Cold Ones Clips", "pokemon4views"]
    assert ch[0]["url"] == "https://www.youtube.com/channel/UC0kYGyq4kzEAoolkOA6JhAA"
    assert ch[1]["url"] == "https://www.youtube.com/user/MrMonkRage"
    assert ch[0]["status"] == "Inactive (moved channels)"
    ```
  - `test_thumbnail_url_md5_rule`:
    ```python
    assert thumbnail_url("PaperPlane.jpg") == "https://static.wikia.nocookie.net/youtube/images/f/f4/PaperPlane.jpg/revision/latest/scale-to-width-down/268"
    h = hashlib.md5(b"Chequer_Chequer.jpg").hexdigest()   # first letter uppercased, spaces → _
    assert thumbnail_url("chequer Chequer.jpg") == f"https://static.wikia.nocookie.net/youtube/images/{h[0]}/{h[:2]}/Chequer_Chequer.jpg/revision/latest/scale-to-width-down/268"
    ```
  - `test_gallery_prefers_youtube_icon`: PaperPlane's thumbnail uses `PaperPlane.jpg`, not `PaperPlane appearance.png`.
  - `test_to_record_shape`: the keys equal `{id,title,description,thumbnail,youtube_url,url,channels}`. `url == "https://youtube.fandom.com/wiki/PaperPlane"`, `id == "fandom_<pageid>"`, and the top-level `youtube_url` and `thumbnail` are the first channel's.
  - `test_odd_pages_never_raise` (Review Focus 1): every page in `mini.xml` gives a record without raising. Zero infoboxes gives `channels == []` and null urls.
  - `test_unknown_fields_reported`: a box with `|weird field = x` gives `{"weird field"}`.
- [ ] **Step 2: Run** `uv run pytest tests/test_wikidump.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement `pipeline/wikidump.py`** with `mwparserfromhell`.
  - **Description:**
    - remove all templates except a small render-as-text set;
    - the set is chosen from the most common templates in the real dump (at least `w`, `lc`, `c`, `!`); each renders as its first positional argument (`!` renders `|`);
    - remove refs, galleries, files, categories, tables, comments and headings;
    - wikilinks render as their label; whitespace collapses to single spaces.
  - **Channel `name`:** `display name`, else `title`, else the page title.
  - **YouTube link:** `channel id`, or a `username` starting with `UC` and 24 chars long, gives `/channel/`; another `username` gives `/user/`.
  - **Thumbnail:** the `image` field (plain file name, or the `<gallery>` line labelled `YouTube Icon`, else its first line).
- [ ] **Step 4: Run** `uv run pytest tests/test_wikidump.py -q`. Expected: PASS.
- [ ] **Step 5: Commit**: "wikidump: deterministic page parser for creators, descriptions and channels". Push.

### Task 3: Import a dump into a snapshot

**Files:**
- Create: `pipeline/import_dump.py`, `tests/test_import_dump.py`
- Modify:
  - `pipeline/snapshot.py`: `RECORD_KEYS` stays the required set; add `OPTIONAL_DEFAULTS = {"channels": [], "wiki_status": "live"}`. `load_current` fills the defaults, and `validate_records` checks `wiki_status in {"live", "deleted"}` when present.
  - `tests/test_snapshot.py`.
  - `Makefile`: add an `import-dump` target.

**Interfaces:**
- Consumes: Task 1 `latest`, `extract_xml`; Task 2 `iter_pages`, `is_creator_page`, `to_record`, `unknown_fields`.
- Produces:
  ```python
  def merge(previous: list[dict], parsed: dict[str, dict], dump_date: str) -> tuple[list[dict], dict]
      # (records sorted by pageid, changes) ; changes = {"added": [ids], "deleted": [ids], "returned": [ids], "updated": [ids]}
  def import_dump(xml_path: Path, raw_root: Path, dump_name: str, dump_date: str) -> dict   # report
  ```
  - `parsed` holds every namespace-0 non-redirect page as a record (so tracked ids survive losing their category) plus an `_is_creator` flag. `merge` admits new ids only when the flag is set and drops the flag before writing.
  - `updated` = live in both, with any field changed.
  - Report: `data/runs/import-<dump stem>/report.json` with counts, changes, `unknown_fields` (field → page count), `zero_channel_pages`, and `seed_text_overlap` (median token-overlap ratio of the new descriptions against the previous snapshot's, live ids in both).
  - If the merged `creators.json` sha equals the current snapshot's, no snapshot is written (`report["unchanged"] = True`).

- [ ] **Step 1: Write the failing tests**:
  - `test_merge_marks_missing_as_deleted_and_keeps_fields`: the previous record `{..., description: "old"}` is absent from `parsed`. It stays with `description == "old"`, `wiki_status == "deleted"` and `deleted_seen == "2026-11-24"`.
  - `test_merge_redirect_counts_as_deleted`: a tracked id that is now a redirect (not in `parsed`) is marked deleted.
  - `test_merge_new_creator_needs_category`: a new id with `_is_creator=False` is not added; with `True` it is added and listed in `added`.
  - `test_tracked_id_survives_category_loss`: a previous id whose page lost its category is kept live and updated.
  - `test_delete_restore_delete` (Review Focus 3): run three merges with dates `d1`, `d2`, `d3`. Absent at d1 gives `deleted_seen == d1`; present at d2 gives live with no `deleted_seen`; absent at d3 gives `deleted_seen == d3`.
  - `test_deleted_seen_kept_on_later_imports`: still absent at d2 keeps `deleted_seen == d1`.
  - `test_import_is_byte_identical`: run `import_dump` twice on `mini.xml` into two roots with the same previous snapshot; the `creators.json` bytes are equal.
  - `test_unchanged_import_writes_no_snapshot`.
  - `test_load_current_fills_defaults`: an old seed-format snapshot loads with `channels == []` and `wiki_status == "live"`.
- [ ] **Step 2: Run** `uv run pytest tests/test_import_dump.py tests/test_snapshot.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `main()` takes `--xml PATH` or extracts `latest()` into `data/dumps/x/`.
  - The dump date is `last_modified` as `YYYY-MM-DD`, and the snapshot source is `dump:<name>`.
  - Prints a JSON summary.
  - Makefile: `import-dump: ## turn the newest dump into a new raw snapshot (keeps deleted creators, marked)`.
- [ ] **Step 4: Run** the tests. Expected: PASS. Then `make import-dump` on the real dump. Expected:
  - live ≈ 16.9k;
  - deleted ≈ 4,907;
  - added ≈ 900;
  - `seed_text_overlap` printed;
  - a second run reports `unchanged: true`.
- [ ] **Step 5: 🛑 Checkpoint 1 (owner).**
  - Show the report counts, the top `unknown_fields`, and 8 side-by-side samples (seed description vs dump description, plus channels) for: PaperPlane, Anything4views, Smosh, Markiplier, a page with 0 channels, and 3 random pages.
  - The owner confirms the extraction looks right, or names fixes. Fix them under TDD before continuing.
- [ ] **Step 6: Commit**: "import: dump → snapshot with deleted creators kept and marked". Push.

### Task 4: Channel names out of the embedding text

**Files:**
- Modify: `pipeline/textprep.py`, `tests/test_textprep.py`

**Interfaces:**
- `clean_text(rec, protected)` also removes each `rec["channels"][i]["name"]`, filtered like title words: the whole name, plus its words of length ≥ 3 that aren't protected or month names.
- `TEXT_PREP = "v3-dump-channels"`. The cache hash is unchanged (`text_hash` covers the chunks), so only records whose chunks change re-embed.

- [ ] **Step 1: Failing test** `test_channel_names_removed`:
  - a record with title "Anything4views", channels `[{"name": "Cold Ones"}]` and the description "… is the co-host of Cold Ones with maxmoefoe." gives text without "Cold Ones" or "Cold", but keeping "co-host".
  - Also `test_protected_channel_word_kept`: a channel named "Minecraft" with "Minecraft" protected keeps "Minecraft".
- [ ] **Step 2: Run** `uv run pytest tests/test_textprep.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** in `clean_text`: add channel names to `patterns` and their words to `terms`.
- [ ] **Step 4: Run.** Expected: PASS. `uv run pytest -q` is green.
- [ ] **Step 5: Commit**: "textprep: remove channel names from embedding text (keeps issue #5 fixed)". Push.

### Task 5: Build artifacts carry channels, status and aliases

**Files:**
- Modify: `pipeline/build_artifacts.py`, `tests/test_build_artifacts.py`

**Interfaces:**
- **`details/cluster_<key>.json[id]`** gains:
  - `channels: [{name, url, thumbnail, status}]` and `wiki_status: "live"|"deleted"`;
  - `deleted_seen?: str`;
  - for deleted creators, `source_url = "https://web.archive.org/web/" + url`.
- **`nodes.json`** gains:
  - `removed: [row, …]` (ascending, rows of deleted creators);
  - `alias_row: [row, …]` and `alias: [name, …]`: one pair per channel name whose `fold_word`-style fold (use `name_lookup.fold_name`) differs from its own title's fold, de-duplicated per row, in row then channel order.
- **`worker/index_manifest.json`** gains `aliases: [[worker_row, name], …]`. The row is in **meta (Worker) row order**, i.e. the position in `order`, not the nodes row. It's sorted by worker_row, then channel order.
- **`manifest.json`** gains `removed: <count>`.

- [ ] **Step 1: Failing tests**:
  - `test_details_carry_channels_and_status`;
  - `test_deleted_source_is_archive_link`:
    ```python
    assert d["source_url"] == "https://web.archive.org/web/https://youtube.fandom.com/wiki/SDomingo"
    ```
  - `test_nodes_removed_and_aliases`: a title equal to its channel name gives no alias. Two channels give two aliases with the right `alias_row`.
  - `test_worker_aliases_use_meta_row_order`: with clusters that reorder rows, `aliases[i][0]` points at the meta record whose id owns the channel.
- [ ] **Step 2: Run** `uv run pytest tests/test_build_artifacts.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit**: "build: channels, wiki status, archive links and aliases in site and Worker files". Push.

### Task 6: Name lookup with aliases (Python mirror + Worker + chat `via`)

**Files:**
- Modify:
  - `pipeline/name_lookup.py`, `pipeline/evaluate.py` (call sites);
  - `worker/src/names.ts`, `worker/src/index_loader.ts`, `worker/src/chat.ts`;
  - `worker/test/fixtures/name_cases.json`, `worker/test/names.test.ts`, `worker/test/chat.test.ts`;
  - `tests/test_name_lookup.py`.

**Interfaces:**
- Python:
  ```python
  @dataclass(frozen=True) class NameHit: row: int; via: str | None
  def build_name_index(titles, topic_words=frozenset(), aliases: list[tuple[int, str]] = ()) -> dict[str, NameHit]
  def find_named_creator(question, names) -> NameHit | None
  ```
- TS: `nameIndexFromTitles(titles, topicWords, aliases: [number, string][] = [])` → `Map<string, NameHit>`, and `findNamedCreator(q, names): NameHit | null`, where `NameHit = { row: number; via: string | null }`.
- Precedence: every title key is inserted first (lowest row wins). Then aliases are inserted only for keys not already present (lowest row wins among aliases). Aliases skip topic words and keys shorter than `MIN_TITLE`.
- Chat `about` gains `via: string | null`: the channel name as written when the match came from an alias.
- `IndexManifest.aliases?: [number, string][]`.

- [ ] **Step 1: Failing tests.** Extend the shared fixture with `aliases` and these cases:
  - "like cold ones" → the anything4views row, `via: "Cold Ones"`;
  - "Cold Ones" alone → the same;
  - an alias equal to another creator's title → the title's row, `via: null` (Review Focus 2);
  - two rows with the same alias → the lower row;
  - an alias equal to a topic word ("Minecraft") → no match.

  Both `tests/test_name_lookup.py` and `names.test.ts` run the fixture. `chat.test.ts`: an alias question returns `about.via === "Cold Ones"`.
- [ ] **Step 2: Run** `uv run pytest tests/test_name_lookup.py -q` and `cd worker && npx vitest run`. Expected: FAIL.
- [ ] **Step 3: Implement.** `index_loader` passes `manifest.aliases ?? []`. `evaluate.load_build` passes `im.get("aliases", [])` and uses `hit.row`.
- [ ] **Step 4: Run** both suites and `make test`. Expected: PASS.
- [ ] **Step 5: Commit**: "names: channel aliases in the chat name lookup (Python mirror + Worker)". Push.

### Task 7: Creator card, search box and chat show channels, removed status and "via"

**Files:**
- Modify:
  - `web/src/data.ts`: `Galaxy` gains `removed: Set<number>` and `aliases: { row: number; name: string }[]`; `Detail` gains `channels`, `wiki_status` and `deleted_seen?`; old builds without these fields load as empty or live;
  - `web/src/search.ts`, `web/src/ui/search-box.ts`, `web/src/ui/detail.ts`, `web/src/ui/chat-panel.ts`, `web/src/chat.ts`, `web/src/style.css`;
  - tests: `web/test/{data,search,search-box,detail,chat-panel}.test.ts`.

**Interfaces:**
- `makeSearch(titles: string[], aliases: {row, name}[] = [])` returns `(q, limit?) => SearchHit[]`, where `SearchHit = { row: number; via: string | null }`.
  - Rank as today, over titles and aliases together.
  - A row appears once, with its best-ranked hit (a title hit beats an alias hit at equal rank).
- Card:
  - a "Channels" list (icon, name linked to its url, status) when there is more than one channel, or when the one channel's name differs from the title;
  - deleted creators: the badge `Removed from Wikitubia (noticed <date>)`, and the source link text "Archived wiki page".
- The search box and chat show `via <name>` under the title for alias hits. Chat results whose row is in `g.removed` show a "Removed from wiki" tag.

- [ ] **Step 1: Failing tests**:
  - `search.test`: "cold ones" → `[{row: a4v, via: "Cold Ones"}]`; the title hit wins over an alias at equal rank.
  - `detail.test`: the channels list renders names and links; a deleted detail shows the badge text exactly and "Archived wiki page"; a single channel equal to the title shows no list.
  - `chat-panel.test`: `about.via` shows "via Cold Ones"; a removed row shows the tag.
  - `data.test`: an old `nodes.json` without `removed` or `alias` loads with empty sets.
- [ ] **Step 2: Run** `cd web && npx vitest run`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm test && npx tsc --noEmit`. Expected: PASS.
- [ ] **Step 5: Commit**: "web: channel list, removed badge and 'via' matches in search and chat". Push.

### Task 8: "Removed creators" toggle

**Files:**
- Modify:
  - `web/src/ui/toggles.ts`: `Settings` gains `showRemoved: boolean`, default `false`. `loadSettings` accepts old saved settings without it.
  - `web/src/map.ts`, `web/src/colour.ts`: hidden removed rows get alpha 0 and no picking; shown removed rows are drawn at reduced alpha.
  - `web/src/ui/legend.ts`: `MemberSource.membersOf` already filters; cluster row sizes show the visible count.
  - `web/src/main.ts`, tests.

**Interfaces:**
- `GalaxyMap.setRemoved(show: boolean): void`.
- `main.ts` filters search hits and `membersOf` by `settings.showRemoved || !g.removed.has(i)`.
- `selectCreator(app, i)` on a removed row while it's hidden first sets `showRemoved = true` (saved, button pressed state updated), then selects.

- [ ] **Step 1: Failing tests**:
  - `toggles.test`: a third button "Removed creators", `aria-pressed="false"` by default; old saved settings load with `showRemoved: false`.
  - `colour.test`: a hidden removed row has alpha 0; a shown one has reduced alpha.
  - `legend.test`: member list and size exclude removed rows when hidden.
  - main-level test (new `web/test/removed.test.ts`, building a tiny app): selecting a removed creator while hidden turns the toggle on (Review Focus 4).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm test && npx tsc --noEmit`. Expected: PASS.
- [ ] **Step 5: Commit**: "web: optional 'Removed creators' toggle (off by default)". Push.

### Task 9: Weekly "Data changes" history and panel

**Files:**
- Create: `pipeline/changes.py`, `tests/test_changes.py`, `web/src/ui/changes.ts`, `web/test/changes.test.ts`
- Modify:
  - `pipeline/publish.py`: a new target `changes`, which uploads `galaxy/changes.json` only, ungated. `all` and `galaxy` include it when `data/changes.json` exists. Add it to `ALWAYS_GALAXY`.
  - `tests/test_publish.py`, `Makefile` (`record-changes`, `publish-changes`).
  - `web/src/data.ts` (`loadChanges`), `web/src/ui/footer.ts`, `web/src/main.ts`, `web/src/style.css`.

**Interfaces:**
- Python:
  ```python
  def entry(date: str, dump: str | None, report: dict | None, titles: dict[str, str]) -> dict
      # {"date", "dump", "first_import": bool, "added": [{id,title}], "deleted": [{id,title}], "updated": int}
  def record(changes_path: Path, new_entry: dict) -> list[dict]   # newest first; same date replaces
  ```
  - `main()` takes `--date` (default today, local) and finds the newest import report not yet recorded (by `dump`).
  - No unrecorded report gives `entry(date, None, None, {})`, a no-change entry.
  - `first_import` is true when the previous snapshot's source is `seed`.
- Site: `galaxy/changes.json` = the newest 12 entries. Panel copy:
  - each week: "+N added · −N removed from the wiki · N updated";
  - a quiet week: "No data changes this week";
  - the first import: "Switched from the old scrape to the Wikitubia dump";
  - lists longer than 20 collapse behind "show all";
  - names select the creator (via `selectCreator`).
- Footer adds "Updates weekly, every Sunday · " plus a "Data changes" button that opens the panel.

- [ ] **Step 1: Failing tests**:
  - `test_entry_from_report`;
  - `test_no_report_is_no_change_entry`;
  - `test_same_day_rerun_replaces_entry` (Review Focus 5);
  - `test_already_recorded_dump_is_not_reused`;
  - `test_publish_changes_uploads_only_changes_json` (`--to-dir`; no gate needed).
  - `changes.test.ts`: the copy strings exactly; "No data changes this week" for an empty entry; a long list collapsed; a click calls `onPick(id)`.
  - `footer.test.ts`: the text contains "Updates weekly, every Sunday".
- [ ] **Step 2: Run** `uv run pytest tests/test_changes.py tests/test_publish.py -q` and `cd web && npx vitest run`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `make test`. Expected: PASS.
- [ ] **Step 5: Commit**: "changes: weekly Data changes history and panel". Push.

### Task 10: Sunday DAG, first real import, docs

**Files:**
- Create: `dags/galaxy_refresh.py`, `tests/test_dag.py`
- Modify:
  - `Makefile`: a `refresh` target = `fetch-dump import-dump pipeline record-changes`, and header comment;
  - `README.md` (status, Rerunning things, "Weekly refresh");
  - `docs/DEPLOY.md` (first import with `--no-gate`, then `make champion`);
  - `docs/NOTES.md` (import numbers, checkpoint outcome).

**Interfaces:**
- DAG `galaxy_refresh`:
  - `schedule="0 6 * * 0"` (Sunday 06:00 local), `catchup=False`, `max_active_runs=1`;
  - `BashOperator` tasks in the repo dir: `fetch_dump` → `import_dump` → `pipeline` → `record_changes` → `publish`;
  - `publish` runs `make publish` if the pipeline built a new version, else `make publish-changes`. It decides from `pipeline.run`'s JSON summary (`skipped`), passed through XCom (the last stdout line);
  - a failing `pipeline` (gate) stops the run, so no changes entry is recorded.
- The DAG file imports only Airflow and the standard library. No pipeline imports, because Airflow has its own venv.

- [ ] **Step 1: Failing test** `tests/test_dag.py`. It runs only if `airflow` is importable (`pytest.importorskip`); `make test-dag` runs it with `.venv-airflow/bin/python -m pytest tests/test_dag.py`. It checks that the DAG loads with no import errors, the task order, the schedule string, `catchup is False`, and that `publish` picks `publish-changes` when the summary has `"skipped": true`.
- [ ] **Step 2: Run** `make test-dag`. Expected: FAIL (no DAG).
- [ ] **Step 3: Implement** the DAG and the Makefile targets. Docs.
- [ ] **Step 4: Run** `make test-dag` and `make test`. Expected: PASS.
- [ ] **Step 5: First real refresh (local only):** `make import-dump` (if not done since Checkpoint 1), `make pipeline`, then `make record-changes`.
  - The gate's verdict is recorded but not acted on.
  - `make stage` and `make preview`: check the badge, the channels on Anything4views, "cold ones" in search, the toggle, and the Data changes panel showing the first-import entry.
- [ ] **Step 6: 🛑 Checkpoint 2 (owner).** Show the numbers (creators, removed, added, gate result including recall vs 0.186) and the preview. **On the owner's go:**
  1. `uv run python -m pipeline.publish all --no-gate`;
  2. `make champion VERSION=<new>`;
  3. close issues #4 and #2 with a comment;
  4. post the gate numbers on #15.
- [ ] **Step 7: Commit** in pieces (DAG, Makefile, docs). Push. Then open a PR to `main` on the owner's go.
