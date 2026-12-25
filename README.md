# Cervitas NI

What’s happening where you live in Northern Ireland: consultations, planning applications, roadworks,
council meetings, events and funding. It's gathered from public sources, sorted by postcode and explained in plain English,
with a weekly email digest.

```
backend/   Python 3.12 (uv, ruff, ty): scrapers, SQLite, FastAPI, email digests, static export
site/      Vite + React + TypeScript: the website
```

## Run it locally

```bash
cd backend
uv sync
uv run cervitas setup      # boundaries and place names (once)
uv run cervitas ingest     # fetch every source (takes a few minutes)
uv run cervitas reps       # MPs, MLAs, councillors
uv run cervitas serve      # API on http://localhost:8000

cd ../site
npm install
VITE_API_URL=http://localhost:8000 npm run dev
```

Without `VITE_API_URL`, the site reads static JSON from `site/public/data`. Run `uv run cervitas export` to write it.

All other settings are optional and have local defaults. Plain-English summaries need an LLM key. Without email
credentials, emails are written to `backend/data/outbox`. See `backend/.env.example`.

## Sources

Only public pages are read. The scrapers follow robots.txt and wait between requests. Run `uv run cervitas sources`
to list every source.
