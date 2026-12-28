# Plan 7: t-SNE Map Layout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Lay out every creator with openTSNE in 2D and 3D, refitted every week from last week's positions. Hold any from-scratch layout for the owner's review, and fail the gate if a weekly refit moves the live map too much.

**Architecture:**
- A new `pipeline/layout.py` wraps openTSNE. It has cold fits, warm refits and warm start positions behind a small injectable `Layouter`.
- `pipeline/cluster.py` uses it in fit mode (cold) and in assign mode: a cold fit for the first switch, otherwise a warm refit. Both align to the previous model with the existing `clusterlib.procrustes_align`. The UMAP pickles go.
- Each build's manifest records the layout's `lineage`, meaning the id of the cold fit it descends from.
- A new `pipeline/layout_check.py` compares a candidate build with the live build, and the gate gains one `layout` check:
  - **same lineage:** movement ≤ 3%;
  - **new lineage:** it must be owner-approved via `make approve-layout`.

**Tech Stack:** Python 3.11, numpy, scikit-learn, openTSNE 1.0.4, pytest, ruff, uv.

**Spec:** `docs/superpowers/specs/2026-12-27-plan-7-tsne-layout-design.md`

## Global Constraints

- openTSNE pinned exactly: `openTSNE==1.0.4`, in both the `pipeline` and `ci` dependency groups. Remove `umap-learn`.
- t-SNE parameters: perplexity 30, metric cosine, `random_state=42` (= `cluster.SEED`). 2D uses the default FFT gradient; 3D uses `negative_gradient_method="bh"`.
- Warm refit: no early exaggeration (`early_exaggeration_iter=0`).
- Starting positions: unchanged and edited creators start at their previous position. A new creator starts at the mean position of its **10** nearest existing creators (cosine, on embeddings). Removed creators are dropped.
- Every new layout is aligned to the previous model's layout (rotation, uniform scale, shift) on shared ids, using `clusterlib.procrustes_align`.
  - Superseded 2026-12-28: layout alignment is rigid (rotation/reflection + shift, no scale) so t-SNE keeps its native scale; see docs/NOTES.md (Plan 7).
- Stability gate: 2D movement 95th percentile ≤ **0.03** of the live layout's width, measured after alignment against the **live published build**. The new gate.yaml key is `layout_move_p95_max: 0.03`.
- Cold layouts (fit mode, first switch) skip the stability check. A build whose layout lineage differs from the live build's fails the gate until the owner approves that lineage.
- Clusters, keys, names, colours, search, chat, the Worker index and eval questions do not change.
- Repo rules (CLAUDE.md):
  - $0, with no paid services; nothing runs on Hostinger.
  - `data/` is gitignored and never committed; no JSON or data files in git.
  - Small commits, pushed to `plan-7-tsne-layout` after each one. Stage specific paths. Never push to `main`.
  - Modules import heavy libraries (torch, openTSNE, mlflow) lazily, inside functions.
  - Deletable local files go in `docs/TO_DELETE.md`; Claude never deletes them.
  - Never run `make recluster FRESH=1`. No publish without the owner's explicit go.

## Review Focus

1. **The live build's directory is missing locally** (pruned by hand). The gate must fail the `layout` check with a reason naming the missing version. It must not crash or pass silently. *(Task 4 test.)*
2. **The candidate and live builds share too few creators to align** (fewer than dim + 1). The movement result is `None`, and a same-lineage build then fails with "too few shared creators". *(Task 4 test.)*
3. **An existing model directory still holds `umap2d.pkl`/`umap3d.pkl`.** Loading works and ignores them, and the next save drops them. *(Task 2 test.)*
4. **Assign mode on a t-SNE model where almost no current creator was in the previous model** (fewer than 11 shared). It must fall back to a cold layout with a new lineage instead of crashing in the 10-nearest start-position code. *(Task 3 test.)*
5. **`make approve-layout` when the newest build's lineage is already live, or is a UMAP build with no lineage.** It prints that nothing needs approval and exits 0 without writing an approval. *(Task 4 test.)*

---

### Task 1: `pipeline/layout.py`, the openTSNE wrapper

**Files:**
- Create: `pipeline/layout.py`
- Create: `tests/test_layout.py`
- Modify: `pyproject.toml` (remove `umap-learn` from `pipeline`; add `openTSNE==1.0.4` to `pipeline` and `ci`; in the lazy-import comment, `umap` → `openTSNE`), `uv.lock` (`uv lock`)

**Interfaces:**
- Produces:
  - `TSNE_PARAMS = {"perplexity": 30, "metric": "cosine"}`
  - `WARM_ITERS = {2: 250, 3: 250}`: iterations per dimension for warm refits; Task 5 may retune the 3D value.
  - `START_NEIGHBOURS = 10`
  - `class Layouter(Protocol)`: `cold(X: np.ndarray, n_components: int) -> np.ndarray` and `warm(X: np.ndarray, init: np.ndarray, n_components: int) -> np.ndarray`, both returning float32 `(n, n_components)`.
  - `class TsneLayouter`: `__init__(self, seed: int = 42, perplexity: float = 30, n_jobs: int = -1)`; implements `Layouter`. 3D uses `negative_gradient_method="bh"`. Warm runs use `initialization=init`, `early_exaggeration_iter=0` and `n_iter=WARM_ITERS[n_components]`.
  - `def start_positions(X: np.ndarray, ids: list[str], prev_ids: list[str], prev_pos: np.ndarray, k: int = START_NEIGHBOURS) -> np.ndarray`: a row for every id in `ids`. An id in `prev_ids` gets its previous position. Any other id gets the mean of `prev_pos` over its `k` nearest (cosine on `X`) ids among those in both `ids` and `prev_ids`. Raises `ValueError` if fewer than `k` ids are shared.
  - `def to_meta(lineage: str, cold: bool) -> dict`: returns `{"method": "tsne", **TSNE_PARAMS, "lineage": lineage, "cold": cold}`.

- [ ] **Step 1: Write the failing tests** in `tests/test_layout.py`. Use synthetic blobs: 4 well-separated unit-norm clusters × 40 points in 16 dims. Real-openTSNE tests construct `TsneLayouter(perplexity=10, n_jobs=1)`, since perplexity 30 needs more than 90 points and stays the production default.
  - `test_start_positions_keeps_known_ids`: ids present in `prev_ids` get exactly `prev_pos` rows, even when the order differs.
  - `test_start_positions_places_new_id_at_mean_of_nearest`: a new id whose 10 nearest shared ids are known gets `prev_pos[those].mean(0)`. Build the data so the nearest set is unambiguous.
  - `test_start_positions_needs_k_shared`: with 5 shared ids and `k=10`, raises `ValueError`.
  - `test_cold_layout_separates_blobs`: 2D cold fit; the mean distance within a blob is under 0.5× the mean distance between blob centres. Also check shape `(160, 2)` and dtype float32.
  - `test_cold_3d_shape`: 3D cold fit returns `(160, 3)`, all finite.
  - `test_warm_from_converged_moves_little`: a warm 2D refit initialised from a cold result. After `clusterlib.procrustes_align`, the median move is < 0.02 × the cold layout's width (`np.ptp(...,0).max()`).
  - `test_to_meta`: `to_meta("r1", True) == {"method": "tsne", "perplexity": 30, "metric": "cosine", "lineage": "r1", "cold": True}`.
- [ ] **Step 2:** Run `uv run pytest tests/test_layout.py -v`. Expected: FAIL (`ModuleNotFoundError: pipeline.layout`).
- [ ] **Step 3:** Update `pyproject.toml` and run `uv lock && uv sync`. Implement `pipeline/layout.py`, importing `openTSNE` inside the methods.
- [ ] **Step 4:** Run `uv run pytest tests/test_layout.py -v && uv run ruff check pipeline tests`. Expected: all pass, ruff clean.
- [ ] **Step 5: Commit and push.** Stage `pipeline/layout.py`, `tests/test_layout.py`, `pyproject.toml` and `uv.lock`, then commit: `feat: openTSNE layout module (cold, warm, start positions)`.

### Task 2: Fit mode on t-SNE, and a model without pickles

**Files:**
- Modify: `pipeline/galaxy_model.py`:
  - drop `reducer2d` and `reducer3d` from `GalaxyModel`, the pickle saving and loading, `import pickle`, and `save_model`'s `reducers` parameter;
  - update the docstring;
  - `load_model` ignores any leftover `umap*.pkl`.
- Modify: `pipeline/cluster.py`:
  - `fit(..., layouter: Layouter | None = None)` replaces `reducer_factory`; `None` means `TsneLayouter(seed)`;
  - delete `umap_factory`, `UMAP_PARAMS` and `ReducerFactory`;
  - `meta["layout"] = layout.to_meta(run_id, cold=True)` replaces `meta["umap"]`;
  - in `main`, `save_model(..., reducers=...)` becomes `save_model(model, target)`, and the `--no-save` help says "under the run dir only";
  - update the module docstring.
- Modify: `pipeline/compare_k.py`: `_NoLayout` implements `Layouter` (`cold` and `warm` return zeros) and is passed as `layouter=`.
- Modify: `pipeline/naming_brief.py:256`, docstring only ("UMAP pickles" → "layout arrays").
- Modify tests:
  - `tests/test_cluster_fit.py`: replace `pca_factory` with a `PcaLayouter` test double (cold = first-n PCA dims; warm = returns `init`). Delete the UMAP and pickle tests (`HAS_UMAP`, `test_real_umap_fit_is_deterministic`, `test_save_without_reducers`, the unpicklable test). Adapt the round-trip test.
  - `tests/test_build_artifacts.py:42`: drop the reducer kwargs.

**Interfaces:**
- Consumes: Task 1 `Layouter`, `TsneLayouter`, `to_meta`.
- Produces:
  - `GalaxyModel(meta, centroids, ids, hashes, labels, xy2, xyz3, neighbors, from_fit=None, registry=None)`;
  - `save_model(model, path)`;
  - `fit(X, ids, hashes, k, prev, embedding_model, embeddings_sha256, run_id, seed=SEED, layouter=None)`;
  - `model.meta["layout"]` = `{"method","perplexity","metric","lineage","cold"}`.

- [ ] **Step 1: Write and adapt the failing tests** in `tests/test_cluster_fit.py`.
  - `test_fit_records_tsne_layout_meta`: `model.meta["layout"] == layout.to_meta("r1", True)`, and `"umap" not in model.meta`.
  - `test_fit_uses_layouter_cold_for_both_dims`: a recording layouter sees `cold` called with n_components 2 and 3, and never `warm`.
  - `test_load_ignores_leftover_umap_pickles`: save, write a junk `umap2d.pkl` into the directory, load succeeds, and a re-save to the same path leaves no `umap*.pkl` in it.
  - `test_save_load_round_trip`: `back` equals `model` on ids, hashes, meta, labels, xy2, xyz3 and neighbors, with no reducer attributes.
- [ ] **Step 2:** Run `uv run pytest tests/test_cluster_fit.py -v`. Expected: the new tests FAIL (`meta` has `umap`; `GalaxyModel` has reducer fields).
- [ ] **Step 3:** Make the changes listed under Files.
- [ ] **Step 4:** Run `uv run pytest tests/test_cluster_fit.py tests/test_build_artifacts.py tests/test_compare_k.py -v`. Expected: PASS. `tests/test_cluster_assign.py` may still fail on reducers; Task 3 owns it.
- [ ] **Step 5: Commit and push** the changed files: `feat: fit mode lays out with t-SNE; model drops UMAP pickles`.

### Task 3: Assign mode: first switch (cold) or warm refit

**Files:**
- Modify: `pipeline/cluster.py`:
  - `assign(..., layouter: Layouter | None = None)`;
  - update the docstring, and the drift log text: "re-cluster recommended: … of creators assigned to a cluster by assign since the last fit".
- Modify: `tests/test_cluster_assign.py`:
  - replace the `FirstDims` reducers with a recording `PcaLayouter`-style double;
  - delete `test_assign_without_reducers_fails_clearly` and `test_assign_with_nothing_new_needs_no_reducers`.

**Interfaces:**
- Consumes: Task 1 `start_positions`, `to_meta`, `START_NEIGHBOURS`; Task 2 `GalaxyModel`; `clusterlib.procrustes_align`.
- Produces: `assign(X, ids, hashes, model, embeddings_sha256, run_id, n_neighbors=N_NEIGHBORS, layouter=None) -> (GalaxyModel, report)`. The report gains `"layout": "cold" | "warm"` and `"layout_seconds"`. `meta["layout"]` is:
  - **cold:** `to_meta(run_id, True)`. This happens when the model's `meta.get("layout", {}).get("method") != "tsne"`, or fewer than `START_NEIGHBOURS + 1` current ids are in `model.ids`.
  - **warm:** `to_meta(model.meta["layout"]["lineage"], False)`.

The algorithm is the same for 2D (`xy2`) and 3D (`xyz3`):
1. Compute the cluster labels as today.
2. **Cold:** `pos = layouter.cold(X, d)`. **Warm:** `init = start_positions(X, ids, model.ids, model.<pos>)`, then `pos = layouter.warm(X, init, d)`.
3. `pos = procrustes_align(pos, model.<pos>, shared_new, shared_old)` on the ids in both, when there are at least d + 1 of them. Keep float32.

All creators are re-laid out; unchanged creators no longer keep coordinates byte-for-byte.

- [ ] **Step 1: Write the failing tests** in `tests/test_cluster_assign.py`.
  - `test_first_switch_from_umap_model_is_cold`: a model whose meta has `"umap"` and no `"layout"` gives `report["layout"] == "cold"`, `meta["layout"] == to_meta(run_id, True)`, and the layouter's `warm` is never called. Labels, `cluster_keys` and the registry are unchanged for unchanged creators.
  - `test_tsne_model_refits_warm_from_previous_positions`: a model with t-SNE `layout` meta (lineage "L0") makes the layouter see `warm` with `init` rows equal to the previous positions for known ids. `meta["layout"] == to_meta("L0", False)`.
  - `test_new_creator_starts_near_its_neighbours`: a new id's `init` row equals `start_positions` for it. Assert via the recording layouter.
  - `test_removed_creator_dropped_from_layout`: an id missing from `ids` is absent from `out.ids`, and the shapes match `len(ids)`.
  - `test_warm_result_aligned_to_previous`: a layouter double whose `warm` returns `init` rotated 90° and scaled ×3 comes out within 1e-4 of `init`.
  - `test_too_few_shared_falls_back_to_cold` (Review Focus 4): a t-SNE model sharing only 5 ids gives `report["layout"] == "cold"` and a new lineage `run_id`.
- [ ] **Step 2:** Run `uv run pytest tests/test_cluster_assign.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement it in `assign`.
- [ ] **Step 4:** Run `uv run pytest tests/test_cluster_assign.py tests/test_cluster_fit.py tests/test_layout.py -v && uv run ruff check pipeline tests`. Expected: PASS, ruff clean.
- [ ] **Step 5: Commit and push:** `feat: weekly assign refits the t-SNE layout warm (cold on first switch)`.

### Task 4: Layout lineage in the build, movement check, review hold and gate

**Files:**
- Modify: `pipeline/build_artifacts.py`: the manifest gains `"layout": model.meta.get("layout")` (`None` for old models).
- Create: `pipeline/layout_check.py`
- Modify: `pipeline/gate.py`:
  - `GateConfig.layout_move_p95_max: float`;
  - `check(report, previous, cfg, layout=None)` appends `_layout(layout, previous, cfg)`;
  - `main` computes `layout = layout_check.status(build_dir, live_dir, approvals)`, where `live_dir = data_dir/"artifacts"/"galaxy"/previous["version"]` when `previous` is set (else `None`), and approvals is `data_dir/"layout_approvals.json"`;
  - update the docstring.
- Modify: `eval/gate.yaml` (add `layout_move_p95_max: 0.03` with a comment citing the spike's 0.7%), `Makefile` (an `approve-layout` target).
- Create: `tests/test_layout_check.py`. Modify: `tests/test_gate.py`, `tests/test_build_artifacts.py`.

**Interfaces:**
- Consumes: Task 2/3 `meta["layout"]`; `clusterlib.procrustes_align`; `publish.newest_build`.
- Produces:
  - `movement(new_ids, new_pos, old_ids, old_pos) -> dict | None`:
    - returns `{"shared": int, "median": float, "p95": float, "max": float}`;
    - each value is the per-creator move after aligning new onto old on shared ids, divided by `np.ptp(old_pos[shared], 0).max()`;
    - returns `None` when shared < dim + 1.
  - `load_build_layout(build_dir) -> tuple[list[str], np.ndarray, np.ndarray, dict | None]`: ids, xy2, xyz3 and `manifest.get("layout")`, read from `nodes.json` + `manifest.json`.
  - `status(build_dir, live_dir: Path | None, approvals: Path) -> dict` returns these keys:
    - `lineage` and `live_lineage`;
    - `live_version` and `live_missing: bool`;
    - `approved: bool`: whether `lineage` is in approvals;
    - `move2d` and `move3d`, filled only when the lineages match and both are non-None.
  - `approve(build_dir, approvals: Path, live_dir: Path | None) -> str | None`:
    - writes `{"approved": [{"lineage","version","at"}]}` (appends) and returns the lineage;
    - returns `None`, writing nothing, when the build has no lineage or its lineage equals the live lineage.
  - CLI: `python -m pipeline.layout_check approve [--version V]` (default: the newest build; the live build comes from `gate.previous_publish`). Also `python -m pipeline.layout_check compare OLD_BUILD NEW_BUILD`, which prints `movement` for 2D and 3D as JSON.
  - Makefile: `approve-layout: ## after previewing a new (cold) layout: approve it and re-run the gate (VERSION=v optional)` runs `$(PY) pipeline.layout_check approve $(if $(VERSION),--version $(VERSION)) && $(PY) pipeline.gate $(if $(VERSION),--version $(VERSION))`.

The gate rule `_layout(layout, previous, cfg)` gives the check `name="layout"`:

| Case | Result | Reason |
|---|---|---|
| `previous is None` | pass | "no previous publish to compare with" |
| `layout["live_missing"]` | **fail** | "live build `<v>` is not in data/artifacts/galaxy; can't measure how far the map moved" |
| `lineage != live_lineage` and `approved` | pass | "new layout `<lineage>`, approved by the owner" |
| `lineage != live_lineage` and not `approved` | **fail** | "new layout `<lineage>` is waiting for owner review: preview it, then run `make approve-layout`" |
| same lineage, `move2d is None` | **fail** | "too few shared creators with the live build to measure movement" |
| same lineage, `move2d["p95"] <= cfg.layout_move_p95_max` | pass | movement figure |
| otherwise | **fail** | 95th percentile figure, plus "the map moved more than allowed" |

Every reason includes `p95` as a percentage when known. When `layout` is `None` (called without it), the check passes with "skipped (no layout info)", which keeps old callers working.

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_layout_check.py`:
    - `test_movement_zero_for_rotated_scaled_copy`;
    - `test_movement_share_of_width`: one point moved by 0.1 × width gives max ≈ 0.1;
    - `test_movement_none_when_too_few_shared` (Review Focus 2);
    - `test_status_same_lineage_measures`;
    - `test_status_new_lineage_unapproved`;
    - `test_status_live_missing` (Review Focus 1): `live_dir` doesn't exist gives `live_missing` True;
    - `test_approve_appends_and_status_sees_it`;
    - `test_approve_noop_for_live_or_missing_lineage` (Review Focus 5).

    Builds are tiny `manifest.json` + `nodes.json` written by a test helper in `tmp_path`. `nodes.json` is columnar `{id, x2, y2, x3, y3, z3}`, matching build_artifacts.
  - `tests/test_gate.py`: one test per row of the table above, plus `test_gate_config_requires_layout_move_p95_max`. Every config in the file gains `layout_move_p95_max`.
  - `tests/test_build_artifacts.py`: `test_manifest_records_layout`. A model with `meta["layout"]` puts it in the manifest; a model without one gets `None`.
- [ ] **Step 2:** Run `uv run pytest tests/test_layout_check.py tests/test_gate.py tests/test_build_artifacts.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement the files listed above. `layout_check` imports only numpy, scipy (via clusterlib) and stdlib; the CLI imports `gate`/`tracking` lazily.
- [ ] **Step 4:** Run `make test` (pytest + ruff + worker + web). Expected: all green.
- [ ] **Step 5: Commit and push.** Split it into two commits:
  - `feat: build manifest records layout lineage`;
  - `feat: gate layout check (movement vs live, owner review hold) + make approve-layout`.

### Task 5: Docs, first local switch, warm measurement, owner checkpoint

**Files:**
- Modify:
  - `README.md`, `docs/NOTES.md`, `docs/IMPLEMENTATION_PROMPT.md`: describe UMAP → t-SNE; the weekly warm refit; the review hold and `make approve-layout`; the stability gate. NOTES gets the spike numbers from the spec.
  - `docs/DEPLOY.md`: add a "New layout review" runbook. After a `make recluster` or the first switch, the Sunday job fails at the gate until you preview and run `make approve-layout`.
  - `pipeline/run.py`: comment "numba/umap" → "numba".
  - `docs/TO_DELETE.md`: add the leftover `umap*.pkl` in `data/model/galaxy.prev/` (about 240 MB, safe once the first t-SNE model is live), plus any superseded builds this task makes.
  - `pipeline/layout.py`: `WARM_ITERS[3]`, only if Step 4 says so.

- [ ] **Step 1:** Update the docs. Grep `-i umap` across `pipeline tests README.md docs/*.md Makefile pyproject.toml`; the only hits left are historical notes in NOTES and the spec and plan files.
- [ ] **Step 2: First switch (cold), locally.** Run `uv run python -m pipeline.run --force > <workspace>/run1.log 2>&1`. Expected:
  - embed through evaluate succeed;
  - the gate FAILs only on `layout`, with "waiting for owner review", and `run` exits 1;
  - `data/runs/<id>/assign_report.json` has `"layout": "cold"`.

  Record the build version (B1) and the layout seconds.
- [ ] **Step 3: Warm refit, locally.** Run `uv run python -m pipeline.run --force` again; it makes build B2 with `"layout": "warm"` and the same lineage as B1. Run `uv run python -m pipeline.layout_check compare <B1 dir> <B2 dir>`.

  This is a warm refit with no new creators, so expect 2D p95 well under 0.03. Record the 2D and 3D numbers and the seconds in the ledger.
- [ ] **Step 4:** If 3D p95 > 0.03, or 3D takes more than 5 minutes, adjust `WARM_ITERS[3]` (try 150 or 500), re-run Steps 3–4 and commit the change. Otherwise keep 250.
- [ ] **Step 5:** Run `make web-build && make stage`. Expected: exit 0. The controller then starts `make preview` (background) for the owner.
- [ ] **Step 6: Commit and push** the docs (and any `WARM_ITERS` change): `docs: t-SNE layout, weekly warm refit, review hold`.
- [ ] **Step 7: 🛑 Checkpoint (owner).** Show the preview at http://localhost:8080/galaxy/ in 2D and 3D, the B1/B2 numbers, and the gate output. The owner judges the look, including dot size and opacity. Any tuning becomes an extra commit, re-staged and re-previewed.

  **On the owner's go, and only then:**
  1. `make approve-layout VERSION=<B2>`; the gate PASSES.
  2. `make publish`. Publish sets the champion itself.
  3. Confirm the live manifest reports B2.
  4. Open the PR to `main`.
