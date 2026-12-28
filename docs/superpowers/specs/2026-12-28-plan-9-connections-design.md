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
   resolved to a live creator B ≠ A. Templates (infoboxes, navboxes, `{{...}}` parameters), tables,
   galleries and refs are stripped first, so their links never count. A "See also" / "Related" section is a
   *not-content* section (rule 1). Bullet and numbered list items stay; each list item is its own
   "sentence". Everywhere else a sentence is split on `.`/`!`/`?` followed by a space, or a line break.
3. **Drop hubs:** any B on the committed exclusion list (initially the platform/game/company pages the spike
   surfaced: Minecraft, Twitch, Roblox, TikTok and similar), by creator id. The builder fills the initial
   list from a top-degree report; the owner adds to it during the review, and a rerun is cheap. No automatic
   degree cap: real hubs (PewDiePie, MrBeast) genuinely hang out with many creators.
4. **Mentions.** Each surviving link occurrence is a *mention* of the pair {A, B}. A mention is *clean*
   unless its sentence contains a drama word (same drama list as rule 1); a drama mention is kept in
   `reasons` with `drama: true` but never counts toward keeping the pair. This catches feuds described
   outside a drama heading.
5. **Keep** the pair {A, B} if either:
   - **mutual:** B's page also has a candidate link to A that survived rules 1–3; or
   - **cue:** the sentence containing the link has a hangout cue: collaborate/collab, friend(s) with / best
     friend / close friend, member of / members / group / crew / squad, co-host / co-founded / podcast with,
     roommate, duo, appeared with / alongside, featuring / feat. Plain "with" is **not** a cue.
   Precisely:
   - **cue:** at least one clean mention (from either page) has a cue word. A cue pair survives drama
     elsewhere: creators who collabbed and later feuded did hang out (e.g. Mini Ladd and Terroriser).
   - **mutual:** each page has at least one clean mention of the other, and **the pair has no drama mention
     and no link inside a drama section on either page**. Plain mutual links are the weaker evidence, so any
     sign of a feud drops a mutual-only pair. (Drama-section links are not mentions under rule 1, but the
     step still notes them per pair for this check.)
   - A pair that meets both is kind `cue` + `mutual` (stored as `kind: "both"`).

A connection is undirected. Its **strength** is used only for ordering: `both`, then `mutual`, then `cue`, then by
the number of surviving mentions across both pages, then by title.

### Outputs

- `make connections` → `pipeline/connections.py`. Reads the newest extracted dump (extracting it if needed,
  as `import_dump` already does) and the current snapshot; writes
  `data/connections/current.json`:
  `{dump, snapshot_sha256, edges: [{a, b, kind: "both"|"mutual"|"cue", mentions: n, reasons: [{from, section, sentence, cue, drama}]}]}`
  with `a < b` by id, sorted, byte-identical for the same inputs. If the existing file's `dump` and
  `snapshot_sha256` already match the newest dump and the current snapshot, the step does nothing (the
  dump parse takes minutes, so the weekly run skips it when neither changed). `reasons` holds every surviving mention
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
  listing N random connections, **split evenly by kind** (cue-only, mutual-only, both; any remainder goes
  to the largest kind) so each kind's precision can be judged: both titles, kind, every reason (page, section, sentence) and both wiki
  links, with a blank "OK / wrong" mark per row. It also lists the 25 highest-degree creators (hub check)
  and a few named spot checks (VanossGaming, Markiplier, H3h3Productions, Mini Ladd).
- The owner marks the sample. **Bar:** at most 5 of 50 wrong (90%), and no feud among the wrong ones.
  Tuning the word lists and hub list is fine; then redraw with a new seed. If one kind is clearly the
  problem, the config can switch that kind off (`kinds:` list) and the sample is redrawn. A random 50 cannot
  prove "zero feuds" overall, so the sample file also lists **every** kept pair where either page has a
  drama section that mentions the other (the riskiest pairs), for the owner to skim. If the bar cannot be
  met by tuning, stop and come back to approach B (new plan).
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
- Drama handling: a drama sentence never counts; a cue pair survives drama elsewhere, a mutual-only pair
  does not (see rule 5).
- Templates, infoboxes, navboxes and tables are ignored; list items count as sentences.
- The sample is split evenly by kind, plus a full list of the riskiest pairs; a kind can be switched off.
- The step skips itself when the dump and snapshot are unchanged.
- Hubs: a committed id list, no degree cap.

## Left to the builder

- Module/function split inside `pipeline/connections.py`, sentence splitting, how the word lists, hub ids and `kinds` are stored
  (one committed YAML file is preferred), test fixtures (small synthetic wikitext pages).
- Exact panel CSS (match "Similar creators").
