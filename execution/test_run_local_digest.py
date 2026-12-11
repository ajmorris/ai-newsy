"""Unit tests for the Mac mini local digest runner."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from execution.run_local_digest import (
    DigestLock,
    commit_if_changes,
    run_local_digest,
    utc_digest_date,
    verify_canonical_payload,
    verify_sent_snapshot,
)


class UtcDigestDateTests(unittest.TestCase):
    def test_uses_utc_calendar_date(self) -> None:
        from datetime import datetime, timezone

        now = datetime(2026, 12, 11, 7, 0, tzinfo=timezone.utc)
        self.assertEqual(utc_digest_date(now), "2026-12-11")


class DigestLockTests(unittest.TestCase):
    def test_second_acquire_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "digest.lock"
            first = DigestLock(path)
            second = DigestLock(path)
            first.acquire()
            try:
                with self.assertRaises(SystemExit):
                    second.acquire()
            finally:
                first.release()


class PayloadVerificationTests(unittest.TestCase):
    def test_requires_intro_and_opinions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            digests = root / "data" / "digests"
            digests.mkdir(parents=True)
            path = digests / "2026-12-11.json"
            path.write_text(
                json.dumps(
                    {
                        "intro": "Hello",
                        "stories": [{"id": "a", "opinion": "Matters"}],
                        "tweet_headlines": [],
                        "community_headlines": [],
                    }
                ),
                encoding="utf-8",
            )
            verify_canonical_payload(root, "2026-12-11")

            path.write_text(json.dumps({"intro": "", "stories": []}), encoding="utf-8")
            with self.assertRaises(SystemExit):
                verify_canonical_payload(root, "2026-12-11")

    def test_sent_snapshot_allows_duplicate_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshots = root / "data" / "digests" / "snapshots"
            snapshots.mkdir(parents=True)
            (snapshots / "2026-12-11.status.json").write_text(
                json.dumps({"status": "duplicate_prevented"}),
                encoding="utf-8",
            )
            verify_sent_snapshot(root, "2026-12-11", dry_run=False, test_email=None)

    def test_sent_snapshot_required_for_production(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data" / "digests" / "snapshots").mkdir(parents=True)
            with self.assertRaises(SystemExit):
                verify_sent_snapshot(root, "2026-12-11", dry_run=False, test_email=None)


class RunLocalDigestFlowTests(unittest.TestCase):
    def test_dry_run_skips_archive_and_push(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            digests = root / "data" / "digests"
            digests.mkdir(parents=True)
            (digests / "2026-12-11.json").write_text(
                json.dumps(
                    {
                        "intro": "Intro",
                        "stories": [{"id": "1", "opinion": "Why"}],
                        "tweet_headlines": [],
                        "community_headlines": [],
                    }
                ),
                encoding="utf-8",
            )

            calls: list[list[str]] = []

            def fake_run(argv, *, cwd, env=None, check=True):
                calls.append(list(argv))

                class Result:
                    returncode = 0

                return Result()

            def fake_prep(repo_root: Path, python_bin: str) -> None:
                return None

            with patch("execution.run_local_digest.run_command", side_effect=fake_run), patch(
                "execution.run_local_digest.subprocess.run",
                side_effect=lambda *a, **k: type("R", (), {"returncode": 0})(),
            ), patch(
                "execution.run_local_digest.utc_digest_date",
                return_value="2026-12-11",
            ), patch(
                "execution.run_local_digest.ensure_email_dependencies",
            ), patch(
                "execution.run_local_digest.maybe_publish_cloudflare",
            ):
                code = run_local_digest(
                    repo_root=root,
                    dry_run=True,
                    skip_git_pull=True,
                    run_prep=fake_prep,
                )
            self.assertEqual(code, 0)
            joined = [" ".join(c) for c in calls]
            self.assertTrue(any("digest_payload.py" in line for line in joined))
            self.assertTrue(any("build_digest_markdown.py" in line for line in joined))
            self.assertFalse(any("build_web_archive.py" in line for line in joined))
            self.assertFalse(any(line.startswith("git push") for line in joined))

    def test_rss_failure_stops_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def failing_prep(repo_root: Path, python_bin: str) -> None:
                raise SystemExit("RSS prep failed; refusing to finalize. boom")

            with self.assertRaises(SystemExit) as ctx:
                run_local_digest(
                    repo_root=root,
                    dry_run=True,
                    skip_git_pull=True,
                    run_prep=failing_prep,
                )
            self.assertIn("RSS prep failed", str(ctx.exception))


class CommitIfChangesTests(unittest.TestCase):
    def test_no_files_returns_false(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertFalse(commit_if_changes(root, ["missing.json"], "msg"))


class ScheduleRemovalWiringTests(unittest.TestCase):
    def test_scheduled_workflows_lose_cron(self) -> None:
        repo = Path(__file__).resolve().parents[1]
        for name in (
            "digest_pipeline.yml",
            "digest_heartbeat.yml",
            "publish_web_archive.yml",
            "cleanup_old_articles.yml",
        ):
            text = (repo / ".github" / "workflows" / name).read_text(encoding="utf-8")
            self.assertNotIn("\nschedule:", text, name)
            self.assertIn("workflow_dispatch:", text, name)

    def test_local_runner_documented(self) -> None:
        repo = Path(__file__).resolve().parents[1]
        env_docs = (repo / "docs" / "ENVIRONMENT.md").read_text(encoding="utf-8")
        claude = (repo / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("run_local_digest.py", env_docs)
        self.assertIn("Mac mini", claude)


if __name__ == "__main__":
    unittest.main()
