# Mac mini digest runner

The daily digest runs on an always-on Mac mini at 2:00 AM Eastern. GitHub Actions no longer schedules the send. Stage workflows stay on `workflow_dispatch` as a manual backup.

## One-time setup

1. Clone a dedicated checkout (do not use your editor tree):

   ```bash
   git clone git@github.com:ajmorris/ai-newsy.git ~/ai-newsy-digest
   cd ~/ai-newsy-digest
   ```

2. Create Python 3.10 and Node 20 environments as in [ENVIRONMENT.md](ENVIRONMENT.md):

   ```bash
   python3.10 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   npm ci --prefix emails
   ```

3. Install the Claude CLI and set `LLM_PROVIDER_CHAIN=claude_code` with `CLAUDE_CODE_OAUTH_TOKEN` in `.env` (same values as the GitHub Actions secrets). Fallbacks `ANTHROPIC_KEY` / Gemini / OpenAI still work if the CLI is unavailable.

4. Copy the production secrets into `~/ai-newsy-digest/.env` only (never commit):

   - `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`
   - `RESEND_API_KEY`, `EMAIL_FROM`, `APP_URL`
   - `NOTION_API_KEY`, `NOTION_TWEETS_DATABASE_ID`
   - `HEARTBEAT_EMAIL` (required for the 4:30 AM alert)
   - `LLM_PROVIDER_CHAIN=claude_code`, `CLAUDE_CODE_OAUTH_TOKEN`

5. Configure git push credentials for that clone (SSH key or fine-grained PAT with contents write). The runner sets committer identity with `git -c` / env vars: `ai-newsy-local[bot]`.

6. Keep the Mac awake on power adapter (System Settings → Energy → prevent automatic sleeping when display is off). `launchd` will catch up a missed 2:00 AM job at the next wake and the email will be late again.

7. Set the Mac timezone to Eastern (`America/New_York` or `America/Detroit`).

## Commands

```bash
cd ~/ai-newsy-digest
source .venv/bin/activate

# Prep + payload + dry-run send; no commit/push
python execution/run_local_digest.py --dry-run

# Real send to one address only; no commit/push
python execution/run_local_digest.py --test-email you@example.com

# Production: prep, Resend send, archive, push to main
python execution/run_local_digest.py

# 4:30 AM heartbeat
python execution/run_local_heartbeat.py

# Sunday cleanup
python execution/cleanup_old_articles.py
```

Logs from LaunchAgents should go to `~/Library/Logs/ai-newsy/`. Create that directory before loading the agents:

```bash
mkdir -p ~/Library/Logs/ai-newsy
```

## LaunchAgents

Example plists live in [`docs/launchd/`](launchd/). Edit the absolute paths to match your checkout and Python binary, then:

```bash
cp docs/launchd/*.plist ~/Library/LaunchAgents/
# Edit ProgramArguments paths inside each plist.
launchctl load ~/Library/LaunchAgents/me.ajmorris.ai-newsy.digest.plist
launchctl load ~/Library/LaunchAgents/me.ajmorris.ai-newsy.heartbeat.plist
launchctl load ~/Library/LaunchAgents/me.ajmorris.ai-newsy.cleanup.plist
```

| Agent | Local time | Script |
| --- | --- | --- |
| `me.ajmorris.ai-newsy.digest` | 02:00 daily | `execution/run_local_digest.py` |
| `me.ajmorris.ai-newsy.heartbeat` | 04:30 daily | `execution/run_local_heartbeat.py` |
| `me.ajmorris.ai-newsy.cleanup` | 01:00 Sunday | `execution/cleanup_old_articles.py` |

Unload with `launchctl unload ~/Library/LaunchAgents/<name>.plist`.

## First morning checklist

1. Merge the PR that removes GitHub `schedule:` entries so Actions cannot race the mini.
2. Run `--dry-run`, then `--test-email` once.
3. Load the LaunchAgents.
4. Next morning, confirm `~/Library/Logs/ai-newsy/digest.log` shows a send and that `main` has `chore: persist sent digest for YYYY-MM-DD` plus the archive commit.

## Manual backup

If the mini is offline, run **Daily Digest Pipeline** from the Actions UI (`workflow_dispatch`). That path still respects the `digest_sends` claim and will not double-mail a day the mini already sent.
