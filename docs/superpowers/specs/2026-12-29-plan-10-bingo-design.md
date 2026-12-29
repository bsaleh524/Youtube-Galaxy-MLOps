# Plan 10 — 2027 Creator Drama Bingo (design)

Date: 2026-12-29. Branch: `plan-10-bingo`. Approved by the owner in chat. Source of the idea and the square
pool: the owner's Notion page "AI Scandel Predictor" → "🎯 2027 Creator Drama Bingo (companion piece)".

## Intent

A playful companion to the owner's scandal-predictor video: visitors make their own random 2027 creator-drama
bingo card, print it, and mark it by hand through the year. Out before 2027 gets going.

## Goals

- A page at **spookypharaoh.com/bingo/** that deals a random 5×5 card (24 squares + a free centre) from a pool
  of generic event squares, with **Shuffle** to deal again as often as the visitor likes.
- Each card has a short **code** shown on it; `/bingo/?card=<code>` recreates exactly that card.
- **Print** (paper, or the browser's "Save as PDF") and **Download image** (PNG).
- An optional **spicy squares** toggle that adds the "serious (kept generic)" squares. The owner likes these;
  the toggle stays, default off (my call, one line to flip).

## Non-goals

- No tracking of checked squares on the site, no accounts, no year-end verification (owner: "just printing it
  would work").
- No real names on any square; no creator-specific predictions (those belong to the private predictor).

## Anti-goals

- A square that accuses or implies a specific person did something. Square rules from the Notion notes:
  generic event types only; nothing about health, family or private life.
- Anything that costs money or needs a server.

## Constraints

- Static files on Hostinger (static-only), $0, no third-party scripts or trackers.
- Lives in the existing `web/` project (TypeScript, Vite, Vitest), matching the home page's look
  (`web/home/home.css`, dark).
- Publishing only on the owner's go, like the galaxy.

## Approaches

- **Browser-generated cards on a static page (picked).** Free, shuffles instantly, works offline once loaded.
- Pre-made PDFs: rejected, cannot shuffle.
- Server-side generation: rejected, Hostinger is static-only.

## Design

- **Square pool:** one plain-text file, `web/bingo/squares.txt`, one square per line, `# Category` lines as
  headings, and a `## Spicy` section whose squares are only used with the toggle on. Seeded from the Notion
  pool (40 regular squares in six categories + 4 spicy). Editing the file needs no code change; a test checks
  there are at least 24 regular squares, no duplicates, and no line over ~90 characters (fits a square).
- **Card code:** 6 characters from an unambiguous alphabet (no 0/O/1/I/L), encoding a random seed and the
  spicy flag. A seeded PRNG + Fisher–Yates picks 24 distinct squares; the same code always gives the same
  card for the same pool. Invalid or missing `?card=` → deal a new random card. The URL updates (without
  reloading) when a card is dealt, so the address bar is shareable.
- **Page:** title "2027 Creator Drama Bingo", the 5×5 grid (centre "FREE"), the code under the grid, buttons
  Shuffle / Print / Download image, the spicy toggle, and a one-line disclaimer: "A joke, not an accusation.
  No real names on any square." Readable on a phone; print CSS hides the buttons and prints the card on one
  page.
- **Image download:** draw the card onto a canvas (title, grid, wrapped text, code) and save as
  `drama-bingo-<code>.png`. No library.
- **Build and publish:** a second Vite build for `/bingo/` (`make web-build` builds both), and `pipeline.publish`
  gains a `bingo` target (and `all` includes it) uploading to `public_html/bingo/`. The home page gets a second
  card linking to `/bingo/`.

## Decided by the owner

- Printing is enough; cards must shuffle / randomly generate.
- Keep the spicy squares.
- The short design above (approved 2026-12-29).

## My calls

- Spicy toggle default off; the code carries the spicy flag so shared cards match.
- 6-character codes; square text file format; PNG via canvas; print via the browser.

## Left to the builder

- Module split under `web/src/bingo/`, PRNG choice (any small seeded one, e.g. mulberry32), exact CSS,
  canvas layout details, the second Vite config's shape.
