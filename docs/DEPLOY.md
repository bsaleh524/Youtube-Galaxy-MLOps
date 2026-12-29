# Deploying YouTube Galaxy

Covers the **Hostinger** side (the home page and the map) and the **Cloudflare Worker** that answers the map's chat panel (see "Cloudflare Worker (chat)" below).

Nothing here costs money. Hostinger Premium is already paid for and only serves static files.

## What gets uploaded where

```
public_html/                    your site root: only index.html and home.css are written here
  galaxy/                       the map: index.html, .htaccess, assets/, data/<version>/, manifest.json
```

- **What the publish never touches:**
  - other folders in `public_html/`;
  - the root `.htaccess`.
- **`manifest.json` goes up last.** It tells the map which `data/<version>/` to read.
  - An upload that fails halfway leaves the old version live.
  - Running `make publish` again picks up where it stopped. Files already on the server at the same size are skipped.
- **Old versions:** the 3 newest data versions stay on the server, so visitors with the page already open keep working, and you can roll back. Older ones are deleted only after the new version is confirmed live.

## One-time setup

1. **Turn on SSH/SFTP in hPanel.**
   - It is off by default on new plans. Look under **Advanced → SSH Access** (some plans call it *Remote Access*).
   - The page lists the **IP address**, **port** (Hostinger uses **65002**) and **username**.
   - Use the password shown there or reset it on that page. You can also add an SSH key.
   - Source: Hostinger, "How to connect to your hosting using SFTP", https://www.hostinger.com/support/5972689-how-to-connect-by-sftp/ (checked 2026-11-22).
2. **Accept the server's host key once.** The publish script refuses servers it hasn't seen before. That protects you from a fake server receiving your password.
   ```bash
   ssh -p 65002 <username>@<ip address>
   ```
   - Answer `yes` to the fingerprint question, then type your password.
3. **While connected, find the web root.** Run `ls` and `ls domains` (if that folder exists).
   - If `public_html` is in your home folder, the defaults below are right.
   - If it's at `domains/spookypharaoh.com/public_html`, use that path in both settings below.
   - Type `exit` to leave.
4. **Fill in `.env`.** It is never committed.
   ```
   HOSTINGER_SFTP_HOST=<ip address>
   HOSTINGER_SFTP_PORT=65002
   HOSTINGER_SFTP_USER=<username>
   HOSTINGER_SFTP_PASSWORD=<password>        # or leave empty and set HOSTINGER_SFTP_KEY_PATH=~/.ssh/<key>
   HOSTINGER_HOME_DIR=public_html            # the folder from step 3
   HOSTINGER_REMOTE_DIR=public_html/galaxy   # always <HOSTINGER_HOME_DIR>/galaxy
   SITE_BASE_PATH=/galaxy/
   SITE_ORIGIN=https://spookypharaoh.com
   ```
5. **Hostinger's placeholder page.** A new site has a default page (`default.php` or `index.php` in `public_html`), which can be shown instead of the new home page.
   - The dry run warns if it finds one.
   - Delete it in hPanel's **File Manager**. The script never deletes files it didn't write.

## Each publish

```bash
make pipeline          # newest data in data/artifacts/galaxy/, then eval + gate (stops if the gate fails)
make web-build         # the map's code into web/dist, the bingo page into web/dist-bingo
make preview           # look at it locally: http://localhost:8080/ (and the phone address it prints)
make publish-dry       # connects read-only and lists every file it would upload, plus any warnings
make publish           # uploads, then checks https://spookypharaoh.com/galaxy/manifest.json
```

`make publish` ends with `live: … reports <version>` when the check passes, then `champion: build <version>`.

**Bingo page.** `make publish` also uploads the 2027 drama bingo page to `public_html/bingo/` (it warns and skips it if `make web-build` hasn't built `web/dist-bingo`). `make publish-bingo` uploads only that page; it needs no build or gate. Squares live in `web/bingo/squares.txt`.

**Quality gate.** `make publish` and `make publish-chat` first check `data/runs/eval-<version>/gate.json`. With no gate result, a failed one, or one older than the latest `make eval`, they stop with `ERROR: …` and upload nothing. Fix: `make eval` then `make gate` (see README § Quality gate). To publish anyway, run `uv run python -m pipeline.publish all --no-gate`; it warns, and the build does not become the MLflow champion. `make publish-dry` shows the gate result but never stops. Rollbacks and `--to-dir` staging skip the gate.

**Champion.** Once the new map is confirmed live, the build becomes the MLflow `champion` (the build the next one is compared with). If that step fails it only warns; fix it with `make champion VERSION=<version>`. After a rollback, run `make champion VERSION=<the version you rolled back to>` so the next gate compares against what is really live.

**To check it yourself:**
- open https://spookypharaoh.com/ and https://spookypharaoh.com/galaxy/;
- the map's footer date is the build date;
- headers: `curl -sI https://spookypharaoh.com/galaxy/manifest.json` and `curl -sI https://spookypharaoh.com/galaxy/changes.json` should both show `cache-control: no-cache`.

## First import from the Wikitubia dump

The first publish after `make import-dump` replaces the old seed data (issue #4). The gate may fail on recall drift (issue #15), so the owner decided this one publishes without it:

```bash
make refresh                                  # or: make pipeline, then make record-changes
make web-build && make preview                # check it locally first
uv run python -m pipeline.publish all --no-gate
make champion VERSION=<new version>           # a --no-gate publish never becomes champion on its own
```

If the gate failed, `make refresh` stopped before `record-changes`: run `make record-changes` before the publish, which uploads `changes.json` with the map.

Later weeks use the normal flow above (or the Sunday DAG).

If `make refresh` or `make pipeline` stops partway, just run it again: the steps are idempotent and embeddings are cached, so only the unfinished work is redone. A rerun never turns a failed gate into a pass: when the newest build from the same inputs failed its gate (or has no gate result), `make pipeline` stops with `the last build from these inputs (<version>) did not pass the gate`. Fix it (`make eval`, `make gate`, or `make pipeline FORCE=1`), or publish it by hand with `--no-gate`. Until new data arrives, the pipeline keeps stopping on that build, so the Sunday run stays red even after a `--no-gate` publish.

If a publish fails after a build, the next Sunday run puts it up: its `publish` task runs `make needs-publish`, which compares the newest gate-passed build with the live `galaxy/manifest.json` (read-only) and runs `make publish` when the local build is newer, otherwise `make publish-changes`. If the server can't be read, the task fails. You can also run `make publish` by hand at any time.

## New layout review

A cold layout reshuffles every dot. That happens on the first switch from UMAP to t-SNE and after every `make recluster`. The gate holds it: it fails with `layout … waiting for owner review`, so the Sunday job stops and nothing is published.

To release it:

```bash
make web-build && make stage      # build the site from the newest build (no upload)
make preview                      # look at http://localhost:8080/galaxy/ in 2D and 3D
make approve-layout               # or VERSION=<version>: records the approval and re-runs the gate
make publish                      # publishes and sets the champion
```

- **Re-laying out without re-clustering:** `uv run python -m pipeline.cluster --cold-layout` makes a fresh cold layout and puts it under the same review hold. Then run `make build eval gate`.
- **Backing out:**
  - To un-approve a layout, remove its entry from `data/layout_approvals.json` and re-run `make gate`.
  - Rolling back to the UMAP build after the switch needs care: the next warm build on the approved lineage would pass the gate, and `needs-publish` would re-publish t-SNE. Pause the DAG first.
  - Reverting the code to pre-Plan-7 main needs a `make recluster`, because the UMAP pickles are gone.
- **What to judge:** the shape of the map, and dot size and opacity. t-SNE spreads creators more evenly than UMAP did.
- **Weekly runs after that** refit warm from last week's positions and never need approval. The gate fails only if the 2D 95th-percentile move against the live build is over 3% of the map width. Then look at `data/runs/eval-<version>/gate.json`, and either publish with `--no-gate` or leave it.
- **How big was the move?** `uv run python -m pipeline.layout_check compare <old build dir> <new build dir>` prints the 2D and 3D movement.

## Rolling back

```bash
make rollback VERSION=20261122-160428-c390a7b8
```

- **What it does:** re-uploads that version's `manifest.json`, so the map reads the older data again. Nothing is deleted.
- **What it needs:**
  - the version must still be on the server (the newest 3 are kept);
  - its build folder must still exist locally in `data/artifacts/galaxy/`.
- **Code isn't rolled back.** Only the data version changes. To roll the code back too, check out the older commit, then run `make web-build` and `make publish`.

## When something goes wrong

| Symptom | Fix |
|---|---|
| `SFTP connection failed … not found in known_hosts` | Do step 2 above. |
| `missing required setting: HOSTINGER_SFTP_HOST` | Fill in `.env` (step 4). |
| `… was not built for /galaxy/; run make web-build` | Run `make web-build` (it was built with another `SITE_BASE_PATH`). |
| `SITE_BASE_PATH … does not match HOSTINGER_REMOTE_DIR` | The last folder of `HOSTINGER_REMOTE_DIR` must equal `SITE_BASE_PATH` without slashes. |
| `does not report <version> yet` | Wait a minute and reload. If it persists, purge the cache in hPanel (Performance → Cache Manager). Old versions are kept until this check passes. |
| Map says "The map couldn't load" | Check that `galaxy/manifest.json` and `galaxy/data/<version>/` exist in File Manager, then publish again. |

## Free-plan limits

None apply to the static site beyond Hostinger Premium's own storage and bandwidth. The Worker uses the Cloudflare free plan: 100,000 requests a day, 10 ms CPU per request, and the Workers AI free daily quota for question embeddings. One publish is about 22 MB (6 MB compressed in transit), so 3 kept versions use about 65 MB of disk.

## Cloudflare Worker (chat)

The chat panel on the map calls a free Cloudflare Worker, `galaxy-chat`. It holds the search index (bundled into the script), embeds questions with Workers AI, and answers `POST /api/chat`. Its code is in `worker/`. It needs no secrets: the CORS allow-list is in `worker/wrangler.jsonc` (`vars.ALLOWED_ORIGINS`).

**One-time setup**

1. Log in once: `cd worker && npx wrangler login` (opens a browser).
2. First deploy: `make publish-chat`. It copies the newest build's index into `worker/assets/`, deploys, and prints the Worker's address, e.g. `https://galaxy-chat.<your-subdomain>.workers.dev`.
3. Put that address in `.env` as `WORKER_URL=https://galaxy-chat.<your-subdomain>.workers.dev` (no trailing `/api/chat`).
4. Run `make build`, then `make publish`. The build adds `chat.url` to the map's manifest, which turns the chat panel on.

**Each publish after that.** `make publish` deploys the Worker **first**, waits until `WORKER_URL/health` reports the new build's version, and only then uploads the site. If the check fails, it stops before touching Hostinger, so the panel never talks to a Worker with different data. `make publish-chat` redeploys just the Worker.

**Local testing.**
1. Copy `worker/.dev.vars.example` to `worker/.dev.vars`; this allows the localhost origins.
2. Run `make chat-dev`, which serves the Worker on `http://localhost:8787`. Workers AI still runs on Cloudflare, so you need to be logged in.
3. In a second terminal, run `make web-data && VITE_CHAT_URL=http://localhost:8787/api/chat make web-dev`.

**What visitors might see**
- **"Search is resting for today":** the Workers AI free daily quota is used up. Name questions ("channels like X") still work because they don't use AI. The quota resets daily (00:00 UTC).
- **"Too many questions at once":** the rate limit was hit, 10 per minute per visitor and 300 per minute overall. The limits are approximate. Cloudflare counts per data centre and per Worker instance, so bursts get through (issue #9, closed as accepted). A refused request still counts toward the 100,000 requests per day.
- **"Search can't be reached right now":** chat can't be reached. Either the Worker is down or slow (more than 10 s), or Cloudflare's daily cap of 100,000 Worker requests is used up. The cap resets at 00:00 UTC. The browser can't tell these apart. The map keeps working.
- **"Search is unavailable right now":** the Worker answered with any other error. The map keeps working.

**Rolling back the Worker.** In `worker/`, `npx wrangler deployments list` shows recent versions, and `npx wrangler rollback` restores the previous one. After a site rollback (`make rollback VERSION=…`), also run `uv run python -m pipeline.publish worker --version <VERSION>`, so the Worker serves the same data.

**Checking the speed** (issue #1). In `worker/`, capture the live log with `npx wrangler tail galaxy-chat --format json > <scratch file>`. In another terminal, run `SLEEP=7 scripts/chat_load.sh $WORKER_URL 60`; it sends 60 name-lookup questions over about 7 minutes, which use no AI quota, and the spacing keeps them under the per-visitor rate limit. Stop the tail, then run `uv run python scripts/tail_cpu.py <scratch file>`. It prints CPU time for each isolate's first request and for later ones, and how many were over the 10 ms free-plan limit, and how many requests the runtime cut off (exceededCpu and similar). The tail capture contains visitor IPs and request headers, so keep it in a scratch folder outside the repo and delete it after analysis; record only the table. The alternative is `uv run python scripts/worker_cpu.py --since <start time>`, which reads CPU quantiles from Cloudflare's analytics; it needs a valid `CLOUDFLARE_API_TOKEN`.
