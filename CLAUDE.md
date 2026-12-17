# AI Newsy

AI-news ingestion and daily digest: RSS ingest, LLM enrichment, social/community extras, email send, and a static web archive.

## Stack

- Python 3.10 pipeline in `execution/` (CI uses `3.10`)
- Node 20 frontend + Vercel API routes in `frontend/`
- GitHub Actions in `.github/workflows/`
- Supabase for article/subscriber storage; Resend for email

Env vars live in `.env.example` and `docs/ENVIRONMENT.md`. Never commit secrets.

## Conventions

- Keep database writes in `execution/database.py`.
- Prefer `--dry-run` and `--test-email` for side-effecting scripts.
- Document new env vars in `.env.example`.
- If a change affects scheduled jobs, match the existing workflow env (do not add API keys or OAuth tokens to files).

Digest LLM calls go through `execution/ai_client.py`. GitHub Actions prep/finalize jobs use the Claude CLI (`LLM_PROVIDER_CHAIN=claude_code`) with `CLAUDE_CODE_OAUTH_TOKEN`. Daily send compiles markdown/HTML from the finalized JSON and does not call Claude. Local runs can still use Anthropic / Gemini / OpenAI HTTP APIs. `@claude` comments use `.github/workflows/claude.yml`, which is separate from digest generation.

Scheduled clocks (America/New_York, dual UTC crons + DST guard via `execution/dst_cron_guard.py`):

- 10:00 PM: `prepare_digest_content.yml`, `prepare_twitter_headlines.yml`, and `prepare_community_headlines.yml` each run on their own `schedule:` and write into Supabase.
- 7:00 AM: `digest_pipeline.yml` finalizes `data/digests/YYYY-MM-DD.json`, sends via Resend, then publishes the web archive on a job graph that does not `needs` evening prep (so skipped prep cannot skip send). Manual **Run workflow** still runs the full prep + assemble recovery path.
- 8:00 AM: `digest_heartbeat.yml` alerts if today's production sent snapshot is missing.

Stage workflows also keep `workflow_dispatch` / `workflow_call`.

## Tests

```bash
python -m unittest discover -s execution -p 'test_*.py'
```

`.github/workflows/ci.yml` runs that suite on every pull request, plus an email render smoke test and `actionlint`. Require the `CI` check in branch protection so a red build cannot merge.
