# Plan 7: t-SNE map layout

## Why

The owner's old Streamlit app looked better with t-SNE than the current map does with UMAP. A spike on the live build (2026-12-27, 21,695 creators) agreed by eye and by numbers:

| Layout | Neighbours kept on the map |
|---|---|
| UMAP, live map | 9% |
| UMAP, refitted today | 11% |
| **t-SNE, perplexity 30** | **27%** |
| t-SNE, perplexity 80 | 25% |
| t-SNE, exaggeration 3 | 6% |

"Neighbours kept" is the share of each creator's exact top-10 neighbours (in the 384-d embedding space) that are also among its 10 nearest dots on the 2D map.

The live map is also lopsided because 41% of creators were placed onto the November UMAP fit rather than fitted. The new design removes that kind of drift.

## Goal

Lay out every creator with t-SNE, in 2D and 3D, and keep the layout fresh with a full refit every week that starts from last week's positions, so the map stays stable.

**Non-goals:**
- changing the clusters, their count (#18) or their names;
- clustering itself, which stays KMeans on the 384-d vectors;
- search, chat, the Worker index, eval questions;
- web changes beyond what a different coordinate range needs.

**Anti-goals:**
- a map that visibly reshuffles from one week to the next;
- publishing the first t-SNE map before the owner has looked at it;
- new paid services or anything running on Hostinger.

## Approaches

1. **Place only new creators onto a fixed t-SNE map** (openTSNE `transform`), as UMAP does today. Existing dots never move. The cost: the same drift that made the live map lopsided, plus a saved t-SNE object to keep around.
2. **Full refit every week, warm-started from last week's positions** (owner's choice). Every creator is re-laid out each week, so there's no drift. Dots move a little, and alignment keeps that small.
3. Cold refit every week plus alignment. Rejected: slower, and the map changes much more from week to week.

## Decided

- **Library:** openTSNE `==1.0.4` (BSD-3), pinned like the other dependencies. No pickled reducers are needed: a warm start only needs last week's coordinates, which `layout.npz` already holds. The two UMAP pickles (`umap2d.pkl`, `umap3d.pkl`, about 240 MB) and the `umap-learn` dependency go away, unless the builder finds another real use for them.
- **Parameters:** perplexity 30, metric cosine, `random_state=42`, 2D with the default FFT method, 3D with `negative_gradient_method="bh"`, since openTSNE's FFT method is 2D only.
- **Weekly (assign mode):**
  - Clusters work as they do today: an unchanged creator keeps its cluster, a new or edited one goes to the nearest centroid, and centroids are recomputed.
  - The layout is a full t-SNE refit of all current creators, with no early-exaggeration phase.
  - The starting positions:
    - unchanged and edited creators start where they were;
    - a new creator starts at the mean position of its 10 nearest existing creators (cosine, on embeddings);
    - removed creators are dropped.
  - The result is then aligned to last week's layout: rotation, uniform scale and shift on shared ids, using the existing `clusterlib.procrustes_align`.
    - Superseded 2026-12-28: layout alignment is rigid (rotation/reflection + shift, no scale) so t-SNE keeps its native scale; see docs/NOTES.md (Plan 7).
- **Fit mode** (`make recluster`, and the first switch): cold t-SNE with openTSNE's default initialisation and schedule, aligned to the previous layout for orientation when one exists.
- **The first switch:** when the saved model's layout isn't t-SNE (a new `layout` block in `model.json` records the method and parameters), the weekly run does one cold fit for the layout only. Clusters, keys, names and colours stay untouched. After that, every week is a warm refit.
- **Stability check:** each run reports how far the shared creators moved after alignment, as a share of the map's width: median, 95th percentile and maximum, for 2D and 3D.
  - **Baseline:** movement is measured against the layout of the **live published build**, not against `galaxy.prev`. A run that failed the gate can't then become the next week's baseline, so small moves can't add up unnoticed. *(Claude's call.)*
  - **Gate:** the gate fails if the 2D 95th percentile exceeds **3%**. The spike measured 0.7% for a simulated week with 1% new creators. *(Claude's call; the owner can change the number.)*
  - **On failure:** the whole week's publish is blocked, and the run fails loudly, as any gate failure has since Plan 6. Nothing is rolled back or retried automatically. The owner looks, then either publishes with `--no-gate` or leaves it. *(Claude's call.)*
  - **Exception:** cold layouts skip this check, since the map is meant to change there. The review hold below covers them.
- **Review hold for cold layouts (owner's choice):** a cold layout reshuffles every dot. That covers the first switch from UMAP and any `make recluster`.
  - **Marking:** the model records that its layout is a cold fit waiting for review.
  - **Gate check:** while that mark is set, the gate fails with a clear "layout waiting for owner review" reason, so the Sunday job can't publish it.
  - **Approval:** the owner previews it locally, then runs `make approve-layout`, which clears the mark. The next run, or a manual `make publish`, then publishes normally.
  - **No accidental approval:** warm weekly refits never set the mark, and nothing else clears it.
- **Drift wording:** layout drift no longer exists. The existing `drift_share` / "re-cluster recommended" message stays, because it's about cluster assignment, and it now says so (ties to #18).
- **Runtime budget:** time isn't a concern (owner: "It's ok if it takes time"). The spike measured, on the owner's Mac:
  - 2D warm, 250 iterations: about 40 s;
  - 3D cold: about 210 s;
  - 3D warm, 500 iterations: about 130 s.
- **Owner checkpoint:** the first switch goes through the review hold. The owner looks at the local preview in 2D and 3D before `make approve-layout`. Dot size and opacity may need tuning, because t-SNE spreads creators evenly instead of in dense blobs.

## Left to the builder

- Iteration counts for the warm refit. The spike suggests 250 for 2D. 3D warm movement wasn't measured, so measure it and pick a count that keeps the 3D 95th percentile low too.
- Whether `compare_k`'s stand-in reducer and the docs (README, NOTES, IMPLEMENTATION_PROMPT) need more than renaming UMAP to t-SNE.
- Tests:
  - small synthetic data for the warm-start positions of new creators;
  - alignment;
  - the movement report and the gate's 3% check, measured against the live build;
  - the review hold: a cold layout fails the gate until `make approve-layout`, and a warm refit never sets the mark;
  - the first-switch path (an old UMAP model triggers one cold layout fit and keeps its clusters and names);
  - saving and loading a model without the pickles.

## Spike numbers (for reference)

- 2D cold, perplexity 30: 48 s.
- Warm refit with 1% new creators, movement after alignment as a share of map width:

  | Iterations | Median | 95th percentile | 99th percentile | Max |
  |---|---|---|---|---|
  | 100 | 0.12% | 0.41% | 0.87% | 5.0% |
  | 250 | 0.18% | 0.74% | 1.5% | 6.4% |

  Before alignment the movement was about 4–8%, almost all of it the whole map stretching and rotating.
- 3D cold (BH) kept 29% of neighbours.
