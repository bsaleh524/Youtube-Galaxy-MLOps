# Plan 11: connection strength + "why" box — design

Part 1 of the scandal series ("Hung out with" lists) is labelled (first full run finished 2026-12-31:
10,339 edges, 5,234 creators). Before it goes public, the owner wants the list to show how strong each
link is and to let viewers see the receipts.

## Intent

- The owner's example: Markiplier–Egoraptor is one sentence on one page; Markiplier–Muyskerm and
  –LordMinion777 come up repeatedly on both pages. The list should make that visible without labels.
- For the video, the on-camera moment is the receipts: tap a name, see the wiki sentences.

## Decided (owner, 2027-01-01, from mockup 2)

- Keep today's list of name buttons (strongest first, first 12, "Show all (N)"). **No tier names**
  ("Close friends", "Collabed"…) anywhere on the page.
- Buttons **fade** as links get weaker: three shades.
- Fine print under the list: **"Read from the YouTube Wiki by an AI; may include mistakes."**
- A **"why" box**: tapping a name opens a box under the list with the quoted hung-out sentences and
  a "Go to <name> →" button.

## Approaches considered (for the shading)

1. **Shade by strength level (chosen).** Level 3 = on both pages and 3+ hung-out sentences; level 2 =
   on both pages or 2+ sentences; level 1 = one sentence on one page. Ties share a shade, so the fade
   says something true.
2. Shade by position in the list: smooth, but two equally strong links would get different shades.
3. Show a number: precise but noisy, and the owner asked for no labels.

## Design

- **Strength** per pair from `data/connections/current.json` (`mutual`, `hung_out`), rule above.
  Order stays: mutual first, then hung-out count, then title (`pipeline.connections.neighbours`).
- **connections.json** changes shape from `{id: [ids]}` to `{id: [[id, level], …]}` strongest first
  (live creators only, as today). The map highlight keeps using just the ids.
- **Quotes** ride in the existing per-cluster detail shards (loaded when a creator is opened):
  `details/cluster_<key>.json[id].hung_out = {other_id: [{page, url, text}]}` — only sentences
  labelled hung_out, at most 3 per pair, each cut to 300 characters with "…". `page` is the title of
  the page the sentence is on, `url` its wiki URL. Budget: the build's size table must show the
  detail shards grow by no more than 5 MB in total; if over, lower the per-pair cap to 2.
- **Why box**: tapping a name shows the box (button gets `aria-expanded="true"`, gold outline); tapping
  it again or another name closes/switches; "Go to <name> →" selects that creator (today's one-tap
  behaviour moves to this button). Each quote ends "— <page>'s page" linking to that wiki page, and the
  box ends "Quoted from the YouTube Wiki (CC BY-SA)". Before the detail shard has loaded the box says
  "Loading…"; if there are no quotes (e.g. an old build), it shows just the Go button. All wiki text
  is set as text, never HTML; links go through `safeUrl`.
- **Fine print** always shown under the list when it has entries.

## Non-goals

- No new AI run, no change to labels, the quality check or the model.
- No tier names, no numbers on the page.
- Cliques map (part 2) and predictor (part 3) are separate plans.

## Left to the builder

- Exact colours of the three shades, within the site's tokens; level-1 text must keep ≥ 4.5:1
  contrast on the panel background.

## Open for the owner (asked separately, not blocking)

- にじさんじ (the Nijisanji agency page, 95 links) tops the most-connected list. `connections.yaml`
  says creator groups are deliberately *not* hubs; excluding it is a one-line config change plus a
  quick cache-only re-run.
