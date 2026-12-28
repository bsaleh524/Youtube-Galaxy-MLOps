# Plan 9 — "Hung out with" connections (design)

Date: 2026-12-28. Branch: `plan-9-connections`. Direction agreed with the owner in chat; idea notes live in
the owner's Notion page "AI Scandel Predictor" (section "Apology Video Predictor").

## Intent

Each creator's panel on the galaxy gets a **"Hung out with"** list: the creators they actually made videos
with, were in a group with, or co-hosted with. It sits beside the existing "Similar creators" list (similar
*content*, from embeddings) and is a different thing: who you know, not what you make.

This is the first of three projects that share the same data:

1. **This plan:** connection data + the "Hung out with" list on the main galaxy (public).
2. Later: a second, public "connections map" where friend groups get their own colours.
3. Later: a private, owner-only "most likely to post an apology video" predictor (guilty by association and
   other playful signals). Out of scope here, but the data format must serve it.

## Goals

- A list of connections per creator, built from the Wikitubia dump the pipeline already downloads,
  refreshed by the Sunday run with no new manual steps.
- **"Connected" means they actually hung out** (owner: "only people they actually hung out with").
  Feuds, criticism, drama coverage, fan lists and shared games/platforms are *not* connections.
- **Robust over fast** (owner: a few hours is fine "if it means that the result ends up actually being
  pretty robust"). A local AI model reads each candidate sentence.
- Every connection keeps its **reasons** (page, section, sentence, the model's label), so links can be checked.
- Quality is measured automatically against a saved, hand-labelled test set, **instead of the owner marking
  links by hand**. The owner only reads a short summary.

## Non-goals

- The connections map and the predictor (later plans).
- Chat: no Worker change. ("Who mentions X", issue #7, may reuse this data later.)
- Showing the kind of relationship on the site (friend vs collab vs group member). One kind: "hung out with".
- Perfect recall: friendships the wiki never puts in a sentence linking both pages will be missed.

## Anti-goals (a failure even if it works)

- A feud or a controversy showing up as "hung out with". Putting rivals, or the target of an exposé, on
  someone's list is the worst error, because the later predictor reads this list as "guilt by association".
- Hub pages (e.g. "Minecraft", "Twitch", "Roblox", "TikTok", which are tracked creator pages) dominating
  everyone's list.
- Anything that costs money, calls an online AI service, or runs anywhere but the owner's Mac.
- A slow Sunday: after the first full run, the weekly run must only read new or changed sentences.

## Constraints

- $0: local Python only, static files on Hostinger. The model runs on-device; no API calls.
- Owner's Mac: Apple M1 Pro, 16 GB RAM, ~62 GB free disk.
- Creators are referenced by stable id (`fandom_<pageid>`), never title or array position.
- `data/` is gitignored; generated files are not committed. Committed eval sets (like `eval/questions.yaml`)
  are fine.
- Fandom text is CC BY-SA. The panel already credits and links each creator's wiki page. The site shows
  names only (no copied text). The committed test set quotes short sentences, so it carries each item's
  source page URL and a CC BY-SA note in its header.
- The lightweight CI test group has no torch; heavy imports (here `mlx_lm`) are lazy, inside functions,
  and tests never load a real model.
- The weekly DAG: `fetch_dump >> import_dump >> pipeline >> record_changes >> publish`.
- Measured on the current dump (2026-12-28): ~39,700 candidate mentions (36,500 outside drama sections)
  across ~27,400 creator pairs. A loose rules-only spike kept 12,954 links, with hubs on top (Minecraft
  334, Twitch 152, Roblox 134, TikTok 105) and feud targets leaking into H3h3Productions's list (Jordan B
  Peterson, Keffals). That leak is why the owner chose the AI approach.

## Approaches considered

- **A. Rules only.** Wiki links between creator pages, drop drama sections, keep mutual links or links in a
  sentence with a cue word. Free and instant, but the spike showed feuds leaking through.
- **B. Rules as a cheap filter + a local AI model reading each candidate sentence (picked by the owner).**
  More robust on tricky sentences. Costs a one-time ~5 GB model download and a few hours for the first full
  run; weekly runs read only new sentences.
- **C. Owner lists cliques by hand.** Does not cover 21K creators.

Runtime options within B (my call): **MLX-LM** (Apple's library, installed into the project's uv
environment, runs in-process: picked); Ollama (a separate app that must be running every Sunday: rejected);
a zero-shot classifier on the existing torch stack (no new dependency but weaker on nuance like "feuded,
then made up": rejected).

## Design

### 1. Candidates (rules, no AI)

Source: the extracted dump XML, `data/dumps/x/<dump_name>/*.xml`, via `pipeline.wikidump.iter_pages`
(the snapshot has rendered prose only, no links or sections). Redirect pages map alternative titles to
their target. A link's target must resolve to a **live creator in the current snapshot** (title → id after
redirects; first letter case-insensitive, `_` = space, `#section` dropped). Wiki-deleted creators have no
page and get no connections.

For each live creator page A, walk its wikitext by section (deeper headings belong to their level-2 parent):

1. **Skip whole sections** whose heading (or its parent's) matches a *drama* pattern (controversy, feud,
   lawsuit, allegation, scandal, drama, beef, accusation, criticism, backlash, incident, diss, exposé,
   response) or a *not-content* pattern (favorite/favourite YouTubers, my favorite pages, references,
   gallery, notes, licensing, see also, related). Drama sections are skipped even though the model could
   read them: the safest feud is the one never shown to the model.
2. **Strip** templates (infoboxes, navboxes, `{{...}}` parameters), tables, galleries and refs, so their
   links never count.
3. **Candidates** are `[[wikilinks]]` (not File/Image/Category or other namespaces) resolved to a live
   creator B ≠ A. Each occurrence is a **mention**: `{from: A, to: B, section, sentence}`. A sentence is split
   on `.`/`!`/`?` followed by a space, or a line break; each list item is its own sentence. Cut to ~300 chars
   around the link.
4. **Drop hubs:** any B on the committed exclusion list (initially the platform/game/company pages the spike
   surfaced), by creator id. The builder fills it from a top-degree report; adding to it later is cheap.
   No automatic degree cap: real hubs (PewDiePie, MrBeast) genuinely hang out with many creators.

The word lists and hub ids live in one committed config file (YAML), along with the model settings below.

### 2. Labels (local AI)

- **Model:** `mlx-community/Qwen2.5-7B-Instruct-4bit` via `mlx-lm` (new dependency, Apple-silicon only,
  imported lazily). Greedy decoding (temperature 0), so a label is reproducible. If
  `mlx-community/Qwen2.5-3B-Instruct-4bit` meets the same quality bar on the test set, the config may
  switch to it (about twice as fast); the builder measures both and records the numbers in `docs/NOTES.md`.
- **Task:** given creator A's page title, creator B's title, the section heading and the sentence, answer
  exactly one label:
  - `hung_out`: they made content together, were in a group/crew/podcast together, co-hosted, collabed,
    lived together, or are described as friends;
  - `feud`: conflict, criticism, accusation, diss, drama, a lawsuit, or one exposing/reacting to the other;
  - `mention`: anything else (named in passing, inspired by, compared to, reacted to without conflict,
    same game or event).
  Unparseable output counts as `mention`. The prompt (with a few short examples) is versioned
  (`prompt_version` in the config).
- **Cache:** `data/connections/labels.jsonl`, one line per labelled mention, keyed by
  sha256(model id + prompt version + A title + B title + section + sentence). A run only sends uncached
  mentions to the model, so the weekly run reads only new or changed sentences. Changing the model or prompt
  version relabels everything (the slow path, on purpose).
- **Long runs:** the step prints progress (done/total, rate, ETA) to stderr, appends to the cache as it goes,
  and can be stopped and resumed without losing work.

### 3. Pairs

A pair {A, B} is **kept** when at least one mention (from either page) is `hung_out`. A pair with both
`hung_out` and `feud` mentions is kept (they hung out, then fell out; e.g. Mini Ladd and Terroriser).
Ordering strength, used only for display order: mutual (both pages have a `hung_out` mention) first, then
the number of `hung_out` mentions, then title.

### 4. Quality check (replaces the owner's hand-marking)

- **Test set:** `eval/connections_labels.yaml`, ~150 real candidate mentions from the current dump, each
  with the correct label, hand-labelled during this plan by the implementer (Claude), not the owner.
  Drawn on purpose to be hard: mentions with collab words, with conflict words outside drama sections,
  passing mentions, list items, both directions of the same pair, and the known cases (VanossGaming's
  crew, Markiplier with Bob and Wade, H3h3Productions with Jordan B Peterson and Keffals). Roughly a third
  each of `hung_out`, `feud`, `mention`. Each item: from/to ids and titles, section, sentence, label,
  source page URL.
- **Scoring:** run the configured model on the test set: accuracy, and the **feud leak** = share of `feud`
  items labelled `hung_out`. Logged to MLflow like the search eval, and written to
  `data/runs/connections-<date>/report.json` + a short Markdown summary.
- **Bar:** accuracy ≥ 0.90 **and** at most 1 feud item labelled `hung_out`. Scored once per
  (model, prompt version, test-set hash) and cached, since greedy labels don't change between runs.
- **On a fail:** the step does not replace `data/connections/current.json` (the last good list stays live),
  prints why, and exits 0 so the rest of the Sunday run still goes ahead. The plan's own first run must pass
  before the site change is published.
- **Owner's part:** read the Markdown summary (scores, the 25 highest-degree creators, and the full lists
  for VanossGaming, Markiplier, H3h3Productions and Mini Ladd). No rows to mark.

### 5. Outputs and wiring

- `make connections` → `pipeline/connections.py` (+ helpers as the builder sees fit). Reads the newest
  extracted dump (extracting it if needed, as `import_dump` already does) and the current snapshot; writes
  `data/connections/current.json`:
  `{dump, snapshot_sha256, model, prompt_version, eval: {accuracy, feud_leak}, edges: [{a, b, mutual, hung_out: n, reasons: [{from, section, sentence, label}]}]}`
  with `a < b` by id, sorted, byte-identical for the same inputs + cache. Reasons keep every labelled
  mention of a kept pair (all labels), for the later predictor and for checking.
- **Skips itself** when `current.json` already matches the newest dump, the current snapshot, the model and
  the prompt version.
- **Pipeline wiring:** a `connections` step runs in `make refresh` and as a DAG task between `import_dump`
  and `pipeline`. The sha256 of `current.json` joins `pipeline.run.current_inputs`, so changed connections
  trigger a rebuild and unchanged ones keep "nothing changed". (Adding the key makes the first run after
  merge rebuild once; expected.) The DAG task gets a long timeout for the rare full relabel.
- **First full run:** done by hand during this plan (`make connections`, a few hours), before merge, so the
  first Sunday only reads new sentences.
- **Build:** `build_artifacts` writes `connections.json` = `{id: [ids, strongest first]}` for creators with
  at least one connection (no sentences on the site). Listed in the build manifest like `neighbors.json`.
  A missing `current.json` gives an empty file, so builds never break.
- **Site:** the creator panel gets a **"Hung out with"** heading above "Similar creators", listing the
  connected creators as buttons that select them (same look and behaviour as "Similar creators"). Hidden
  when the creator has none. At most 12, with "Show all (N)" when there are more. Loaded lazily with the
  panel, like `neighbors.json`.

## Decided by the owner

- Connections = "only people they actually hung out with".
- A local AI reads each sentence; a few hours is fine for robustness.
- The automatic test set replaces the owner's 50 hand-marked links; the owner reads a summary.
- "Hung out with" lives on each creator in the main galaxy; the connections map is a separate, later plan.
- The predictor is private and later.

## My calls (owner can override)

- MLX-LM in-process with Qwen2.5 7B Instruct (4-bit); the 3B version if it meets the same bar.
- Rules still pre-filter: drama sections, fan lists, templates/infoboxes/tables, hubs never reach the model.
- Three labels (`hung_out`, `feud`, `mention`); a pair needs one `hung_out` mention; feud-then-friends pairs stay.
- Bar: accuracy ≥ 0.90 and at most 1 feud labelled as a hangout. A failed run keeps the last good list and
  doesn't stop the Sunday run.
- Claude labels the ~150-item test set; it is committed with source URLs.
- The panel shows names only; 12 shown, "Show all" beyond; hidden when empty. Live creators only.

## Left to the builder

- Module split, sentence splitting details, the exact prompt and examples, batching, test fixtures
  (small synthetic wikitext pages; a fake labeller in tests, never a real model).
- Exact panel CSS (match "Similar creators").
