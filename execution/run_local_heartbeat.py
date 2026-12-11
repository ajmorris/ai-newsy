#!/usr/bin/env python3
"""Local 4:30 AM America/New_York heartbeat for the Mac mini digest runner.

Pulls main, checks for today's production sent snapshot, and emails HEARTBEAT_EMAIL
through Resend when the snapshot is missing.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from dotenv import load_dotenv  # noqa: E402

from execution.check_digest_heartbeat import check_heartbeat  # noqa: E402
from execution.run_local_digest import git_pull_ff_only  # noqa: E402

load_dotenv(REPO_ROOT / ".env")


def send_missed_send_alert() -> None:
    recipient = os.environ.get("HEARTBEAT_EMAIL", "").strip()
    api_key = os.environ.get("RESEND_API_KEY", "").strip()
    sender = os.environ.get("EMAIL_FROM", "").strip()
    if not recipient or not api_key or not sender:
        raise SystemExit(
            "Set HEARTBEAT_EMAIL plus RESEND_API_KEY and EMAIL_FROM for heartbeat alerts"
        )
    body = json.dumps(
        {
            "from": f"AI Newsy <{sender}>",
            "to": [recipient],
            "subject": "AI Newsy missed digest send",
            "html": (
                "<p>No production send snapshot was recorded for today's digest. "
                "Check the Mac mini local digest run.</p>"
            ),
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        "https://api.resend.com/emails",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        print(f"Heartbeat alert status: {response.status}")


def run_local_heartbeat(
    *,
    repo_root: Path,
    skip_git_pull: bool = False,
    branch: str = "main",
    alert: bool = True,
) -> int:
    if not skip_git_pull:
        git_pull_ff_only(repo_root, branch=branch)
    snapshot_dir = repo_root / "data" / "digests" / "snapshots"
    message = check_heartbeat(snapshot_dir, datetime.now(timezone.utc))
    print(message)
    if message.startswith("OK:"):
        return 0
    if alert:
        send_missed_send_alert()
    return 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Local digest heartbeat for the Mac mini")
    parser.add_argument("--repo-root", default=str(REPO_ROOT))
    parser.add_argument("--branch", default="main")
    parser.add_argument("--skip-git-pull", action="store_true")
    parser.add_argument(
        "--no-alert",
        action="store_true",
        help="Only print the check result; do not email HEARTBEAT_EMAIL",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    return run_local_heartbeat(
        repo_root=Path(args.repo_root).resolve(),
        skip_git_pull=bool(args.skip_git_pull),
        branch=args.branch,
        alert=not bool(args.no_alert),
    )


if __name__ == "__main__":
    raise SystemExit(main())
