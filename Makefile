# YouTube Galaxy — local commands. See README.md.
# Flow: pipeline (embed -> cluster -> build -> eval -> gate) -> publish (refuses without a passing gate).
# Weekly: `make refresh` = fetch-dump import-dump connections pipeline record-changes (the Sunday DAG adds the publish step).

.PHONY: help setup mlflow airflow web-dev web-build worker-dev worker-deploy test clean \
	seed embed cluster recluster compare-k sanity naming-brief import-names build eval gate approve-layout champion pipeline \
	web-data stage preview publish-dry publish rollback publish-chat chat-dev fetch-dump import-dump connections record-changes publish-changes publish-bingo needs-publish refresh test-dag

PY := uv run python -m
.DEFAULT_GOAL := help

help:        ## list pipeline targets
	@grep -E '^[a-z-]+: +##' $(MAKEFILE_LIST) | sed -E 's/: +## /\t/' | expand -t 12

# --- Local pipeline (data stays in data/, never committed) ---

fetch-dump:  ## check for a new Wikitubia dump; download it if new (data/dumps/)
	$(PY) pipeline.dump_fetch

import-dump: ## turn the newest dump into a new raw snapshot (keeps deleted creators, marked)
	$(PY) pipeline.import_dump

connections: ## label creator-page mentions with the local AI, check quality, write data/connections/current.json (HOURS=n stops after n hours; rerun to resume)
	$(PY) pipeline.connections $(if $(HOURS),--hours $(HOURS))

record-changes: ## add this week's Data changes entry (newest unrecorded import, or "no changes") to data/changes.json
	$(PY) pipeline.changes $(if $(DATE),--date $(DATE))

seed:        ## snapshot the seed dataset + seed cluster names
	$(PY) pipeline.seed

embed:       ## embed new/changed creators (reuses cached vectors)
	$(PY) pipeline.embed

cluster:     ## weekly: place creators into the existing clusters (assign mode)
	$(PY) pipeline.cluster --mode assign

recluster:   ## manual only, never scheduled: full re-fit (K=N, FRESH=1 to re-name from seed labels), then review names
	$(PY) pipeline.cluster --mode fit $(if $(K),--k $(K)) $(if $(FRESH),--fresh-names)

compare-k:   ## compare cluster counts without touching the live model (KS=60,120,200)
	$(PY) pipeline.compare_k $(if $(KS),--ks $(KS))

sanity:      ## score embeddings: 15 checks, name-lookalike rate, silhouette (EMB=dir OUT=file.md)
	$(PY) pipeline.sanity $(if $(EMB),--embeddings $(EMB)) $(if $(OUT),--out $(OUT))

naming-brief: ## one file for a chat assistant to name every placeholder cluster (docs/NAMING_CLUSTERS.md)
	$(PY) pipeline.naming_brief brief $(if $(OUT),--out $(OUT))

import-names: ## merge a chat reply into data/cluster_names.json (FILE=reply.txt, FORCE=1, DRY=1)
	$(PY) pipeline.naming_brief import $(FILE) $(if $(FORCE),--force) $(if $(DRY),--dry-run)

build:       ## write data/artifacts/galaxy/<version>/ (site + Worker files)
	$(PY) pipeline.build_artifacts

eval:        ## score the newest build on eval/questions.yaml, log to MLflow (BUILD=dir, NO_MLFLOW=1)
	$(PY) pipeline.evaluate $(if $(BUILD),--build $(BUILD)) $(if $(NO_MLFLOW),--no-mlflow)

gate:        ## pass/fail the newest build's eval report against eval/gate.yaml and the live build (VERSION=v)
	$(PY) pipeline.gate $(if $(VERSION),--version $(VERSION))

approve-layout: ## after previewing a new (cold) layout: approve it and re-run the gate (VERSION=v optional)
	$(PY) pipeline.layout_check approve $(if $(VERSION),--version $(VERSION)) && $(PY) pipeline.gate $(if $(VERSION),--version $(VERSION))

champion:    ## mark an already-live, evaluated build as the MLflow champion (VERSION=v, required)
	$(if $(VERSION),,$(error VERSION is required, e.g. make champion VERSION=20261124-053913-640c47c5))
	$(PY) pipeline.tracking champion --version $(VERSION)

pipeline:    ## embed -> cluster -> build -> eval -> gate; skips if nothing changed (FORCE=1 to rebuild)
	$(PY) pipeline.run $(if $(FORCE),--force)

refresh:     ## the weekly refresh, locally: fetch-dump, import-dump, connections, pipeline, record-changes (publish is separate)
	$(MAKE) fetch-dump import-dump connections pipeline record-changes

test-dag:    ## test the Airflow DAG inside the Airflow venv
	.venv-airflow/bin/python -m pytest tests/test_dag.py

# --- Website ---

web-data:    ## copy the newest build's site data into web/.devdata for make web-dev
	$(PY) pipeline.publish galaxy --data-only --to-dir web/.devdata

stage:       ## mirror the Hostinger tree into data/stage/public_html (needs make web-build)
	$(PY) pipeline.publish all --to-dir data/stage/public_html

preview:     ## stage, then serve the tree on :8080 (also reachable from a phone on the same wifi)
	$(MAKE) stage
	@echo "Open http://localhost:8080/  (phone: http://$$(ipconfig getifaddr en0 2>/dev/null || hostname -I 2>/dev/null | cut -d' ' -f1):8080/)"
	python3 -m http.server 8080 --bind 0.0.0.0 -d data/stage/public_html

# --- Publish to Hostinger (docs/DEPLOY.md). Never part of `make pipeline`. ---

publish-dry: ## show exactly what a publish would upload (connects read-only)
	$(PY) pipeline.publish all --dry-run

publish:     ## Worker first (if WORKER_URL is set), then home + galaxy to Hostinger (manifest last), verify, prune
	$(PY) pipeline.publish all

publish-changes: ## upload only galaxy/changes.json (no gate needed)
	$(PY) pipeline.publish changes

publish-bingo: ## upload only the drama bingo page (web/dist-bingo -> public_html/bingo/; needs make web-build; no gate)
	$(PY) pipeline.publish bingo

needs-publish: ## print publish (newest gate-passed build is newer than live) or publish-changes; reads the live manifest only
	@$(PY) pipeline.publish needs-publish

publish-chat: ## deploy only the Worker (chat) with the newest build's index, then check /health
	$(PY) pipeline.publish worker

chat-dev:    ## local Worker on :8787 with the newest build's index (Workers AI still runs remotely)
	$(PY) pipeline.publish worker --stage-only
	cd worker && npx wrangler dev --port 8787

rollback:    ## point the live site at an older data version: make rollback VERSION=...
	$(PY) pipeline.publish rollback $(VERSION)

setup:
	uv sync
	cd web && npm install
	cd worker && npm install
	./scripts/setup_airflow.sh

mlflow:
	./scripts/start_mlflow.sh

airflow:
	./scripts/start_airflow.sh

web-dev:
	cd web && npm run dev

web-build:   ## build the galaxy site into web/dist (SITE_BASE_PATH, default /galaxy/) and the bingo page into web/dist-bingo
	cd web && SITE_BASE_PATH=$${SITE_BASE_PATH:-/galaxy/} npm run build
	cd web && npm run build:bingo

worker-dev:
	cd worker && npm run dev

worker-deploy:
	cd worker && npm run deploy

test:
	uv run pytest
	uv run ruff check .
	cd worker && npm test
	cd web && npm test

# Never touches data/ or .env.
clean:
	rm -rf web/dist worker/.wrangler .pytest_cache .ruff_cache
	find . -name __pycache__ -type d -not -path "./.venv*" -prune -exec rm -rf {} +
