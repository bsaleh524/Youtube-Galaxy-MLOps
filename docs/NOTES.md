# Notes: verified facts and decisions

Every external fact the build relies on is listed here with its source and the date it was checked. Free-tier numbers and model IDs change, so re-check anything older than a few months before relying on it.

## Verified external facts

| Fact | Value | Source | Checked |
|---|---|---|---|
| Workers test setup | `vitest@^4.1` + `@cloudflare/vitest-plugin` (installed 1.8.2) via `cloudflareTest()` in `vitest.config.ts`; tests import `exports`/`env` from `cloudflare:workers`. Wrangler 4.162.0. npm needs `install-scripts approve esbuild workerd` (recorded in `worker/package.json` `allowScripts`). | https://developers.cloudflare.com/workers/testing/vitest-integration/write-your-first-test/ | 2026-11-15 |
| Airflow version | **3.4.0** (latest on PyPI, released 2026-11-06; supports Python 3.11–3.14) | https://pypi.org/project/apache-airflow/ | 2026-11-15 |
| Airflow install | `pip install "apache-airflow==${V}" --constraint https://raw.githubusercontent.com/apache/airflow/constraints-${V}/constraints-${PY}.txt` (we use `uv pip install` into `.venv-airflow`) | https://airflow.apache.org/docs/apache-airflow/stable/start.html | 2026-11-15 |
| `airflow standalone` | Runs API server, scheduler, DAG processor, triggerer on SQLite; dev only. Admin password saved in `$AIRFLOW_HOME/simple_auth_manager_passwords.json.generated`. Launches components as `airflow` subprocesses from PATH, so the venv's bin must be on PATH (found by testing). | https://airflow.apache.org/docs/apache-airflow/stable/start.html | 2026-11-15 |
| Airflow 3 DAG imports | `from airflow.sdk import dag, task` (not 2.x `airflow.decorators`) | https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/taskflow.html | 2026-11-15 |
| Workers Free limits | CPU **10 ms**/request; **100,000** requests/day (reset 00:00 UTC); script 64 MiB uncompressed (no compressed limit); memory **128 MB**/isolate; 50 subrequests/request; startup 1 s | https://developers.cloudflare.com/workers/platform/limits/ | 2026-11-15 |
| Workers static assets | 20,000 files per version; **25 MiB** per file. Docs don't say whether asset reads via the binding count toward request limits. | https://developers.cloudflare.com/workers/platform/limits/ | 2026-11-15 |
| Assets binding | wrangler `assets: {directory, binding: "ASSETS", run_worker_first: true}`; code reads `env.ASSETS.fetch("https://assets.local/<path>")` (only the pathname matters) | https://developers.cloudflare.com/workers/static-assets/binding/ | 2026-11-15 |
| KV (free) | 100,000 reads/day; 1,000 writes/day; max value **25 MiB**; 1 GB storage | https://developers.cloudflare.com/kv/platform/limits/ | 2026-11-15 |
| R2 | Not evaluated further: the pricing page doesn't say whether a payment method is needed, and static assets already fit | https://developers.cloudflare.com/r2/pricing/ | 2026-11-15 |
| bge-small on Workers AI | `@cf/baai/bge-small-en-v1.5`; input `text` (string or array); `pooling`: `mean` (default) or `cls` (recommended); cls and mean embeddings are **not compatible**; 512 tokens max per input; 384-dim output in `data[]` | https://developers.cloudflare.com/workers-ai/models/bge-small-en-v1.5/ | 2026-11-15 |
| Workers AI free quota | **10,000 Neurons/day** on Free, reset 00:00 UTC; beyond that requests fail with an error (no overage on Free) | https://developers.cloudflare.com/workers-ai/platform/pricing/ | 2026-11-15 |
| bge-small Neuron cost | 1,841 Neurons per 1M input tokens, so a ~20-token query costs ~0.04 Neurons. Embedding cost is negligible. | https://developers.cloudflare.com/workers-ai/platform/pricing/ | 2026-11-15 |
| Small LLM Neuron costs (per 1M in/out) | llama-3.1-8b-instruct-fp8-fast 4,119/34,868; mistral-7b-instruct-v0.1 10,000/17,300; granite-4.0-h-micro 1,542/10,158; llama-3.2-3b 4,625/30,475 | https://developers.cloudflare.com/workers-ai/platform/pricing/ | 2026-11-15 |
| LLM deprecations | On **2026-11-20**: `llama-3.2-1b-instruct`, `llama-3.2-3b-instruct`, `llama-3.1-8b-instruct-fp8` and 13 others are retired (HTTP 410, code 5028). Not listed: mistral-7b, granite-4.0-h-micro, bge-small. Suggested small replacements: `gemma-4-26b-a4b-it`, `qwen3.8-27b`. | https://developers.cloudflare.com/changelog/post/2026-11-05-planned-model-deprecations/ | 2026-11-15 |
| Workers AI REST | `POST https://api.cloudflare.com/client/v4/accounts/$ACCOUNT_ID/ai/run/<model>` with `Authorization: Bearer $TOKEN` | https://developers.cloudflare.com/workers-ai/models/llama-3.2-3b-instruct/ | 2026-11-15 |
| Rate Limiting binding | `ratelimits: [{name, namespace_id, simple: {limit, period}}]`; period must be 10 or 60 s; per-location, eventually consistent (a loose filter). **Free-plan availability not stated in the docs.** Verify on first deploy; fall back to an in-isolate limiter. | https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/ | 2026-11-15 |
| CPU time measurement | `wrangler tail --format json` events carry `cpuTime` and `wallTime` per request, in whole ms (verified 2026-12-28, wrangler 4.162.0; also `outcome`, `event.response.status`, and `logs[].message`). `scripts/tail_cpu.py` reads a capture. Alternatives: the dashboard "CPU Time per execution" quantile chart, or the GraphQL Analytics API (`https://api.cloudflare.com/client/v4/graphql`, dataset `workersInvocationsAdaptive`, `quantiles { cpuTimeP50 cpuTimeP99 }`). Higher quantiles can exceed the limit without errors because of rollover. | https://developers.cloudflare.com/workers/observability/metrics-and-analytics/ ; https://developers.cloudflare.com/analytics/graphql-api/tutorials/querying-workers-metrics/ | 2026-12-28 |

## Decisions

- 2026-11-15 — MLflow runs on port **5001**, because macOS AirPlay Receiver uses 5000.
- 2026-11-15 — **Index delivery: Workers static assets** (first in the preference order). `index.bin` (~8 MB) is well under the 25 MiB per-file limit, needs no KV writes or payment method, and ships atomically with each `wrangler deploy`, so the Worker and its index version can never drift apart. The Worker reads the files via the `ASSETS` binding with `run_worker_first: true` and caches the parsed typed arrays in module scope. KV, R2 and bundling were not needed.
- 2026-11-15 — **CPU measurement method:** deploy, drive load with `scripts/spike_load.sh`, then read `cpuTimeP50/P99` from GraphQL `workersInvocationsAdaptive` (plus the dashboard chart). No P95 field exists, so we report P50 and P99, and P99 is the stricter one.
- 2026-11-15 — **LLM for `ask`:** decided later (Plan 7). The llama-3.2 small models are retired on 2026-11-20. Current small candidates still listed: `@cf/meta/llama-3.1-8b-instruct-fp8-fast` (status to confirm in the catalog), `@cf/ibm-granite/granite-4.0-h-micro` (cheapest), `@cf/mistral/mistral-7b-instruct-v0.1`. Rough budget at ~2K input + 400 output tokens: granite ≈ 7 Neurons/answer (~1,400/day); llama-8b-fast ≈ 22 Neurons (~450/day); mistral ≈ 27 Neurons (~370/day). Re-verify all of this in Plan 7.
- 2026-11-15 — **Local benchmark (Node 24 on the dev Mac, NOT the Workers runtime)** on the 20,800×384 synthetic index with 120 clusters (`npm run bench` in `worker/`): two-stage search mean **1.04 ms**, p99 **1.23 ms**; brute force mean 8.04 ms, p99 22.9 ms. Two-stage is ~7.8× faster. Brute force alone would use most or all of the 10 ms free-plan CPU budget. Deployed numbers come at Checkpoint 1.

## Checkpoint 1 measurements (2026-11-17, deployed free-plan Worker, synthetic 20,800×384 index, 120 clusters)

- **Deploy:** `https://galaxy-chat.galaxy-worker.workers.dev`, index served from static assets. A brand-new workers.dev subdomain failed TLS handshakes for ~2 minutes after the first deploy (certificate provisioning), then worked.
- **Embedding parity** (`pipeline.parity_check`, 20 passages + 10 prefixed queries): `pooling=cls` min **1.00000**, mean 1.00000 → PASS. Control `pooling=mean`: min 0.88974, mean 0.92884 → FAIL. CLS is mandatory.
- **End-to-end `/spike/embed-search`** (Workers AI embed + two-stage): works; probed 8 clusters / 1,522 candidates.
- **Server CPU per request** (GraphQL `workersInvocationsAdaptive`, `scripts/worker_cpu.py`; needs token permission Account Analytics: Read). 0 errors in ~1,200 requests.

| Window (UTC) | Requests | CPU p50 | p90 | p99 | p99.9 |
|---|---|---|---|---|---|
| 01:28 (run 1, first minute) | 289 | 2.26 ms | 9.86 | 35.95 | 52.03 |
| 01:45 (run 2, first minute) | 199 | 4.36 | 24.11 | 49.65 | 55.32 |
| 01:46 (run 2, warm) | 415 | 1.80 | 5.07 | 18.43 | 27.88 |
| 01:47 (run 2, warm, partial) | 88 | 1.76 | 3.34 | 12.14 | 12.14 |

  Median fits easily (edge ≈ 1.7× the local Node benchmark). The tail shrinks as isolates warm (index load + unoptimised JIT on first requests), but even warm p99 is 12–18 ms, above the 10 ms budget. Client latency p50 ~118 ms (network-dominated).

### Option 1 (allocation-free top-k, unrolled dot product), redeployed 2026-11-17 02:42 UTC

Local mean 0.64 → 0.58 ms. Deployed, 900 requests, 0 errors:

| Window (UTC) | Requests | CPU p50 | p90 | p99 | p99.9 |
|---|---|---|---|---|---|
| 02:42 (first requests after deploy) | 11 | 29.74 ms | 46.97 | 49.98 | 49.98 |
| 02:43 | 391 | 2.23 | 5.15 | 25.27 | 32.67 |
| 02:44 | 426 | 1.94 | 4.90 | 47.41 | 76.65 |
| 02:45 (partial) | 88 | 2.50 | 14.30 | 28.96 | 28.96 |

**Conclusion:** the tail is not GC in the search loop. Requests landing on a fresh isolate cost ~30–50 ms CPU,
which is the cold load of the ~19 MB index from static assets (fetch + arrayBuffer). Cloudflare keeps
starting new isolates during a run, so ~1–2% of requests pay it and set p99. Warm search is ~2 ms.
Fixes must target cold-load CPU (smaller index/meta, or moving the load out of the request path), not search.

### Option A: index bundled as Data modules and warmed at startup (2026-11-17)

Version c007311c. The index is bundled into the script (11.1 MB, 7.8 MB gzipped, under the 64 MiB limit), parsed at global scope, and warmed with 20 searches. The deploy passed the 1 s startup limit. Same `spike_load.sh` run as before: 900 requests, 04:05:48–04:08:03 UTC, 0 errors.

| Minute (UTC) | Requests | p50 | p90 | p99 | p99.9 |
|---|---|---|---|---|---|
| 04:05 (cold) | 36 | 2.06 ms | 3.74 ms | 4.41 ms | 4.41 ms |
| 04:06 | 404 | 2.13 ms | 3.38 ms | 14.1 ms | 30.3 ms |
| 04:07 | 438 | 1.89 ms | 3.35 ms | 22.6 ms | 32.8 ms |
| 04:08 | 24 | 2.23 ms | 13.1 ms | 29.1 ms | 29.1 ms |

The cold first minute went from p50 29.7 ms to 2.06 ms, and p90 is lower in every minute. The p99 is still over 10 ms (14–29 ms). Wall time about equals CPU time on those requests, so they are spending the time on CPU, not waiting on I/O. The cause is not known yet. The two candidates are startup CPU being billed to an isolate's first request, and GC pauses. The next step is to tag each request with its per-isolate request number and read per-request CPU from Workers Logs.

### Checkpoint 1 decision (2026-11-17)

**GO.** The owner chose to defer the p99 tail to a polish step: [issue #1](https://github.com/bsaleh524/Youtube-Galaxy-MLOps/issues/1). The reasons:
- p50/p90 are well under budget.
- All ~3,000 spike requests succeeded.
- The synthetic index will be replaced anyway.

Remeasure once the real index is deployed (Plan 4), and escalate if CPU-limit errors appear.

Final Checkpoint 1 results:
- Index delivery: bundled Data modules.
- Embedding parity: PASS (CLS pooling).
- CPU: p50 ~2 ms, p90 ~3.5 ms, p99 open (issue #1).
- LLM choice: deferred to Plan 7.

### Records are wiki pages, not channels (owner note, 2026-11-17)
Some Fandom pages cover several channels by the same creator (e.g. anything4views and Cold Ones). Each page stays one record (`fandom_{pageid}`), with the first channel link in `youtube_url`. Channels sharing a page are related, which is fine for clustering. Possible polish: keep every channel link ([issue #2](https://github.com/bsaleh524/Youtube-Galaxy-MLOps/issues/2)).

## Plan 2

### Task 1: seed snapshot (2026-11-17)
`uv run python -m pipeline.seed` took 1.7 s.
- **Snapshot:** `data/raw/snapshots/20261118-041529/`, 20,807 records. sha256 of `creators.json`: `19e7a79c1ecddfe934f13ee6c332126d14cf8bd862d8956919c91e9e292583f2`.
- **Source JSON:** 0 duplicate ids, 0 malformed ids. All records have the six schema keys. 46 have `youtube_url: null`, which is allowed.
- **Seed names** (`data/seed/seed_cluster_names.json`): every snapshot id has a name, with no ids on either side missing from the other. 120 distinct names.
- **Same-title pair:** `TARGET` (`fandom_449281`, "Mobile Gaming (Clash/Brawl)") and `Target` (`fandom_372805`, "Government & Public Services") stay separate records with separate names.

### Task 2 step 1: Fandom robots.txt and terms (2026-11-17) — 🛑 flagged to owner
- **Live site:** `youtube.fandom.com/robots.txt` and `www.fandom.com/terms-of-use` now return a Cloudflare bot challenge or a 403/402 to non-browser clients. `api.php` still answers 200 JSON to the generic UA. Tested with one `siteinfo` call and one `prop=info` call for pageids 449281|372805.
- **robots.txt**, read from the Wayback copy of 2026-08-11 (`web.archive.org/web/20260811004727/https://youtube.fandom.com/robots.txt`):
  - `User-agent: *` has `Allow: /api.php?action=` and `Disallow: /wiki/Special:` (plus `User:`, `Template:` and `Help:` pages).
  - GPTBot, CCBot, SemrushBot, serpstatbot and ImagesiftBot are fully disallowed.
- **Terms of Use**, read from the Wayback copy of 2026-11-15 (`web.archive.org/web/20261115004908/https://www.fandom.com/terms-of-use`). Quoted:
  - "not use any robot, spider, scraper or other automated means to access the Services for any purpose without our express written permission";
  - "Use any robot, spider, site search and/or retrieval application, or other device to scrape, extract, retrieve or index any portion of the content";
  - "Without our express, prior written consent, use or copy the content for the development of any software program, including, but not limited to, training a machine learning or artificial intelligence (AI) system".

  The content clause opens with "Except as expressly permitted by the Company (for example with respect to the use of text content … as set forth at our licensing page)". That points to the CC BY-SA licence on wiki text. The automated-access clause has no such exception.
- **Conclusion:** robots.txt allows API access. The Terms forbid automated access without written permission. The scraper (Tasks 2–3) is on hold until the owner decides.

### Data source decision (2026-11-18)
- **Fandom dump:** `https://s3.amazonaws.com/wikia_xml_dumps/y/yo/youtube_pages_current.xml.7z`, 66.6 MB, Last-Modified 2025-10-27, storage class `DEEP_ARCHIVE`. A GET returns `InvalidObjectState`, so it can't be downloaded, and it is older than the seed (2025-12-13).
- **Owner decision:**
  - no scraper (Plan 2 Tasks 2–3 dropped);
  - run frozen on the seed snapshot;
  - the owner has asked Fandom for a fresh dump;
  - build a dump importer once one exists ([issue #4](https://github.com/bsaleh524/Youtube-Galaxy-MLOps/issues/4)).

### Task 4: embedding (2026-11-18)
`uv run python -m pipeline.embed`, on Apple MPS, with `BAAI/bge-small-en-v1.5` (normalised, CLS, no prefix for passages).
- **First run:** encoded 20,807 creators in 172 s (121/s), 3 min 8 s wall time including model load.
- **Second run with nothing changed:** encoded 0, reused 20,807, 8.6 s wall time (mostly loading torch).
- **Truncation at 2,000 chars:** 5,319 texts (26%) were cut, on word boundaries.
- **Token counts** (bge tokenizer, 1,000-text sample): p50 280, p90 462, max 540. 0.8% of texts are over 512 tokens and lose their last few tokens to the model's own cutoff, which is acceptable.
- **Files:** `embeddings.npy` 32.0 MB (20,807 × 384 float32), `rows.json` 1.8 MB.
- **Checks:**
  - every vector has norm 1 ± 2e-7;
  - TARGET vs Target cosine is 0.727, so they are separate rows with different texts;
  - Markiplier's nearest neighbours are Ethan Nestor, LS Mark, ImMarksman and Jacksepticeye;
  - MrBeast's nearest neighbours include Karl, MrBeast Memes and MrBeast Burger.

### Task 5: cluster helpers (2026-11-18)
scikit-learn 1.9.0 and scipy 1.17.1 are now also in the `ci` group (no torch), so CI tests the helpers. Preview on the real 20,807 × 384 embeddings, run on the M-series CPU:
- **Exact top-10 neighbours:** 4.9 s.
- **KMeans k=120** (`n_init=10`, seed 42): 23.7 s. Cluster sizes: min 16, median 157.5, max 448, 0 empty, 1 under 20.
- **Silhouette** (cosine, 10K sample): **0.014**, computed in 0.9 s. That is below the spec's "typical 0.03–0.10" for text. It's a preview only: Task 10 compares k = 60/120/200 and Checkpoint 2 explains the number.

### Task 6: cluster fit mode (2026-11-18)
- **Versions:** umap-learn 0.5.12, numba 0.67.0, pynndescent 0.6.0.
- **Determinism fix:** KMeans on float32 input gave different labels on repeated runs in the same process with the same seed. The likely cause is sklearn's OpenMP reductions running in a different order; 8 threads were in use. Fitting on float64 gave identical labels over 3 repeats and took 6.6 s instead of 25 s. `clusterlib.fit_kmeans` now casts to float64. Two separate `pipeline.cluster --mode fit --k 120` runs then gave byte-identical labels, centroids, 2D/3D layouts and neighbours.
- **Real fit, k=120:** 20,807 creators, about 47 s of compute plus about 25 s of start-up and loading. Stages: kmeans 8.1 s, UMAP 2D 20.2 s, UMAP 3D 11.1 s, neighbours 5.1 s, silhouette 0.8 s.
  - Silhouette 0.0120.
  - Sizes: min 43, median 173, max 440, 0 empty, 0 under 20.
- **Model size:** about 240 MB per saved model. `umap2d.pkl` is 125 MB and `umap3d.pkl` 113 MB, because UMAP keeps its training data and neighbour index for `.transform`. `layout.npz` is 7.4 MB and centroids 184 KB. With `galaxy.prev` kept, that is about 0.5 GB on disk. This affects backup sizing (issue #3). Task 10's comparison runs should not pickle reducers.

## 2026-11-18 — Task 7: cluster assign mode

- `python -m pipeline.cluster` now defaults to `--mode assign` (weekly). Unchanged creators (same id and text hash) keep cluster and coordinates byte-for-byte; new/edited ones go to the nearest centroid and are placed with the saved UMAP reducers; removed ones are dropped. Neighbours and centroids (unit mean of members; an emptied cluster keeps its old centroid) are recomputed. Keys/names/colours untouched.
- Text hashes live in `layout.npz` (not a parquet, as the plan first said). A new `from_fit` column marks rows placed by the last fit; `drift_share` = share of rows *not* from the fit, so it is cumulative since the fit and handles removals. Over 0.15 it logs "re-cluster recommended" and still succeeds.
- Real-data smoke (scratch, not saved): fit k=120 on 20,757, then assign with 50 new, 20 re-hashed, 10 removed → 12.6 s; 20,727 unchanged rows byte-identical; all 20 re-hashed (same vectors) kept their cluster and moved ~0.54 units on a ~10-unit layout (UMAP `transform` vs `fit_transform` jitter, expected).
- A model saved with `--no-save` (no reducers) can't place new creators; assign then fails with a clear message, unless nothing is new.

## 2026-11-18 — Decision: keep creators that vanish from the wiki

Owner decision. When a fresh dump no longer contains a page we already have, the importer (issue #4) carries the record forward with its last known text and `missing_from_wiki_since: <date>`, and the site marks it "no longer on the wiki" (the CC BY-SA source link would be dead). A manual list `data/removed_ids.txt` drops pages deleted for good reason (spam, duplicates). Embed and cluster need no change: they process whatever the snapshot holds. Also confirmed: edited creators moving a little on re-placement is fine; unchanged creators keep their exact spot so the map doesn't shuffle weekly.

## 2026-11-18 — Task 8: cluster keys, names, colours

- **Registry location:** `data/model/galaxy/registry.json`, saved atomically *with* the model (not `data/cluster_registry.json` as the plan first said), so keys, names and colours can never disagree with the centroids they belong to, and `galaxy.prev/` carries its own registry for carry-over. Shape: `{"next_key": N, "clusters": {key: {name, colour, source, active, size, keywords}}}`. Retired keys stay in it (`active: false`), so keys are never reused and their colours are never handed to a new cluster.
- **Owner names:** `data/cluster_names.json` (`{"c007": "Minecraft PvP Servers"}`) always wins. Build (Task 9) should also overlay it so renames show without a re-fit.
- **Placeholder keywords:** plain cluster-level TF-IDF picked rare proper nouns ("vaultboy · bassnectar · damyard" for a music cluster). Replaced with member-level lift: score = p_c·log(p_c/p) on the share of members whose text contains the word, requiring ≥3 members, dropping words in >50% of all texts plus a short wiki-boilerplate list (born, age, note, zones…). Same cluster now reads "music · songs · artists".
- **First live fit (run `20261118-fit-k120`, k=120):** 71 clusters named from the seed, 49 placeholders, 0 duplicate names. One-to-one Jaccard of the seed match: min 0.00, median 0.257, max 0.804; 49 below 0.2. Histogram (bins 0/.05/.1/.15/.2/.25/.3/.4/.5/.6/.9): 23, 14, 9, 3, 9, 9, 17, 16, 10, 10. Lowest accepted matches (0.20–0.23) still look right (e.g. "Spongebob Parodies & YTPs" ↔ spongebob, squarepants, poop). Some placeholders show embedding quirks worth discussing at Checkpoint 2, e.g. a cluster of creators sharing the first name Alex ("alex · alexander · alexandra").
- **Colours:** 120 at OKLab min pairwise distance 0.040 (60 → 0.057, 200 → 0.030). With 120 clusters some pairs are close; they rarely sit next to each other on the map, but say so at Checkpoint 2.
- An assign run on the fresh model: 20,807 unchanged, layout, keys and registry byte-identical, 5.1 s. The model re-saved by assign is 233 MB vs 245 MB for the fitted one (pickle of a loaded UMAP is smaller), but `transform` output is identical.

## 2026-11-18 — Decisions: name-leak deferred, naming stays manual

- Cluster `c071` is grouped by first name (77 of 83 creators are "Alex*"), because the wiki's bio opening ("Real Name (born …), better known online as …") is a big share of the ~512 tokens the embedding model reads. Only `c071` clearly, `c060` partly. Owner: keep the clustering as is for now; fix later by stripping the opening before embedding — [issue #5](https://github.com/bsaleh524/Youtube-Galaxy-MLOps/issues/5).
- Naming stays manual (naming packs → paste into Gemini → `data/cluster_names.json`). Automatic suggestions via free Workers AI are a later feature — [issue #6](https://github.com/bsaleh524/Youtube-Galaxy-MLOps/issues/6).

## 2026-11-18 — Task 9: artifact build

- `python -m pipeline.build_artifacts` → `data/artifacts/galaxy/<version>/` in ~12 s. Refuses to build if the model's embeddings sha or ids don't match the current embeddings. Written to a hidden tmp dir and renamed; never overwrites an existing version. Owner names (`data/cluster_names.json`) are overlaid at build time. `manifest.json` carries a CC BY-SA attribution block (license version not stated; check the wiki footer before the site ships).
- First real build `20261118-155920-c390a7b8` (k=120, 20,807 creators):

  | file | raw | gzip |
  |---|---|---|
  | nodes.json | 1.38 MB | 0.49 MB |
  | neighbors.json | 3.69 MB | 0.80 MB |
  | clusters.json | 0.02 MB | 0.01 MB |
  | details/ (120 files) | ~16.4 MB | ~4.8 MB |
  | **site total** | **21.49 MB** | **6.09 MB** |
  | worker/index.bin | 8.07 MB | 6.20 MB |
  | worker/meta.bin | 11.50 MB | 3.36 MB |
  | worker/centroids.bin | 0.18 MB | 0.17 MB |
  | **worker total** | **19.76 MB** | **9.73 MB** |

  The Worker bundle is just under the 20 MB warning line; `wrangler deploy --dry-run` reports 19,309 KiB / gzip 9,421 KiB. It is ~2× the spike's synthetic meta because real snippets are 400 chars. If the CPU tail (issue #1) needs it, shortening snippets is the cheapest lever.
- Cross-check: copied the build's `worker/*` into `worker/assets/` (gitignored; spike assets backed up to the scratchpad). `wrangler dev` loaded it and `validateLoaded` passed (`/health` → `index_version: 20261118-155920-c390a7b8`). Real queries via Workers AI embeddings: "minecraft survival multiplayer server" → Miner Mends, MindCrack, Minecraft…; "makeup and beauty tutorials" → MakeupD0LL, Simply Nailogical…; "spongebob youtube poop" → SpongeDivers Music, SPONGE, HourofPoop…. Worker vitest 22/22 and typecheck pass with these assets.

## 2026-11-18 — Task 10: cluster-count comparison

- `python -m pipeline.compare_k` skips the UMAP layout (irrelevant to clustering; saves ~30 s per k) and never touches the live model. Run `compare-k-20261118`, 45 s total; re-running k=60 gave identical numbers. k=120 matches the live fit exactly (silhouette 0.0120, 71 seed-named).

  | k | silhouette | sizes min/median/max | under 20 | seed-named | unnamed | fit s |
  |---|---|---|---|---|---|---|
  | 60 | 0.0130 | 132 / 301.5 / 743 | 0 | 45 | 15 | 11.5 |
  | 120 | 0.0120 | 43 / 173 / 440 | 0 | 71 | 49 | 12.8 |
  | 200 | 0.0146 | 14 / 102 / 337 | 3 | 73 | 127 | 15.4 |

- Silhouette is flat across k (0.012–0.015), so it can't pick k here. What changes is granularity and naming work: k=60 merges things (its "Ice Hockey (NHL)" cluster holds NBA and MLB teams too); k=200 splits further but adds more first-name clusters ("nathan · nate · nicholas", a 14-creator "Momo" cluster; issue #5) and 127 clusters to name by hand.

## 2026-11-18 — Decision: k=120; goal is many niche clusters

Owner picked k=120 for now. The goal is many *niche* clusters that each make sense; the first-name clusters (issue #5) are what currently block going higher. Re-run `make compare-k KS=120,200,300` after fixing #5.

## 2026-11-18 — Task 11: make targets and end-to-end run

- New targets: `seed`, `embed`, `cluster` (assign), `recluster` (fit; `K=`), `compare-k` (`KS=`), `build`, `pipeline` (`FORCE=1`). Bare `make` prints help (`.DEFAULT_GOAL := help`) so it can never run a pipeline step by accident; it used to default to `seed`.
- `pipeline.run` skips everything when the latest build's `manifest.json` `inputs` (snapshot sha256, sha256 of `data/cluster_names.json`, model `fit_run_id`) match the current ones. So renaming a cluster or a re-fit triggers a rebuild even with the same snapshot.
- Fresh run from scratch (old `data/model` and `data/embeddings` moved to `data/_before_plan2_run/`, not deleted): `make seed` 2 s, `make embed` 171 s (MPS), `make recluster K=120` 58 s, `make build` 11 s. Same embeddings sha (`c390a7b8`), silhouette 0.0120, 71 seed / 49 placeholder names. The new build `20261118-171817-c390a7b8` is byte-identical to the earlier `20261118-155920-c390a7b8` in nodes, clusters, neighbours, details and all Worker binaries.
- `make pipeline FORCE=1`: embed 6.3 s, cluster 10.9 s, build 4.9 s (23 s wall). `make pipeline` again with no changes: "nothing changed", 1 s.

## 2026-11-19 — Checkpoint 2

- Report: `docs/CHECKPOINT_2.md`. Files safe to delete are tracked in `docs/TO_DELETE.md` (owner deletes; Claude only lists).
- **Baseline for Plan 5's gate:** k=120 fit run `20261118-171713`, silhouette **0.0120** (cosine, 10K sample, seed 42). Chosen model = the fresh Task 11 fit; build `20261118-171847-c390a7b8`.
- Sanity checks (15 creators): 6 ✓, 5 ◐, 4 ✗. Neighbours are often chosen by name lookalikes (MKBHD → Brownie, BigB; Kurzgesagt → KuruHS…). Issue #5 renamed to "Names dominate the embeddings" and widened.

## 2026-11-19 — Checkpoint 2 answers

- **Names:** keep the 49 placeholder names (top keywords, e.g. "music · songs · artists") for now. No owner names yet; `data/cluster_names.json` stays as is. Proper naming comes with issue #5 (cleaner clusters first) and issue #6 (automatic suggestions).
- **Gemini-name threshold (0.2 Jaccard):** owner wants it stricter, but it stays at 0.2 for now; revisit with #5/#6, when the clusters change anyway.
- **Issue #5 timing:** after Plan 3 (website), before the site goes public. Plan 3 must not depend on cluster names or counts staying fixed.

## 2026-11-22 — Plan 3 Task 1: publish layout, licence

- **Licence:** `https://youtube.fandom.com/api.php?action=query&meta=siteinfo&siprop=rightsinfo` (checked 2026-11-22) → `{"url": "https://www.fandom.com/licensing", "text": "CC-BY-SA"}`. No version number. Fandom answers automated fetches of normal pages and of `fandom.com/licensing` with 402/403, so the version could not be read. The build's attribution now has `license: "CC BY-SA"` and `license_url: https://www.fandom.com/licensing`. Owner to confirm the version in a browser at Checkpoint 3a.
- `pipeline/publish.py` lays out the Hostinger tree (see Plan 3) and writes it to a `Remote`. `LocalRemote` mirrors it locally: `make web-data` (data only → `web/.devdata`, served by `make web-dev` via Vite's `publicDir` in serve mode only) and `make stage` (full tree → `data/stage/public_html`). Uploads go in order with `manifest.json` last; a failed upload stops and cleans its `.tmp`.
- Build details now carry `missing_from_wiki_since` when a record has it (none do yet; issue #4).

## 2026-11-22 — Plan 3 Task 3: map

- deck.gl `@deck.gl/core` + `@deck.gl/layers` 9.4.1 (npm, 2026-11-22). One `ScatterplotLayer` over binary attributes (Float32 positions, Uint8 RGBA colours); `OrthographicView` for 2D, `OrbitView` for 3D (starts 0.6 zoom levels further out than a flat fit, because the camera is perspective and rotated).
- Production JS after Task 3: ~782 KB raw / ~234 KB gzip across chunks (main chunk 618 KB / 174 KB).
- Visual checks use headless Chrome (SwiftShader WebGL) driven over the DevTools protocol from a scratch script; 20.8K points render in 2D and 3D.

## 2026-11-22 — Plan 3 Task 6: home page, cache rules, preview

- **`.htaccess` on Hostinger:** Hostinger runs LiteSpeed, which reads `.htaccess` ("drop-in replacement for Apache with .htaccess file support", https://www.hostinger.com/blog/?p=1201, checked 2026-11-22). Hostinger documents setting Cache-Control in `.htaccess` (https://www.hostinger.com/support/?p=649). Agency plans need `.htaccess` switched on first (https://www.hostinger.com/support/how-to-enable-htaccess-on-agency-plans/); Premium is not affected. Not found in docs: whether `mod_deflate` directives are honoured (LiteSpeed usually compresses static files itself). **Check the live headers with `curl -sI` after the first publish.**
- `web/public/.htaccess` (copied into `dist` by Vite, including the dot-file): a year's `immutable` cache for js/css/json/images, then `no-cache` for `index.html` and `manifest.json` (later section wins), DEFLATE for text types, no directory listings. It only governs `public_html/galaxy/`; the home publish never writes a root `.htaccess`.
- Home page: static `web/home/index.html` + `home.css`, no build step. `make preview` serves the staged tree at http://localhost:8080/ and prints the LAN address for a phone.

## 2026-11-22 — Plan 3 Tasks 7–8: publish, review, ready for Checkpoint 3a

- `make publish-dry` / `make publish` / `make rollback VERSION=…`; runbook in `docs/DEPLOY.md`. Hostinger SFTP uses port 65002; SSH/SFTP must be switched on in hPanel first (https://www.hostinger.com/support/5972689-how-to-connect-by-sftp/, checked 2026-11-22).
- Publish order: galaxy data → assets → `.htaccess` → `index.html` → `manifest.json` → live check → home page → prune. Pruning keeps the 3 newest versions plus the one that was live before the publish, and only runs after the live check passes.
- Whole-branch review (fresh reviewer): no critical issues; six fixes made test-first (pruning after a rollback, home.css always uploaded, home page only after the map is live, garbled hash links, stale search Enter, http(s)-only wiki links). Deferred minors are listed in the Checkpoint 3a report.
- Current build `20261122-160428-c390a7b8`: upload 22 MB (6.2 MB gzip); first page load ≈ 0.75 MB gzip (JS 0.24 MB + nodes 0.49 MB), similar-creator lists 0.8 MB load after the map appears.

## 2026-11-23 — Licence version, test isolation

- **Licence confirmed by the owner** from https://www.fandom.com/licensing: "the text on Fandom communities … is licensed under the Creative Commons Attribution-Share Alike License 3.0 (Unported) (CC BY-SA)". Attribution is now `CC BY-SA 3.0` → https://creativecommons.org/licenses/by-sa/3.0/. Build `20261123-022138-c390a7b8`.
- **Bug found and fixed:** tests read the developer's real `.env` (blank env values fall back to the file), so one publish test reached the SFTP connect step with real Hostinger settings. `pipeline.config.ENV_FILE` is now patched to `None` by an autouse fixture in `tests/conftest.py`; `tests/test_env_isolation.py` pins it.
- Publish now refuses a `HOSTINGER_SFTP_KEY_PATH` that doesn't exist (it would otherwise be used instead of the password and fail obscurely).

## 2026-11-23 — First publish (Checkpoint 3a): map live

- Owner reviewed locally, set up SFTP (web root `domains/spookypharaoh.com/public_html`, so `HOSTINGER_HOME_DIR` / `HOSTINGER_REMOTE_DIR` use that prefix), approved the dry run (134 files, empty `public_html`, no placeholder page), then said go.
- `make publish`: 57 s, 132 galaxy files, live check passed, then 2 home files. Live: https://spookypharaoh.com/ and https://spookypharaoh.com/galaxy/ (build `20261123-022138-c390a7b8`).
- **Headers (curl, 2026-11-23):** Hostinger serves through its CDN (`server: hcdn`) with brotli for html/json/js. `.htaccess` is honoured: `cache-control: no-cache` on `galaxy/` (index.html) and `manifest.json`; `public, max-age=31536000, immutable` on `data/<version>/…` and `assets/…`. The home page has no cache header (none set; fine).
- The CDN shows headless browsers a "Checking your browser" page for a few seconds; a real browser and plain HTTP requests (the publish live check) get through. Next publish: confirm the CDN serves the new `manifest.json` straight away (no-cache should make it revalidate).
- The site is reachable but not announced; fix issue #5 (names dominate the embeddings) before sharing it, per the owner's Checkpoint 2 decision.

## Issue #5 experiments (2026-11-23)

Plan 3b, Task 4. Live `data/embeddings/` untouched; variants in `data/experiments/issue5/`. Scored with `make sanity` (`pipeline/sanity.py`). Name-lookalike = share of (creator, 10 nearest neighbours) pairs whose titles share a 3-letter word start; random pairs give 0.60 %.

| | Baseline (title + first 2,000 chars) | Fix 1 (names stripped, first chunk) | Fix 1 + 2 (names stripped, mean of up to 8 chunks) |
|---|---|---|---|
| Name-lookalike rate | 14.18 % | **2.53 %** | **2.38 %** |
| Silhouette (k=120) | 0.0120 | **0.0289** | 0.0237 |
| 15 checks ✓ / ◐ / ✗ | 6 / 5 / 4 | 7 / 5 / 3 | 6 / 5 / 4 |
| Embed time (M-series, MPS) | 2 min 51 s | 2 min 35 s | 3 min 45 s (29,304 chunks) |

Verdicts (✓ ◐ ✗, same standard as Checkpoint 2):
- **Fix 1** ✓: Dream, Ninja, Dude Perfect, Target/TARGET, Technoblade, Marques Brownlee (Dave2D, Soldier Knows Best, Tekify), Kurzgesagt (Free Documentary, Extra Credits, TierZoo, What If). ◐: James Charles, CoryxKenshin, Markiplier, Smosh, MrBeast. ✗: Linus Tech Tips, PewDiePie, Vsauce (next to nursery-rhyme channels).
- **Fix 1 + 2** ✓: Dream, CoryxKenshin, Target/TARGET, Markiplier (DanTDM, Dawko, Jacksepticeye), Technoblade (TommyInnit, Ranboo, Tubbo), PewDiePie (T-Series, MrBeast, Jacksfilms). ◐: Ninja, Dude Perfect, Smosh, MrBeast, Kurzgesagt. ✗: James Charles (Minecraft streamers), Linus Tech Tips, Marques Brownlee, Vsauce.

What it shows:
- Removing names is the big win: lookalike neighbours drop from 24× chance to about 4×, and clusters separate 2.4× better.
- Averaging whole pages adds a different signal. Long pages of famous creators share generic material (subscriber milestones, controversies, collaborations), so big creators end up next to other big creators. That's good for friend groups and rivalries (PewDiePie ↔ T-Series), bad for topics (Linus and MKBHD next to gamers).
- Neither reaches the ≥ 12 ✓ target. Per the plan, stopped for the owner before adopting.

**Follow-up, owner's choice (option 1):** a blend, 0.5 × first chunk + 0.5 × mean of the rest (`--first-weight 0.5`, 3 min 59 s). Lookalike 2.39 %, silhouette **0.0188** (worst of the three), checks about 4 ✓ / 6 ◐ / 5 ✗: Linus, MKBHD, Vsauce and James Charles all next to the wrong kind of channel. Even half the weight on the rest of the page pulls topics towards "famous YouTuber".

**Decision:** ship fix 1 (cleaned first chunk). `DEFAULT_MAX_CHUNKS` is now 1; `--max-chunks` and `--first-weight` stay for later experiments.

## Issue #5 adopted locally (2026-11-23, checkpoint 3b)

- `make embed` (fix 1, 2 min 38 s) gave embeddings byte-identical to the fix1 experiment; a second run reused all 20,807.
- `make recluster K=120 FRESH=1`: silhouette **0.0289** (was 0.0120), sizes 18 / 166 / 385, one cluster under 20. Names bootstrapped fresh from the Gemini seed labels: **65 named, 55 placeholders** (was 71 / 49; the old labels were made on the old clusters, so fewer match). Placeholders are now topics ("tech · technology · educational", "speedrun · speedruns · speedrunning"); the name-based ones ("alex · alexander · alexandra", "jack · english · james") are gone. Several mention "blade · social" (bios quoting Social Blade stats); two share the name "blade · social · time".
- Build `20261123-132733-640c47c5`: site 21.5 MB (6.0 MB gzip), Worker bundle 19.8 MB (under the 20 MB line).
- `make sanity` on live: lookalike 2.53 % (was 14.18 %), silhouette 0.0289.
- Local preview checked: the map keeps its galaxy shape; Marques Brownlee sits in the tech cluster with 10 tech neighbours (Dave2D, Soldier Knows Best, Tekify…).
- Not published yet; waiting for the owner's go.

## Issue #5 published (2026-11-23)

- `make publish` (owner's go): build `20261123-132733-640c47c5`, galaxy uploaded 126 / unchanged 6, live check passed, home 2 files, 52 s. Live manifest reports the new version and silhouette 0.0289; Kurzgesagt's panel shows "Science & History Education".
- Write-ups: `docs/EMBEDDINGS.md` (method, experiments, scoring) and `docs/NAMING_CLUSTERS.md` (owner's guide to naming the 55 placeholders).

## Plan 4 — chat search, local (2026-11-24)

**Built:**
- Worker `POST /api/chat` in search mode, with name lookup, CORS and rate limits. The spike routes are gone.
- `publish worker`, which runs first in `publish all`.
- The chat side panel.

**Local bench (worker fixture, 600 rows):** `twoStageSearch` mean 0.60 ms, p99 0.72 ms.

**Name-lookup design, from real data:**
- Six common words are also creator titles: minecraft, gaming, music, roblox, sports and news. So titles equal to a topic word (in ≥5% of bios, 472 words) are never treated as names.
- A 1% list would have blocked PewDiePie, MrBeast and Dream, so ambiguous names get a "search as a topic instead" button in the panel instead.

**Local end to end (`make chat-dev`, real Workers AI):**

| Question | Result |
|---|---|
| "science explainers" | Steve Mould, The Action Lab, … |
| "channels like Markiplier" | similar to Markiplier |
| "minecraft" | topic results |
| "creators like Vsauce" | similar to Vsauce: Vsauce2, Curious Tangents, Deep Look, … |

**Limits of search** (2026-11-24, owner question):
- It can't rank ("most controversial") or answer relationship questions ("who hates Ludwig").
- The panel hint says so.
- Issue #7 tracks a "who mentions X" lookup.

## Plan 4 — chat search published (2026-11-24)

**What's live:**
- Build `20261124-053913-640c47c5`: the Worker `galaxy-chat` was deployed first and checked via `/health`, then the site was uploaded.
- The live manifest has `chat.url`, so the panel shows.
- The previous build `20261123-022138-c390a7b8` was pruned.

**Live checks:**

| Question | Result |
|---|---|
| "science explainers" | Neuro Transmissions, Jam's Germs, TheSimplySpace, Steve Mould, … |
| "channels like Markiplier" | similar to Markiplier |
| "minecraft speedruns" | TheeSizzler, Couriway, Silverrruns, … |
| "cooking" | Manjula, Gesund und schnell, Lazy Pot Noodle, … |
| "creators like Vsauce" | similar to Vsauce: Vsauce2, Curious Tangents, … |

- A bad Origin and a missing Origin each got **403**.
- Owner verdict on quality: "ok… passable". Longer questions and full chat are issue #8 (may cost money).

**Rate limits don't trigger (issue #9):**
- Bursts of up to 40 from one IP all got 200.
- One client's requests alternate between EWR and IAD and spread over many isolates.
- A per-isolate fallback was added (b96b61f) but also didn't trip.
- No cost risk: quota exhaustion shows "resting for today".

**CPU (issue #1, kept open):**
- Requests 6 s apart: p50 about 12 ms, p99 15–33 ms. This holds even for name lookups with no AI call.
- Back-to-back requests: p50 about 2.5 ms, p99 about 6 ms.
- Local `searchChat` on the real index: 0.64 ms (`worker/bench/chat_real.bench.ts`).
- So the cost is cold isolates or caches, not our code. There were 0 errors in about 200 requests.
- Client latency: p50 174 ms, p95 433 ms.


## Plan 5 — eval set, MLflow, quality gate (2026-11-24)

**Baseline** on the live build `20261124-053913-640c47c5`, 33 owner-approved questions (`eval/questions.yaml`):

| Measure | Value |
|---|---|
| silhouette (int8 vectors, 10k sample) | 0.0292 |
| agreement with brute force (top 8) | 0.780 |
| recall@8 | 0.186 |
| MRR | 0.239 |

- The Python mirror of the Worker search returns exactly what the live chat returns (checked for Markiplier, Vsauce, "science explainers").
- Clear misses: "ASMR" (high-heels and charity channels), "like Technoblade" (no Dream SMP), "like TheOdd1sOut" (no other animators). Many other misses are plausible lesser-known channels.
- Owner approved all drafted questions and replaced "videos like 3blue1brown please" with "controversial channels".
- Owner accepted the proposed thresholds: silhouette ≥ 0.024, agreement ≥ 0.70, recall tolerance 0.05, creators ≥ 90%.
- The live build is the first MLflow champion (`galaxy` model version 1).

**Search shortcut trade-off** (agreement on the 33 questions / on 300 random creators):

| Creators scanned (min_candidates/max_probe) | Eval questions | 300 creators |
|---|---|---|
| ~1,600 (1500/12, live) | 0.79 | 0.86 |
| ~3,100 (3000/20) | 0.88 | 0.92 |
| ~5,100 (5000/30) | 0.92 | 0.96 |
| ~8,100 (8000/48) | 0.96 | 0.98 |

Not changed: scanning more costs Worker CPU, already over the free limit on cold requests (issue #1).


## Plan 6 — Wikitubia dump import, first local refresh (2026-12-27)

**Import** (dump `20261124-cc194de3`, snapshot `20261227-212004`; re-running `make import-dump` prints `unchanged`):

| | Count |
|---|---|
| live creators | 16,788 |
| removed (kept in the data, marked) | 4,907 |
| added | 897 |
| topic pages dropped | 9 (plus 6 never added) |
| sandbox drafts kept as removed | 649 (issue #16) |

Owner decisions:
- deleted creators are kept and marked;
- drafts that were never submitted are dropped;
- topic pages are dropped;
- multi-channel pages turn their channels into searchable aliases;
- the first import publishes with `--no-gate`.

**First `make pipeline`** (build `20261227-215231-44f4af8c`, compared with live `20261124-053913-640c47c5`): the gate **passed**, so `--no-gate` is not needed for this build unless the owner still wants it. Assign mode placed 8,062 creators in a different cluster (41.3% drift since the last fit; "re-cluster recommended" warning, not acted on, `make recluster` not run).

| Measure | Baseline (live) | New build | Gate |
|---|---|---|---|
| silhouette | 0.0292 | 0.0303 | pass (floor 0.024) |
| recall@8 | 0.186 | 0.171 | pass (allowed down to 0.136) |
| MRR | 0.239 | 0.188 | not gated |
| agreement with brute force | 0.780 | 0.769 | pass (need 0.70) |
| creators | | 21,695 (includes the 4,907 marked removed) | pass (need 18,726) |

`make record-changes` wrote the first-import entry (`first_import: true`, +897 added, -4,907 removed, 15,891 updated). Recall drift is tracked in issue #15.

**Pipeline bug found and fixed:** the first `make pipeline` crashed with exit 139 (segfault) right after the embed step, because torch (embed) and numba/umap (cluster) cannot share one process. `make cluster` alone worked, and a second `make pipeline` with cached embeddings completed. Fix: `pipeline.run` now runs each step as its own subprocess (`python -m pipeline.<step>`), exit codes propagate. The Airflow `pipeline` task also has one retry after 5 minutes as a backstop.

Not yet done (Checkpoint 2, owner): `make preview` check, publish, `make champion`, closing issues #4 and #2, posting numbers on #15.

## Plan 7 — t-SNE layout instead of UMAP (2026-12-28)

UMAP is replaced by openTSNE 1.0.4 (perplexity 30, cosine, seed 42). No reducers are pickled any more: a warm start only needs last week's positions in `layout.npz`. Pickles from older models are ignored on load.

**Spike (2026-12-27, live build, 21,695 creators):** neighbours kept on the map.

| Layout | Neighbours kept |
|---|---|
| UMAP, live map | 9% |
| UMAP, refitted today | 11% |
| t-SNE, perplexity 30 | 27% |
| t-SNE, perplexity 80 | 25% |
| t-SNE 3D cold (BH) | 29% |

Timings on the owner's Mac: 2D cold 48 s; 2D warm (250 iterations) about 40 s; 3D cold about 210 s; 3D warm (500 iterations) about 130 s.

Warm refit with 1% new creators, movement after alignment as a share of map width:

| Iterations | Median | p95 | p99 | Max |
|---|---|---|---|---|
| 100 | 0.12% | 0.41% | 0.87% | 5.0% |
| 250 | 0.18% | 0.74% | 1.5% | 6.4% |

Before alignment the movement was 4-8%, almost all of it the whole map stretching and rotating.

**How it works now:**
- `make recluster` and the first switch from a UMAP model do a cold fit and mark the layout as waiting for review. The gate fails on `layout` until `make approve-layout` (see DEPLOY.md, "New layout review").
- The weekly assign run refits all creators warm (no early exaggeration). Unchanged and edited creators start where they were; new ones start at the mean of their 10 nearest creators. The result is aligned to last week's layout (rigid: rotation + shift, no rescaling).
- Movement is measured against the live published build. The gate fails if the 2D p95 is over 3% of the map width (warm layouts only).
- `drift_share` and "re-cluster recommended" are about cluster assignment only.

**First local switch (builds from the live model, no new creators):**

| Run | Layout | Layout seconds | Move vs previous build, 2D p95 / 3D p95 |
|---|---|---|---|
| 1 `20261228-051510-10618494` | cold | 235.9 | (new layout) |
| 2 `20261228-051727-10618494` | warm, 250/250 iterations | 80.8 | 11.5% / 15.1% (vs run 1) |
| 3 `20261228-051946-10618494` | warm, 250/250 | 80.3 | 6.6% / 8.9% (vs run 2) |
| 4 `20261228-052140-10618494` | warm, 250/150 | 55.2 | 5.8% / 5.3% (vs run 3) |

These runs were wrong: Procrustes alignment rescaled the new layout to the previous layout's scale, which on the switch was UMAP's small scale. t-SNE is not scale-invariant, so every warm refit started from shrunken positions, re-expanded, and never settled. The fix: `procrustes_align(..., scale=False)` (rotation and shift only) in `cluster._align`, so models keep t-SNE's native scale. `layout_check.movement` still uses the similarity alignment. A regression test covers it. `pipeline.cluster --cold-layout` re-lays out cold without re-clustering.

**After the fix (3D warm back to 250 iterations):**

| Run | Layout | Layout seconds | Move vs previous build, 2D p95 / 3D p95 |
|---|---|---|---|
| 5 `20261228-053020-10618494` | cold (`--cold-layout`) | 239.2 | (new layout) |
| 6 `20261228-053244-10618494` | warm, 250/250 | 99.8 | 0.86% / 2.39% (vs run 5) |

All other gate checks passed on every run (silhouette 0.028, recall@8 0.171, 21,695 creators, agreement 0.769); only the review hold failed, as intended.

## Plan 8 — chat safeguards (2026-12-28)

**Rate limits (issue #9, closed).** Kept as an approximate first filter (`PER_IP` 10/60 s, `GLOBAL` 300/60 s, per-isolate 10/60 s). Workers AI can't run out first (a topic search is about 0.05 of 10,000 daily neurons). The real cap is the Worker's 100,000 requests/day, and a refused request still counts, so no limiter inside the Worker protects it. Exact Durable Object counting was rejected for that reason. At the cap, Cloudflare answers with its own error page and no CORS, so the browser sees "offline"; the offline message now says chat may be resting for today. A Cloudflare firewall rate-limit rule (needs DNS on Cloudflare) is kept in reserve for real abuse.

**CPU (issue #1).** Worker version 59008d8b logs `{isolate_req: n}` per chat request. Capture with `wrangler tail`, analysed with `scripts/tail_cpu.py`; name lookups only (no AI).

| Run | Requests | p50 | p90 | p99 | Over 10 ms |
|---|---|---|---|---|---|
| 60 spaced 7 s + 10 back-to-back, all | 68 | 4.0 | 19.0 | 23.3 | 28 (41%) |
| … isolate's first request | 14 | 3.0 | 4.7 | 5.0 | 0 |
| … later requests | 54 | 11.0 | 19.7 | 23.5 | 28 |
| Same question 20× (Markiplier), then 20× (Veritasium) | 38 | — | — | — | 15 (39%) |

- 0 failed (`exceededCpu`) requests in 108. Wall time ≈ CPU time on slow requests.
- First requests are fast, so startup isn't billed to them (the index is warmed at startup).
- The same question is fast one time and 10–27 ms the next, so it isn't question-dependent. Slow requests are scattered over many isolates. This fits garbage collection (or host noise), per the issue's decision tree.
- The share over 10 ms (about 40%) is much higher than the 1–2% seen on 2026-11-24.


## Plan 9 — "Hung out with" connections (2026-12-28)

Rules turn creator-to-creator wikilinks in the Wikitubia dump into candidate mentions (drama and
fan-list sections, templates/tables and 34 hub pages such as Twitch and Minecraft are dropped); a local
model on the Mac labels each mention `hung_out` / `feud` / `mention`; a pair is shown on the site if any
mention is `hung_out`. Checked against `eval/connections_labels.yaml` (160 hand-labelled items).

Current dump (20261124): 36,221 candidate mentions across 26,036 pairs.

Model and prompt measurements on the test set (M1 Pro, 16 GB):

| Setup | Accuracy | Feud leak | hung_out precision | hung_out recall | s/item |
|---|---|---|---|---|---|
| 7B, one-word label (v1) | 0.52 | 0 | — | 0.23 | 1.4 |
| 3B, one-word label (v1) | 0.46 | 0 | — | 0.08 | 0.6 |
| 7B, pair-focused chat examples (v2) | 0.53 | 0 | — | 0.36 | 2.9 |
| 7B, reason then label | 0.61 | 0 | 0.82 | 0.68 | 0.74 |
| 14B, reason then label | 0.71 | 0 | 0.89 | 0.74 | 1.55 |
| 14B + intros + context (scratch) | 0.80 | 0 | 0.86 | 0.79 | 3.15 |
| **14B + intros + context, pipeline code (v3, chosen)** | **0.81** | **0** | **0.88** | **0.83** | **3.64** |

- One-word answers were biased to `mention` even when the model's own explanation said otherwise;
  asking for a short reason first fixed most of it. Reusing the cached prompt prefix cut 7 s → 0.7 s/item.
- Owner decisions: 14B model; pass mark = hung_out precision ≥ 0.85 and ≤ 1 feud labelled hung_out
  (overall accuracy is reported, not gated: feud-vs-mention confusion never reaches the public list);
  family counts as hung_out; internet look-ups rejected (scraping rule, repeatability, little gain).
- Wrong hangout picks are benign (boxing opponents, "friendly rivalry", twins); no feud has ever been
  labelled hung_out.
- First full run ≈ 32 h (31,351 unique mentions × 3.6 s), done by hand in nightly batches from
  2026-12-30: `caffeinate -i make connections HOURS=8` (≈ 4 nights). A batch stops after HOURS, keeps its
  labels in `labels.jsonl` and writes no list; the batch that labels the last mention writes it. The
  Sunday DAG skipped the step meanwhile (`WEEKLY_CONNECTIONS` in `dags/galaxy_refresh.py`). The run
  finished 2026-12-31 and the switch is back on (True) from 2027-01-01: weekly runs only label new or
  changed sentences. Set it to False to pause the step again.
- Two levers in `pipeline/connections.yaml`: `hubs` (drop a page as source and target) and `blocked_pairs`
  (never connect two creator ids). Editing either, or the test set, makes the next `make connections`
  re-run quickly from the label cache. Only one run can happen at a time (a second one logs and exits 0).

## Plan 11 — connection strength + "why" box (2027-01-01)

- `connections.json` is now `{id: [[other id, level 1-3]]}` (same order as before). Level 3 = on both
  pages and 3+ hung-out sentences; 2 = on both pages or 2+ sentences; 1 = one sentence on one page.
- Detail shards gain `hung_out: {other id: [{page, url, text}]}` (hung_out sentences only, stored under
  both creators, each cut to 300 characters).
- Size check (real data, scratch build, detail shards raw bytes): last existing build
  (20261228-053244) 23,764,086; with quotes at 3 per pair 30,841,441 (+7.08 MB, gzip 5.54 -> 6.84 MB);
  at 2 per pair 30,419,147 (+6.66 MB, gzip 5.54 -> 6.79 MB). Both are over the 5 MB budget in the
  design. Final-review fixes (real sentences first, duplicate text removed, wiki markup stripped)
  re-checked on a scratch build: detail shards 30,394,919 raw (+6.63 MB), gzip 6,778,274 (5.54 -> 6.78
  MB); site total 36.60 MB raw / 8.41 MB gzip. The per-pair cap is 2 (`quotes_by_creator(cap=2)`). The
  overrun of the 5 MB budget is accepted (shards load one cluster at a time, about +55 KB raw per
  open); the owner OK'd keeping full-length quotes on 2027-01-01. Quote checks on real data (10,339 edges):
  13,508 quotes, 0 pairs with two identical quotes (46 before), 652 quotes under 40 characters
  (691 before; most are pairs where neither page has a real sentence), none left with ''' marks or
  HTML entities.
- Web: "Hung out with" names are shaded by level (`li.s1/s2/s3`, no tier names). Tapping a name opens a
  why box under the list (quotes from the creator's own detail shard, `aria-expanded` on the name);
  "Go to <name> →" is what navigates now. Fine print sits under the list. The open box is kept per panel
  root and resets when a different creator is shown. Level-1 text is `--muted` (#a3a2c2) on
  `--panel-solid` (#121222): contrast 7.49:1 (needs 4.5:1). Screenshot check is left to the controller.
