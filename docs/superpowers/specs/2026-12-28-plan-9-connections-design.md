# Plan 9 — "Hung out with" connections (design)

Date: 2026-12-28. Branch: `plan-9-connections`. Owner-approved direction in chat; idea notes live in the
owner's Notion page "AI Scandel Predictor" (section "Apology Video Predictor").

## Intent

Each creator's panel on the galaxy gets a **"Hung out with"** list: the creators they actually made videos
with, were in a group with, or co-hosted with. It sits beside the existing "Similar creators" list (similar
*content*, from embeddings) and is a different thing: who you know, not what you make.

This is the first of three projects that share the same data:

1. **This plan:** connection data + the "Hung out with" list on the main galaxy (public).
2. Later: a second, public "connections map" where friend groups get their own colours.
3. Later: a private, owner-only "most likely to post an apology video" predictor (guilty by association and
   other playful signals). Not public. Out of scope here, but the data format must serve it.

## Goals

- A list of connections per creator, built from the Wikitubia dump the pipeline already downloads, refreshed
  by the Sunday run with no new manual steps.
- **"Connected" means they actually hung out** (owner's words: "only people they actually hung out with").
  Feuds, criticism, drama coverage, fan lists and shared games/platforms are *not* connections.
- Every connection keeps its **reason** (which page, which section, the sentence), so links can be checked.
- The owner reviews a random sample of ~50 links before the list is shown on the site.

## Non-goals

- The connections map and the predictor (later plans).
- Chat: no Worker change. ("Who mentions X", issue #7, may reuse this data later.)
- Labelling the kind of relationship (friend vs collab vs group member). One kind: "hung out with".
- Perfect recall. Friendships mentioned only in passing will be missed; that is accepted.

## Anti-goals (a failure even if it works)

- A feud or a controversy showing up as "hung out with". Putting rivals, or the target of an exposé, on
  someone's list is the worst error, because the later predictor reads this list as "guilt by association".
- Hub pages (e.g. "Minecraft", "Twitch", "Roblox", "TikTok", which are tracked creator pages) dominating
  everyone's list.
- Anything that costs money, or runs anywhere but the owner's Mac.

## Constraints (from CLAUDE.md and earlier plans)

- $0: local Python only, static files on Hostinger. No new paid service.
- Creators are referenced by stable id (`fandom_<pageid>`), never title or array position.
- `data/` is gitignored; nothing generated is committed.
- Fandom text is CC BY-SA; the panel already credits and links each creator's wiki page. Connections are
  derived facts from those pages, shown with no copied text, so no extra attribution is needed on the panel.
- The weekly DAG: `fetch_dump >> import_dump >> pipeline >> record_changes >> publish`.
- Measured on the current dump (spike, 2026-12-28, deliberately loose rules): 12,954 candidate links,
  6,445 of 16,788 live creators with at least one, 4,221 mutual; median 2 per creator, p90 9. Top
  degrees were hubs (Minecraft 334, Twitch 152, Roblox 134, TikTok 105), and H3h3Productions picked up feud
  targets (Jordan B Peterson, Keffals) through a too-broad cue word ("with").

## Approaches considered

- **A. Rules (picked).** Use wiki links between creator pages; drop drama sections and fan lists; keep a
  link when both pages name each other, or the sentence has a hangout cue word. Free, seconds to run,
  every link has a visible reason. Misses passing mentions; some errors, caught by the sample review.
- **B. Rules + a local AI model reading each candidate sentence** (hangout / feud / mention). More accurate,
  but adds a large local model to the Mac setup and hours per run. Kept as the upgrade if the sample review
  fails (see "Review").
- **C. Owner lists cliques by hand.** Cleanest for groups the owner knows; does not cover 21K creators.

The owner picked A, with B as the fallback.

## Design

### Data source

The raw wikitext is not in the snapshot (`creators.json` holds the rendered prose only), so connections are
read from the extracted dump XML, `data/dumps/x/<dump_name>/*.xml`, via `pipeline.wikidump.iter_pages`.
Redirect pages map alternative titles to their target (a link to a redirect counts as a link to the target).
A link's target must resolve to a **live creator in the current snapshot** (matched by title → id after
redirects; first letter case-insensitive, `_` = space, `#section` dropped). Wiki-deleted creators have no
page in the dump and get no connections.

### Rules (in order)

For each live creator page A, walk its wikitext by section (level-2 headings, with deeper headings belonging
to their level-2 parent):

1. **Skip whole sections** whose heading (at any level, including the parent) matches a *drama* pattern
   (controversy/controversies, feud, lawsuit, allegation, scandal, drama, beef, accusation, criticism,
   backlash, incident, diss, exposé, response) or a *not-content* pattern (favorite/favourite YouTubers, my
   favorite pages, references, gallery, notes, licensing). The exact word lists live in one committed config
   file so they can be tuned after the review.
2. **Candidates** are `[[wikilinks]]` (not File/Image/Category or other namespaces) in the remaining text,
   resolved to a live creator B ≠ A.
3. **Drop hubs:** any B on a committed exclusion list (initially the platform/game/company pages the spike
   surfaced: Minecraft, Twitch, Roblox, TikTok and similar). The builder fills the initial list from a
   top-degree report and the owner confirms it during the review.
4. **Keep** the pair {A, B} if either:
   - **mutual:** B's page also has a candidate link to A that survived rules 1–3; or
   - **cue:** the sentence containing the link has a hangout cue: collaborate/collab, friend(s) with / best
     friend / close friend, member of / members / group / crew / squad, co-host / co-founded / podcast with,
     roommate, duo, appeared with / alongside, featuring / feat. Plain "with" is **not** a cue.
   - and in either case the sentence does **not** contain a drama word (same drama list as rule 1), which
     catches feuds described outside a drama heading.

A connection is undirected. Its **strength** is used only for ordering: mutual before cue-only, then by
the number of surviving mentions across both pages, then by title.

### Outputs

- `make connections` → `pipeline/connections.py`. Reads the newest extracted dump (extracting it if needed,
  as `import_dump` already does) and the current snapshot; writes
  `data/connections/current.json`:
  `{dump, snapshot_sha256, edges: [{a, b, kind: "mutual"|"cue", mentions: n, reasons: [{from, section, sentence}]}]}`
  with `a < b` by id, sorted, byte-identical for the same inputs. `reasons` holds every surviving mention
  (sentence cut to ~200 chars). This file is the shared base for the later map and predictor.
- **Pipeline wiring:** a `connections` step runs in `make refresh` and in the DAG between `import_dump`
  and `pipeline`. Its output's sha256 joins `pipeline.run.current_inputs`, so a change in connections
  triggers a rebuild, and an unchanged one keeps "nothing changed". (Adding the key makes the first run
  after merge rebuild once; that is expected.)
- **Build:** `build_artifacts` writes `connections.json` = `{id: [ids, strongest first]}` for creators with
  at least one connection (no reasons, no sentences: small, and no copied wiki text on the site). It is
  listed in the build manifest like `neighbors.json`.
- **Site:** the creator panel gets a **"Hung out with"** heading above "Similar creators", listing the
  connected creators as buttons that select them (same look and behaviour as "Similar creators"). Hidden
  entirely when the creator has none. Shows at most 12, with a "Show all (N)" button when there are more.
  Loaded lazily with the panel, like `neighbors.json`.

### Review (before anything ships)

- `make connections-sample` (`N=50`, seeded, `SEED=` to redraw) writes a Markdown file to `data/runs/`
  listing N random connections: both titles, kind, every reason (page, section, sentence) and both wiki
  links, with a blank "OK / wrong" mark per row. It also lists the 25 highest-degree creators (hub check)
  and a few named spot checks (VanossGaming, Markiplier, H3h3Productions, Mini Ladd).
- The owner marks the sample. **Bar:** at most 5 of 50 wrong (90%), and no feud among the wrong ones.
  Tuning the word lists and hub list is fine; then redraw with a new seed. If the bar cannot be met by
  tuning, stop and come back to approach B (new plan).
- The site change is merged but **published only after the owner passes the review** (publishing is on
  the owner's go as always).

## Decided by the owner

- Connections = "only people they actually hung out with".
- Approach A, with a ~50-link review; B if A is not good enough.
- "Hung out with" lives on each creator in the main galaxy; the connections map is a separate, later plan.
- The predictor is private and later.

## My calls (owner can override)

- The panel shows names only, no reasons (keeps copied wiki text off the site; reasons live in the local
  file and the review).
- 12 shown, "Show all" beyond; hidden when empty.
- Review bar 45/50 with zero feuds.
- Connections only between live creators.

## Left to the builder

- Module/function split inside `pipeline/connections.py`, sentence splitting, how the word lists are stored
  (one committed YAML or Python constants file), test fixtures (small synthetic wikitext pages).
- Exact panel CSS (match "Similar creators").
