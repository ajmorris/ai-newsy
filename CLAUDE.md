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

Production clock is **n8n** (America/New_York). It `workflow_dispatch`es GitHub Actions; digests workflows have no GitHub `schedule:`.

- 10:00 PM: n8n dispatches `prepare_digest_content.yml`, `prepare_twitter_headlines.yml`, and `prepare_community_headlines.yml` (write into Supabase).
- 7:00 AM: n8n dispatches `digest_pipeline.yml` with `assemble_only=true` → finalize → send → publish (no prep in that needs graph). Manual **Run workflow** with `assemble_only` unchecked still runs full prep + assemble recovery.
- 8:00 AM: n8n dispatches `digest_heartbeat.yml` if today's production sent snapshot is missing.

See `docs/N8N_DIGEST.md` and importable workflows under `docs/n8n/`.

## Tests

```bash
python -m unittest discover -s execution -p 'test_*.py'
```

`.github/workflows/ci.yml` runs that suite on every pull request, plus an email render smoke test and `actionlint`. Require the `CI` check in branch protection so a red build cannot merge.
