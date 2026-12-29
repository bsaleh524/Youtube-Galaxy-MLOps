# Files you can delete

Local files that are safe to remove. Claude never deletes these itself; it adds them here and you delete them when you want. Everything is under `data/`, which is gitignored, so none of it is on GitHub.

**Never delete:**
- `data/model/galaxy/` and `data/model/galaxy.prev/` (the live model and the one name carry-over needs);
- `data/seed/`, `data/raw/current`, and the snapshot it names;
- `data/embeddings/`, `data/cluster_names.json`;
- the newest build in `data/artifacts/galaxy/`;
- `archive/`.

When you delete something, remove its row (or move it to *Done*) and commit.

## Pending

| Path | Size | Added | Why it's safe |
|---|---|---|---|
| `data/_before_plan2_run/` | 510 MB | 2026-11-18 | The model and embeddings from before the fresh Task 11 run. The fresh run reproduced them byte-for-byte. |
| `data/raw/snapshots/20261118-041529/` | 45 MB | 2026-11-18 | Identical copy of the seed (same sha256 `19e7a79c…`). The current snapshot is `20261118-171651`. |
| `data/raw/snapshots/20261118-171358/` | 45 MB | 2026-11-18 | Same: an accidental extra `make seed` run, identical content. |
| `data/artifacts/galaxy/20261118-155920-c390a7b8/` | 40 MB | 2026-11-18 | Build identical to the newest one (`20261118-171847-c390a7b8`). |
| `data/artifacts/galaxy/20261118-171817-c390a7b8/` | 40 MB | 2026-11-18 | Same: identical build. |
| `data/artifacts/galaxy/20261118-171847-c390a7b8/` | 40 MB | 2026-11-22 | Checkpoint 2 build; superseded by `20261122-160428-c390a7b8` (same data, plus the licence link). |
| `data/artifacts/galaxy/20261122-160428-c390a7b8/` | 40 MB | 2026-11-23 | Never published; superseded by `20261123-022138-c390a7b8` (same data, licence now "CC BY-SA 3.0"). |
| `data/runs/20261118-fit-k120/` | 0.4 MB | 2026-11-18 | First k=120 fit report; the fresh fit `data/runs/20261118-171713/` has identical names and packs. |
| `data/runs/20261118-assign-check/`, `data/runs/20261118-171835/` | <0.1 MB | 2026-11-18 | One-off weekly-mode check reports. |
| `data/experiments/issue5/fix12/`, `data/experiments/issue5/blend50/` | 64 MB | 2026-11-23 | Issue #5 experiment variants that lost to fix 1. Scores kept in the `.md` files next to them and in NOTES. |
| `data/experiments/issue5/fix1/` | 32 MB | 2026-11-23 | Byte-identical to the live `data/embeddings/` (fix 1 was adopted). |
| `data/experiments/issue5/baseline_model/` | 233 MB | 2026-11-23 | Identical copy of `data/model/galaxy.prev/` (the pre-issue-5 model). |
| `data/experiments/issue5/baseline_embeddings/` | 32 MB | 2026-11-23 | Pre-issue-5 embeddings. Only needed to go back to the old map; safe once you're happy with the new one. |
| `data/spike/` | 11 MB | 2026-11-18 | Synthetic spike index from Plan 1. Optional: regenerate any time with `uv run python -m pipeline.synthetic --out data/spike` (useful for issue #1 CPU tests). |

One command for all of the above except the optional `data/spike/`:

```bash
rm -rf data/_before_plan2_run data/raw/snapshots/20261118-041529 data/raw/snapshots/20261118-171358 \
  data/artifacts/galaxy/20261118-155920-c390a7b8 data/artifacts/galaxy/20261118-171817-c390a7b8 \
  data/artifacts/galaxy/20261118-171847-c390a7b8 data/artifacts/galaxy/20261122-160428-c390a7b8 \
  data/runs/20261118-fit-k120 data/runs/20261118-assign-check data/runs/20261118-171835 \
  data/experiments/issue5/fix12 data/experiments/issue5/blend50 data/experiments/issue5/fix1 \
  data/experiments/issue5/baseline_model data/experiments/issue5/baseline_embeddings
```

Frees about 1.1 GB.

### Plan 4 ledger (added 2026-11-24)

`.superpowers/sdd/2026-11-24-plan-4-chat-search/`: the plan's progress ledger (git-ignored). Plan 4 is done, and its rulings are recorded in the final summary and in `docs/NOTES.md`. It's a few KB.

```bash
rm -rf .superpowers/sdd/2026-11-24-plan-4-chat-search
```

### Plan 5 ledger (added 2026-11-24)

`.superpowers/sdd/2026-11-24-plan-5-eval-gate/`: the plan's progress ledger (git-ignored). Plan 5 is merged (PR #12); its rulings are in the PR summary and `docs/NOTES.md`. A few KB.

```bash
rm -rf .superpowers/sdd/2026-11-24-plan-5-eval-gate
```

### Extracted dump XML (added 2026-12-27)

`data/dumps/x/20261124-cc194de3/`: `make import-dump` unpacks the newest dump here and reuses it on re-runs. The `.7z` next to it is the kept copy, so this can go any time (the next import re-extracts it). About 436 MB.

```bash
rm -rf data/dumps/x/20261124-cc194de3
```

### Old-rule dump import (added 2026-12-27)

`data/raw/snapshots/20261227-062125/` (54 MB): the first dump import under the old rule (pages with no channels were kept). Superseded by `20261227-212004`. `data/runs/import-20261124-cc194de3.old-rule/`: that import's report (<0.1 MB).

```bash
rm -rf data/raw/snapshots/20261227-062125 data/runs/import-20261124-cc194de3.old-rule
```

### Plan 6 leftovers (added 2026-12-27)

- `data/embeddings.reembedded/` (34 MB): an identical re-embed copy made while verifying the subprocess fix (`diff -rq` against `data/embeddings/` finds no difference).
- `data/artifacts/galaxy/20261227-215231-44f4af8c/` (48 MB): superseded by `20261227-215900-44f4af8c`, same numbers.
- `data/raw/snapshots/20261227-212004/` (54 MB): superseded by `20261227-221525`, the same dump re-imported with the bio fixes (BIRTHYEAR once, no leftover `{{…`; 41 descriptions changed). `data/runs/import-20261124-cc194de3.pre-bio-fix/` (<0.5 MB): that import's report.

```bash
rm -rf data/embeddings.reembedded data/artifacts/galaxy/20261227-215231-44f4af8c \
  data/raw/snapshots/20261227-212004 data/runs/import-20261124-cc194de3.pre-bio-fix
```

Keep `20261227-215900-44f4af8c` until a build from `20261227-221525` replaces it.

### Plan 6 ledger (added 2026-12-27)

`.superpowers/sdd/2026-12-27-plan-6-dump-refresh/`: the plan's progress ledger (git-ignored), about 1 MB. Delete it after the PR merges; its rulings go in the PR summary and `docs/NOTES.md`.

```bash
rm -rf .superpowers/sdd/2026-12-27-plan-6-dump-refresh
```

### Plan 7 leftovers (added 2026-12-28)

- `data/artifacts/galaxy/20261228-051510-10618494/`, `20261228-051727-10618494/`, `20261228-051946-10618494/`, `20261228-052140-10618494/`, `20261228-053020-10618494/` (48 MB each): the switch and test runs, superseded by `20261228-053244-10618494`. The first four came from the rescaling bug (see NOTES). Their gate results are in `data/runs/eval-20261228-0515…`, `…0517…`, `…0519…`, `…0521…`, `…0530…` (36 KB each) and their cluster runs in `data/runs/20261228-051108`, `20261228-051600`, `20261228-051820`, `20261228-052039`, `20261228-052604` (4 KB each).
- The `umap*.pkl` files that Plan 7 planned to list in `data/model/galaxy.prev/` are already gone: the first t-SNE run rotated that folder. The remaining UMAP pickles sit in folders listed above (`data/_before_plan2_run/`, `data/experiments/issue5/baseline_model/`).

```bash
rm -rf data/artifacts/galaxy/20261228-051510-10618494 data/artifacts/galaxy/20261228-051727-10618494 \
  data/artifacts/galaxy/20261228-051946-10618494 data/artifacts/galaxy/20261228-052140-10618494 \
  data/artifacts/galaxy/20261228-053020-10618494 \
  data/runs/eval-20261228-051510-10618494 data/runs/eval-20261228-051727-10618494 \
  data/runs/eval-20261228-051946-10618494 data/runs/eval-20261228-052140-10618494 \
  data/runs/eval-20261228-053020-10618494 \
  data/runs/20261228-051108 data/runs/20261228-051600 data/runs/20261228-051820 \
  data/runs/20261228-052039 data/runs/20261228-052604
```

Keep the newest build `20261228-053244-10618494` and the live build `20261227-221943-10618494` (until the t-SNE build is published and confirmed live).

### Plan 7 ledger (added 2026-12-28)

`.superpowers/sdd/2026-12-27-plan-7-tsne-layout/`: the plan's progress ledger and run logs (git-ignored), under 1 MB. Delete it after the PR merges.

```bash
rm -rf .superpowers/sdd/2026-12-27-plan-7-tsne-layout
```

### Plan 9 leftovers (added 2026-12-29)

`.superpowers/sdd/2026-12-28-plan-9-connections/`: the plan's ledger, briefs, review diffs and a saved
patch of an accidental repo-wide reformat (git-ignored, a few MB). Delete it after the PR merges.

Unused AI models downloaded while choosing one (the pipeline uses only the 14B model; keep that one):
`~/.cache/huggingface/hub/models--mlx-community--Qwen2.5-7B-Instruct-4bit` (4.0 GB) and
`~/.cache/huggingface/hub/models--mlx-community--Qwen2.5-3B-Instruct-4bit` (1.6 GB).

```bash
rm -rf .superpowers/sdd/2026-12-28-plan-9-connections
rm -rf ~/.cache/huggingface/hub/models--mlx-community--Qwen2.5-7B-Instruct-4bit ~/.cache/huggingface/hub/models--mlx-community--Qwen2.5-3B-Instruct-4bit
```

### Plan 10 ledger (added 2026-12-29)

`.superpowers/sdd/2026-12-29-plan-10-bingo/`: the plan's ledger, briefs and review diff (git-ignored, under 1 MB). Delete it after the PR merges.

```bash
rm -rf .superpowers/sdd/2026-12-29-plan-10-bingo
```

## Done

_(nothing yet)_
