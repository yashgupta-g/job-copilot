# Job Copilot

Fetches jobs, scores them against your resume with Claude, tailors your resume, and helps you apply.
**You always click Submit.** No bots log into LinkedIn or Naukri.

Full plan: phases 0 to 11. Current: **Phase 1 done** (Greenhouse / Lever / Ashby fetchers, dedupe, scheduled fetch, jobs API).
API contract for the dashboard: [`docs/api-contract.md`](docs/api-contract.md).

## Run it

```bash
cp .env.example .env                       # local defaults work as-is
docker compose -f infra/docker-compose.yml up -d --build --wait
curl localhost:8010/health                 # {"db":"ok","redis":"ok","ok":true}
```

Ports (picked to not clash with Kandls): API 8010, Postgres 5433, Redis 6380.

## Your data (do this before phase 1)

```bash
cp data/resume.example.yaml      data/resume.yaml
cp data/preferences.example.yaml data/preferences.yaml
cp data/answers.example.yaml     data/answers.yaml
cp data/companies.example.yaml   data/companies.yaml
# edit all four, then:
docker compose -f infra/docker-compose.yml exec api python -m app.cli check-data
docker compose -f infra/docker-compose.yml exec api python -m app.cli load-data
curl localhost:8010/stats
```

All YAML files under `data/` except `*.example.yaml` templates are gitignored.

## Fetching jobs

```bash
docker compose -f infra/docker-compose.yml exec api python -m app.cli fetch            # all watched
docker compose -f infra/docker-compose.yml exec api python -m app.cli fetch --slug groww
curl -X POST localhost:8010/fetch                                                       # queue on the worker
```

Beat also runs it every `FETCH_INTERVAL_MINUTES` (default 120). Per run, each company gets
`last_fetched_at` and `last_error` (e.g. a wrong slug), visible on `GET /companies`.

Rules: same posting again = update; same company + title + city from another source = merged
into one job with several source links; a posting gone from the board = job closed (unless
another source saw it in the last 3 days). Known trade-off: two separate openings with the
exact same title in the same city also merge into one job (both links kept).

`load-data` is safe to re-run. A changed resume becomes a new version (old ones kept for
history, exactly one active). Companies you remove get `watch=false`, not deleted.

## Local dev without Docker for the API

```bash
cd apps/api
uv venv --python 3.12 .venv && uv pip install -p .venv -e ".[dev]"
.venv/bin/pytest -q
.venv/bin/alembic upgrade head            # needs postgres from docker compose
DATA_DIR=../../data .venv/bin/python -m app.cli check-data --examples
```

New migration after changing `app/models.py`:
`.venv/bin/alembic revision --autogenerate -m "what changed"`

## Layout

```
apps/api/app/
  config.py      settings from env / .env
  db.py          async SQLAlchemy engine + base mixins
  models.py      all tables (profile, resume_facts, companies, jobs, job_sources,
                 matches, applications, documents, ...)
  data_files.py  YAML schemas + resume -> atomic facts (the no-fabrication base)
  loader.py      idempotent YAML -> DB load
  cli.py         check-data / load-data / fetch
  sources/       greenhouse.py, lever.py, ashby.py (pure parse() + async fetch())
  ingest.py      dedupe hash, merge across sources, close vanished jobs
  fetching.py    fetch all watched companies, 4 at a time, record errors
  celery_app.py  worker + beat (fetch_jobs every FETCH_INTERVAL_MINUTES)
  schemas.py     response models (match docs/api-contract.md)
  main.py        /health /stats /jobs /jobs/{id} /companies POST /fetch
data/*.example.yaml  templates for your 4 YAML files
infra/           docker-compose (postgres, redis, api, worker, beat)
```

## Web

Dashboard at `apps/web` (Next.js 16, App Router, Tailwind v4). Pages: Overview `/`, Jobs `/jobs`
(filters live in the URL), Job detail `/jobs/[id]`, Companies `/companies`. All API calls run in the
browser against `NEXT_PUBLIC_API_URL` (default `http://localhost:8010`); the API's CORS allows
`http://localhost:3010`.

```bash
cd apps/web
cp .env.example .env.local   # optional, defaults work
npm install
npm run dev                  # http://localhost:3010
npm run lint && npm run typecheck && npm run build
npm run start                # production server on 3010
```

Docker: `docker build -t jobcopilot-web apps/web` (standalone output, runs as `node` on 3010).
`NEXT_PUBLIC_API_URL` is a build arg baked into the browser bundle, so keep it `http://localhost:8010`.
`API_INTERNAL_URL` (e.g. `http://api:8000`) is only used if a request ever runs on the server.
