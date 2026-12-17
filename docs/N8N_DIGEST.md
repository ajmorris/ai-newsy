# n8n digest scheduler

n8n is the production clock. GitHub Actions still runs RSS/LLM/send; n8n only calls `workflow_dispatch` on time.

## Clocks (America/New_York)

| Time | n8n workflow | GitHub workflow |
| --- | --- | --- |
| 10:00 PM | Evening prep | `prepare_digest_content.yml`, `prepare_twitter_headlines.yml`, `prepare_community_headlines.yml` |
| 7:00 AM | Morning assemble | `digest_pipeline.yml` with `assemble_only=true` |
| 8:00 AM | Heartbeat | `digest_heartbeat.yml` |

GitHub `schedule:` triggers are removed so late Actions crons cannot double-fire.

## One-time GitHub token

1. Create a fine-grained PAT on `ajmorris/ai-newsy` with **Actions: Read and write** (classic: `repo` + `workflow`).
2. In n8n → Credentials → **Header Auth**:
   - Name: `Authorization`
   - Value: `Bearer ghp_...` (or `github_pat_...`)
3. Name the credential **GitHub Actions PAT** (or re-select it on each HTTP node after import).

## Import the workflows

Importable JSON lives in [`docs/n8n/`](n8n/):

1. [`evening-prep.json`](n8n/evening-prep.json) — 10 PM ET, three parallel dispatches
2. [`morning-assemble.json`](n8n/morning-assemble.json) — 7 AM ET, assemble-only send
3. [`heartbeat.json`](n8n/heartbeat.json) — 8 AM ET

In n8n: **Workflows → Import from File** for each. Attach the Header Auth credential on every HTTP Request node. Set workflow timezone to **America/New_York** if the import did not. **Activate** each workflow.

Expect **204** from GitHub on success (empty body).

## Manual checks

1. Execute evening workflow once → three `workflow_dispatch` runs on `main`.
2. Execute morning workflow → Daily Digest Pipeline with prep skipped and send completing.
3. Confirm Actions no longer shows digest `event: schedule` runs after this change merges.
4. Set repository variable `HEARTBEAT_EMAIL` so missed-send alerts can email you.

## Manual recovery

GitHub → Actions → **Daily Digest Pipeline** → Run workflow with **assemble_only** unchecked (full prep + send).

## Agent / MCP note

Creating these workflows via API needs n8n API access (`N8N_BASE_URL` + `N8N_API_KEY`) or a working n8n MCP in the Cloud Agent environment. This cloud run only had `home-dashboard` MCP configured, which did not expose n8n tools.
