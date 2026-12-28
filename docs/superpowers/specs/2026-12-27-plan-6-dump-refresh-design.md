# Plan 6: refresh from the Wikitubia dump, deleted creators, multi-channel pages, weekly job

Status: draft for owner approval (2026-12-27). Closes issues #4 and #2. Issue #3 (Synology storage) stays open.

## Why

Today's map comes from a one-off scrape (the "seed", 20,807 creators). There is no way to refresh it: scraping is off the table (Fandom ToS). The Wikitubia moderators pointed the owner to the wiki's official XML dump ("Current pages … usually best for bot use") and liked the idea. The owner wants:

- the data refreshed from that dump, **deterministically**: plain code that extracts the same records from the same file every time, with no LLM reading pages;
- a weekly job that checks for a new dump and updates only when something changed;
- creators deleted from the wiki **kept**, and marked as deleted ("more data to have");
- pages that cover several channels (anything4views + Cold Ones) handled, so people can find the other channels.

## Facts found (2026-12-26 check)

- Dump: `https://s3.amazonaws.com/wikia_xml_dumps/y/yo/youtube_pages_current.xml.7z`. 61.6 MB, unpacks to a 449 MB MediaWiki export 0.11 XML. Last-Modified 2026-11-24. A HEAD request returns `ETag` and `Last-Modified`.
- 361k pages in all namespaces. Namespace 0 has 22,415 pages: 5,450 redirects and 16,965 articles. The live wiki reports 16,984 articles, so the dump is complete.
- Page ids equal the seed's ids (`fandom_<pageid>`): 15,900 seed creators are still articles.
- **4,907 seed creators are no longer on the wiki** (deleted). Example: SDomingo, deleted 2026-08-13, "Needs minimum of 10,000 subscribers".
- Rule "article in namespace 0, not a redirect, with a category ending in `YouTubers`" matches 15,833 of the 15,900 surviving seed creators (99.6%), plus 903 pages not in the seed.
- Each channel is one infobox. Template variants: `YouTuber1` (11,337), `YouTuber2` (7,888), `YouTuber` (4,280) and `Infobox YouTuber` (2,488). Their fields differ slightly: `channel id` or `username`, `title`, `display name`, `image` (a file name or a `<gallery>` with a "YouTube Icon" entry), `status`, `style`.
  - Number of channels per creator page:

    | Channels | Pages |
    |---|---|
    | 0 | 14 |
    | 1 | 11,921 |
    | 2 | 2,812 |
    | 3 or more | about 1,200 (one page has 107) |
- The seed `description` is the page prose with references, headings, templates and links flattened (e.g. `{{w|Transformers}}` → "Transformers").
- Thumbnails follow Fandom's rule `images/<md5[0]>/<md5[:2]>/<File_name>/revision/latest/scale-to-width-down/268`, where md5 is the hash of the file name. This matched 2 of 2 seed records.

## Goals

1. `make fetch-dump`: check whether a new dump exists, download it if so, and keep every unique dump locally.
2. `make import-dump`: turn a dump into a new raw snapshot with the same record format as today plus new fields. The same dump must always give a byte-identical `creators.json`.
3. Deleted creators stay on the map, marked as removed from the wiki, with an archive link as their source.
4. Every channel on a page is shown on the creator card. The map search and the chat name lookup find a creator by any of its channel names.
5. A weekly Airflow DAG runs every Sunday: fetch → import → `make pipeline` (embed → cluster assign → build → eval → gate) → publish when the gate passes.
6. The map says it updates weekly, every Sunday, and has a **"Data changes"** section showing, week by week, who was added and who was deleted from the wiki. A week with nothing new says "No data changes this week". (Owner, 2026-12-27: not "release notes", but a showcase of what changed.)

## Non-goals

- Synology storage (#3); dumps stay in `data/dumps/` for now.
- The t-SNE layout (#14), re-clustering or renaming clusters. The first import uses assign mode, so keys, names and colours stay.
- One dot per channel. Owner chose option 1: channels belong to their page's creator.
- Any page or API scraping. The only requests to Fandom are a weekly HEAD on the dump URL and a GET when it has changed.

## Anti-goals (a failure even if it works)

- An LLM deciding what a page says or which pages are creators.
- Output that depends on run order, time of day or the network, other than the dump itself.
- A refresh silently dropping creators, or a deleted creator losing its text or position.
- Channel names leaking into the embedding text (that would undo issue #5).
- Committing dumps or any `data/` file.

## Approaches considered

**First import (owner picked 1):**
1. Re-extract every live page from the dump. The dump is the only source of truth; deleted creators keep their seed text. This means about 16.9k re-embeds once (local, free).
2. Keep seed text unless the page was edited after the scrape. Fewer re-embeds, but it mixes two extractors forever and can't be reproduced from the dump. Rejected.

**Multi-channel (owner picked 1):**
1. Channels are a list on the creator, searchable as aliases.
2. One dot per channel. Rejected: there is no per-channel text, so the dots would stack.
3. Satellite dots. Rejected: map work for the same information.

**Deleted creators (owner decided):** keep and mark them, rather than drop them.

## Design

### Fetch (`pipeline/dump_fetch.py`)
- HEAD the dump URL with a generic User-Agent (`youtube-galaxy-bot/0.1`, no personal details).
- If the `ETag` equals the last stored one, print "no new dump" and exit 0.
- Otherwise download to `data/dumps/<last-modified YYYYMMDD>-<etag first 8>.xml.7z` (a temporary name, then rename), and check the size against `Content-Length`.
- Record it in `data/dumps/index.json`: url, etag, last_modified, size, sha256, fetched_at.
- A file whose sha256 is already listed is deleted again: only unique downloads are kept.
- `data/` is already gitignored; add an explicit `data/dumps/` line as a guard.
- Add `py7zr` as a pinned dependency to unpack (no system 7z needed).

### Parse (`pipeline/wikidump.py`, pure functions, no network)
- Stream the XML with `iterparse` (never the whole tree). Keep namespace 0 only.
- For each page, record: id, title, redirect flag, revision timestamp, wikitext.
- **Who is a creator:**
  - a new id is admitted if it's a non-redirect article with a category ending in `YouTubers`;
  - an id already in the previous snapshot stays tracked while it exists in the dump as an article, whatever its categories ("once a creator, tracked by id").
- **Description:** use `mwparserfromhell` (pinned) to keep prose from the lead and all sections. Drop:
  - headings, infoboxes and other templates, `<ref>`, `<gallery>`;
  - files, categories, tables and HTML comments.

  Render links as their label, and render `{{w|X}}`, `{{lc|X}}` and similar text-carrying templates as their text. Whitespace is normalised.
- **Channels:** each infobox, in page order, becomes `{name, url, thumbnail, status}`.
  - `name`: `display name`, else `title`, else the page title.
  - `url`: from `channel id`, or a `username` starting with `UC` → `youtube.com/channel/<id>`; any other `username` → `youtube.com/user/<name>`; none → null.
  - `thumbnail`: the infobox image (the "YouTube Icon" gallery entry, else the first file), turned into the CDN URL by the md5 rule. Fandom file-name normalisation applies: spaces become `_` and the first letter is uppercased.
  - Top-level `youtube_url` and `thumbnail` = the first channel's (null if none).
- `url` = `https://youtube.fandom.com/wiki/<Title with _>`, as in the seed.

### Snapshot (`pipeline/import_dump.py`)
- Merge the parsed creators with the previous current snapshot by id:
  - live pages get fresh fields and `wiki_status: "live"`;
  - ids in the previous snapshot that are missing from the dump, or are now redirects, keep every last-known field and get `wiki_status: "deleted"` and `deleted_seen: <dump date>` (kept on later imports);
  - a deleted id that comes back becomes live again.
- Write with `write_snapshot(…, source="dump:<file name>")`. `RECORD_KEYS` gains `channels` and `wiki_status`; `deleted_seen` is optional. Seed snapshots stay valid: missing new keys read as `[]` and `"live"`.
- An import report goes to `data/runs/import-<dump>/report.json`:
  - counts: live, deleted, newly deleted, returned, new, channels;
  - pages with 0 channels, and infobox fields not recognised;
  - for creators in both, the share whose new text matches the seed's (a token-overlap ratio), as a sanity number, not a gate.
- The same dump plus the same previous snapshot must give a byte-identical `creators.json`. Tested, and also checked by running the import twice.

### Embedding text
- `textprep.clean_text` also removes every channel name (same rules as the title: length ≥ 3, not a protected topic word).
- Bump `TEXT_PREP` to a new version. All live creators re-embed once; deleted creators keep their seed text and their vectors.

### Site and Worker
- **`details/cluster_<key>.json`** gains `channels` and `wiki_status`/`deleted_seen`.
- **Deleted creators' source link** becomes `https://web.archive.org/web/<wiki url>` (latest archived copy), labelled "Archived wiki page", with a badge "Removed from Wikitubia (noticed <date>)". The CC BY-SA credit names Wikitubia as before.
- **Creator card** lists all channels: icon, name, YouTube link and status, in page order.
- **`nodes.json`** gains alias arrays (`alias_row`, `alias`), one entry per channel name that differs from the title after folding.
- **The map search box** matches aliases too. An alias hit shows the creator with "via <channel>".
- **The Worker name index** adds the same aliases, shipped in `index_manifest.json` as `aliases: [[row, name], …]`. The Python mirror (`pipeline/name_lookup.py`) reads the same list, and the shared fixture gains alias cases. A title always beats an alias, and the lowest row wins among equal aliases.
- **Chat:** name lookups ("like Cold Ones") resolve through aliases, and the results show "via <channel>".

### "Show removed creators" toggle (owner request)
- A new toggle next to 2D/3D and performance: **"Removed creators"**, off by default. Its choice is remembered in `localStorage` with the other settings.
- When it's off, removed creators are left out of the map dots, the search box, the cluster member lists and the cluster sizes shown in the list.
- A direct link or a "Data changes" name that points to a removed creator still opens it, and turns the toggle on.
- When it's on, removed dots are drawn dimmer, so they read as "historical".
- `nodes.json` gains `removed`, a list of rows marked deleted (small, and the site needs it before the details load).
- Chat results are not filtered: the Worker doesn't know about the toggle. A removed creator in a chat answer shows "Removed from wiki" and is still clickable, which turns the toggle on.

### Data changes (owner request)
- Every weekly run appends one entry to `data/changes.json` (kept across builds, newest first), dated that Sunday:
  - `added`: new creators, as `[{id, title}]`;
  - `deleted`: creators newly marked deleted that week, as `[{id, title}]`;
  - `updated`: a count of creators whose text changed;
  - `dump`: the dump date, or `null` when no new dump was found.
- An entry with nothing added, deleted or updated is a "no change" week.
- Published as `galaxy/changes.json`, unversioned like `manifest.json` and served `no-cache`. Uploaded every Sunday run, even when the map itself didn't change, so a quiet week still shows up.
- On the page:
  - the footer says "Updates weekly, every Sunday · Data changes";
  - "Data changes" opens a small panel listing weeks, newest first, with the latest one expanded;
  - each week shows "+N added · −N removed from the wiki · N updated", with the names listed;
  - a name selects that creator on the map (deleted creators are still on it);
  - a quiet week reads "No data changes this week";
  - long lists (the first import adds 903 and removes 4,907) are collapsed behind "show all".
- The panel keeps the last 12 weeks; the full history stays in `data/changes.json`.
- The first import's entry is labelled as the switch from the old scrape to the wiki dump.

### Weekly job (`dags/galaxy_refresh.py`)
- A thin Airflow DAG that shells out to `make` targets: `fetch-dump` → `import-dump` → `pipeline` → `record-changes` → `publish`.
- Schedule: Sundays, plus manual trigger; no catch-up.
- Each step skips cleanly when nothing changed: no new dump, then the same snapshot sha, then `pipeline` reports "nothing changed".
- In that case, only `changes.json` (the "no data changes" entry) is uploaded (`publish changes`).
- A failing gate stops the run (`make pipeline` exits 1) and nothing is published.
- Uses the existing `scripts/setup_airflow.sh` and `start_airflow.sh`. It runs only while the owner's machine is on.

### Gate and eval
- No threshold changes. Deleted creators stay, so the creator count doesn't drop.
- The questions file is unchanged, so recall is compared with the champion.
- **First import (owner, 2026-12-27):** published with `--no-gate`, whatever the gate says. Recall drift is investigated separately in issue #15. The gate still runs and its report is kept, so #15 has the numbers.
- A `--no-gate` publish never becomes the champion (Plan 5). After the first import is live, mark it with `make champion VERSION=<v>`, so later weeks compare with it rather than the old scrape. That is the owner's go; it's a documented step, not automatic.
- Later weekly runs are gated as normal.

## Risks

- After the first import, most live creators are placed by assign. The pipeline's internal drift log ("re-cluster recommended") stays a log line only: it is never shown on the site and never blocks a run. Re-clustering is a separate owner decision; the site instead shows the weekly "Data changes".
- Dumps are regenerated irregularly, so the weekly job may find nothing for weeks.
- Unusual infobox fields or wikitext may slip through. The import report lists unrecognised fields so they can be added deliberately.

## Left to the builder

- The exact list of text-carrying templates to render, chosen from the most common templates in the dump.
- Fixtures: small excerpts of real pages (CC BY-SA, with a note) or synthetic pages modelled on them.
- Task split and order.
- How the badge and channel list look, following the existing card style.
