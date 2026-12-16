# AI Newsy

AI Newsy is an AI-news ingestion and digest system:

- Collects AI articles from RSS sources
- Enriches them with topic/summary/opinion analysis
- Adds curated social/community headline extras
- Builds a daily digest markdown artifact
- Sends the digest via email and publishes a web archive

## Repository Layout

- `execution/`: Python pipeline scripts (ingest, analysis, digest build/send, archive, cleanup)
- `scripts/`: utility scripts like RSS feed checks
- `frontend/`: static site + Vercel serverless API routes (`/api/subscribe`, `/api/confirm`, `/api/unsubscribe`)
- `data/digests/`: generated daily digest markdown files
- `.github/workflows/`: manual backup automation workflows (production clock is the Mac mini)
- `docs/`: deeper operational docs and troubleshooting (`docs/MAC_MINI_DIGEST.md`)

## Prerequisites

- Python `3.10+` (CI uses `3.10`)
- Node.js `20+` and npm (for frontend local dev)
- Supabase project credentials
- At least one LLM credential (`CLAUDE_CODE_OAUTH_TOKEN` with the Claude CLI, or `ANTHROPIC_KEY` / `GEMINI_API_KEY` / `OPENAI_API_KEY`)
- Resend credentials for email sending

## Quickstart (End-to-End Local)

### 1) Clone and install Python dependencies

```bash
git clone <your-repo-url> ai-newsy
cd ai-newsy
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2) Configure environment

```bash
cp .env.example .env
```

Minimum vars for core pipeline:

- `SUPABASE_URL`
- `SUPABASE_SECRET_KEY`
- one LLM credential (`CLAUDE_CODE_OAUTH_TOKEN` with `claude` on PATH, or `ANTHROPIC_KEY` / `GEMINI_API_KEY` / `OPENAI_API_KEY`)

Add email vars to send digests:

- `RESEND_API_KEY`
- `EMAIL_FROM`
- `APP_URL`

### 3) Run a minimal local pipeline

```bash
python3 scripts/check_feeds.py
python3 execution/fetch_ai_news.py --limit 10
python3 execution/analyze_articles_single_pass.py --window-hours 48
python3 execution/build_digest_markdown.py
python3 execution/send_daily_email.py --test-email you@example.com
```

`--test-email` sends to one recipient and does not mark articles as sent.

## Running Scripts (Local Runbook)

### RSS health check

```bash
python3 scripts/check_feeds.py
```

### Ingest from feeds

```bash
python3 execution/fetch_ai_news.py --dry-run --limit 3
python3 execution/fetch_ai_news.py --limit 10
```

### Enrich articles

Preferred path (current prep workflow):

```bash
python3 execution/analyze_articles_single_pass.py --window-hours 48
```

Legacy/auxiliary path:

```bash
python3 execution/assign_topics.py
python3 execution/summarize_articles.py
```

### Generate digest extras

```bash
python3 execution/generate_tweet_headlines.py --dry-run
python3 execution/generate_tweet_headlines.py
python3 execution/generate_community_headlines.py --dry-run
python3 execution/generate_community_headlines.py
```

### Build and send digest

```bash
python3 execution/build_digest_markdown.py
python3 execution/send_daily_email.py --test-email you@example.com
```

`build_digest_markdown.py` compiles from the existing `data/digests/YYYY-MM-DD.json`. Pass `--rebuild` only when you intentionally want to regenerate that JSON from current DB state.

### Preview the email locally

This does not send mail and does not need `.env`.

```bash
npm ci --prefix emails
docker compose -f emails/docker-compose.mailpit.yml up -d
./scripts/preview_email.sh
```

That writes `emails/preview/index.html` (open it in a browser) and injects the same message into Mailpit at `http://localhost:8025`. The default sample includes every story and quick-hit variant. `./scripts/preview_email.sh --date 2026-10-30` renders that digest instead. See [docs/EMAIL_CLIENT_MATRIX.md](docs/EMAIL_CLIENT_MATRIX.md) for what the sample covers and what Mailpit does not emulate.

### Build web archive

```bash
python3 execution/build_web_archive.py
```

### Local parity validation (no production sent writes, no git changes required)

```bash
./scripts/validate_digest_parity_local.sh you@example.com
```

Optional date replay:

```bash
./scripts/validate_digest_parity_local.sh you@example.com 2026-04-23
```

This local validator:

- writes canonical digest + web output to a temporary directory (not `data/digests` / `frontend/issues`)
- sends using `--test-email` so `sent_at` is not marked on articles
- runs parity checks and writes a local `parity-report.json`

### Cleanup old articles

```bash
python3 execution/cleanup_old_articles.py --dry-run
python3 execution/cleanup_old_articles.py
```

## Frontend + Local API Development

Frontend is served through Vercel local dev with API routes in `frontend/api`.

```bash
cd frontend
npm install
npm run dev:env
```

This serves:

- `http://localhost:3000/`
- `http://localhost:3000/api/subscribe`
- `http://localhost:3000/api/confirm`
- `http://localhost:3000/api/unsubscribe`

Notes:

- Use `npm run dev:env` (not `npm run dev`) to load `../.env`.
- Restart local dev after changing `.env`.
- `SUPABASE_SECRET_KEY` is required for server routes and must stay server-side.

### Frontend/API verification checklist

1. Open `http://localhost:3000/`.
2. Submit the subscribe form with a real email.
3. Confirm you get a success or specific API error (not a generic network failure).
4. Confirm archive list loads from `/issues/index.json`.
5. Open confirmation/unsubscribe links from email to verify route behavior.

## Environment Variables

See `.env.example` for full reference. Common groups:

- Core DB: `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`
- AI providers: `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`
- AI selection/tuning: `LLM_PROVIDER_CHAIN`, `CLAUDE_CODE_MODEL`, `ANTHROPIC_MODEL`, `GEMINI_MODEL`, `OPENAI_MODEL`
- Email: `RESEND_API_KEY`, `EMAIL_FROM`, `APP_URL`
- Signup protections: `SUBSCRIBE_RATE_LIMIT_*`, `TURNSTILE_*` or `HCAPTCHA_*`
- Optional notifications: `SLACK_WEBHOOK_URL`
- Tweet extras: `NOTION_API_KEY`, `NOTION_TWEETS_DATABASE_ID`, `TWEET_*`
- Community extras: `COMMUNITY_*`, `REDDIT_USER_AGENT`, `YC_RSS_URL`
- Cleanup: `ARTICLE_RETENTION_DAYS`

## Development Workflow (How To Build Out Functionality)

### Pipeline/backend features

For new ingestion, scoring, or digest logic:

1. Add or update script/module in `execution/`.
2. Keep database writes centralized through existing DB helpers in `execution/database.py`.
3. Add safe dry-run or test mode when behavior changes external side effects.
4. Validate locally with a small-window run and then full runbook commands.

### Frontend/API features

For signup or web UX changes:

1. UI updates in `frontend/index.html`, `frontend/styles.css`, `frontend/script.js`.
2. API behavior in `frontend/api/*.js`.
3. Keep secrets server-side only and validate inputs defensively.
4. Test with `npm run dev:env` and real end-to-end form submission.

### CI/workflow alignment

Match local changes to automation:

- Mac mini: `execution/run_local_digest.py` at 2:00 AM Eastern (see `docs/MAC_MINI_DIGEST.md`)
- `digest_pipeline.yml`: manual backup orchestrator (RSS + Twitter + Community in parallel, then finalize, then send)
- `prepare_digest_content.yml`: RSS fetch + single-pass analysis (called by the pipeline; also manual)
- `prepare_twitter_headlines.yml` / `prepare_community_headlines.yml`: extras (parallel with RSS)
- `finalize_digest_payload.yml`: rebuild digest JSON after prep
- `daily_digest.yml`: compile markdown/HTML and send after finalize; fails immediately if today's JSON is missing
- `publish_web_archive.yml`: regenerate static issue archive after send / on snapshot push
- `cleanup_old_articles.yml`: manual retention cleanup (weekly LaunchAgent on the mini)
- `test_digest.yml`: manual one-recipient test digest

## Roadmap Guidance (Lightweight)

When adding new functionality, prioritize:

- Pipeline quality: stronger dedupe, source reliability, better summarization confidence handling
- API hardening: abuse controls, improved verification and observability
- Digest quality: more useful curation and clearer source diversity
- UX improvements: better issue browsing, confirmation states, and error messaging

### Definition of Done for new functionality

- Feature has a clear owner module/path (`execution/` or `frontend/`)
- Local runbook steps pass for the touched area
- Side effects have a safe test path (`--dry-run`, `--test-email`, or equivalent)
- Required env vars are documented in `.env.example` and this README section
- Workflow impact is considered (new/updated GitHub Action steps if needed)

## Troubleshooting and Security

- If local API changes are not reflected, restart `vercel dev`.
- If signup fails with server configuration errors, verify `SUPABASE_URL` and `SUPABASE_SECRET_KEY`.
- If digest send fails, verify `RESEND_API_KEY`, `EMAIL_FROM`, and `APP_URL`.
- Manual digest dispatches require `force_send=true`; this intentionally bypasses duplicate-send protection.
- Archive publishing blocks stale output when latest published digest date is older than one day.
- If confirm/unsubscribe links open the wrong host, verify `APP_URL` matches your canonical deployed frontend origin in both Vercel env vars and GitHub Actions secrets.
- Keep `SUPABASE_SECRET_KEY` and provider API keys out of frontend/client code.
- Prefer dry-run/test modes before running production-impacting commands.

## Additional References

- `LOCAL_SETUP.md` for machine bootstrap details
- `docs/ENVIRONMENT.md` for full environment/configuration notes
- `docs/FEEDS_TROUBLESHOOTING.md` for feed-specific debugging
