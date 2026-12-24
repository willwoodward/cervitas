# Cervitas NI

What’s happening where you live in Northern Ireland: consultations, planning applications, roadworks,
council meetings, events and funding, gathered from public sources, sorted by postcode and explained in
plain English. Plus a weekly email.

```
backend/   Python 3.12 (uv, ruff, ty): scrapers, SQLite + FTS, FastAPI, email digests, static export
site/      Vite + React + TypeScript: the website (MapLibre maps, a three.js hero)
docs/      Design boards from Claude Design
.github/   Actions: refresh data + deploy to Pages, checks, send a sample email
```

## Run it locally

```bash
cd backend
uv sync
uv run cervitas setup            # boundaries + gazetteer (once)
uv run cervitas ingest           # fetch every source (a few minutes, polite and robots.txt-aware)
uv run cervitas reps             # MPs, MLAs, councillors
uv run cervitas serve            # API on http://localhost:8000

cd ../site
npm install
VITE_API_URL=http://localhost:8000 npm run dev
```

Without `VITE_API_URL` the site runs in **static mode** and reads JSON from `site/public/data`
(`uv run cervitas export` writes it). That’s how GitHub Pages runs it. Sign-ups and forms need the API.

Plain-English summaries are optional. Set `OPENAI_API_KEY` to write them with OpenAI's `gpt-6-luna`
(change the model with `CERVITAS_LLM_MODEL`). Without it, Claude is used if you're signed in:
`ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`.
The default model is `claude-opus-5-6`, which needs 30-day data retention on your Anthropic organisation.

## Email

The digest and confirmation emails use the site’s fonts (Bricolage Grotesque and Atkinson Hyperlegible
Next) from Google Fonts. Clients that block web fonts, such as Gmail, fall back to Verdana. The header and
section icons are PNGs rendered in the real fonts (`backend/scripts/email_assets.py`) and served from the site’s `/email/` folder.

Sending is picked by `CERVITAS_EMAIL_BACKEND` (default `auto`): **Resend** if `RESEND_API_KEY` is set,
then **SMTP** (`SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_PORT`), otherwise `.eml`/`.html` files in
`backend/data/outbox`. See `backend/.env.example`.

Ways to try it:

- **On the site:** `/email` shows this week’s email for each council. With the API connected, “Send me a sample”
  emails it to you (rate-limited, signs you up to nothing).
- **CLI:** `uv run cervitas digest --preview "BT42 1AA"` or `--send-sample you@example.com --postcode "BT42 1AA"`.
- **GitHub:** Actions → *Send a sample email*. Add a `RESEND_API_KEY` (or `SMTP_*`) repository secret first.
  The address is masked in the logs.

## Hosting on GitHub

1. Push to a repo, then in **Settings → Pages** set the source to **GitHub Actions**.
2. Push to `main`. The first run finds no database, so it fetches from every source (this takes a while),
   then exports, builds and deploys. After that it runs once a day at 05:17 UTC. You can also start it by hand
   from **Actions → Update data and deploy site**. A push to `main` only rebuilds the site from the saved data. The SQLite database is kept on a `data` branch, with subscriber and contact details stripped
   (`backend/scripts/scrub_db.py`). Actions never takes sign-ups, so there shouldn’t be any anyway.
3. Optional secrets and variables: `OPENAI_API_KEY` (plain-English summaries with `gpt-6-luna`, or
   `ANTHROPIC_API_KEY` to use Claude instead), variable `CERVITAS_LLM_MODEL` (a different model),
   `RESEND_API_KEY` / `SMTP_*` (sample emails),
   variable `CERVITAS_API_URL` (a hosted API, which turns on sign-ups and forms), variable `CERVITAS_EMAIL_FROM`.

Subscriptions, event submissions and reports need the API running somewhere with a persistent disk
(`uv run cervitas serve` plus `uv run cervitas scheduler`). Subscriber emails live only in that server’s
database and never go to the repo.

## Sources and manners

We only read public pages, follow robots.txt, identify ourselves and wait between requests. Sources whose
robots.txt forbids automated access are left out. The police (PSNI) are deliberately not scraped for now.
`uv run cervitas sources` lists every source.
