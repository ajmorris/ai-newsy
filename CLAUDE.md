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

Scheduled clock: Mac mini `launchd` at 2:00 AM Eastern runs `execution/run_local_digest.py` (see `docs/MAC_MINI_DIGEST.md`). RSS + Twitter + Community run in parallel, then finalize writes `data/digests/YYYY-MM-DD.json`, Resend sends, then the mini pushes the sent snapshot and web archive to `main`. GitHub Actions digest workflows stay on `workflow_dispatch` only (no `schedule:`) so a late Actions cron cannot race the mini. Heartbeat is 4:30 AM Eastern via `execution/run_local_heartbeat.py`.

## Tests

```bash
python -m unittest discover -s execution -p 'test_*.py'
```

`.github/workflows/ci.yml` runs that suite on every pull request, plus an email render smoke test and `actionlint`. Require the `CI` check in branch protection so a red build cannot merge.
