"""Tests for America/New_York dual-UTC cron guard."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from execution.dst_cron_guard import (
    decide_should_run,
    main,
    utc_hour_for_ny_local_hour,
    wanted_cron_for_ny_hour,
)


REPO_ROOT = Path(__file__).resolve().parents[1]


class UtcHourMappingTests(unittest.TestCase):
    def test_evening_prep_22_est_and_edt(self) -> None:
        self.assertEqual(utc_hour_for_ny_local_hour(22, "-0500"), 3)
        self.assertEqual(utc_hour_for_ny_local_hour(22, "-0400"), 2)
        self.assertEqual(wanted_cron_for_ny_hour(22, "-0500"), "0 3 * * *")
        self.assertEqual(wanted_cron_for_ny_hour(22, "-0400"), "0 2 * * *")

    def test_morning_assemble_07_est_and_edt(self) -> None:
        self.assertEqual(utc_hour_for_ny_local_hour(7, "-0500"), 12)
        self.assertEqual(utc_hour_for_ny_local_hour(7, "-0400"), 11)
        self.assertEqual(wanted_cron_for_ny_hour(7, "-0500"), "0 12 * * *")
        self.assertEqual(wanted_cron_for_ny_hour(7, "-0400"), "0 11 * * *")

    def test_heartbeat_08_est_and_edt(self) -> None:
        self.assertEqual(utc_hour_for_ny_local_hour(8, "-0500"), 13)
        self.assertEqual(utc_hour_for_ny_local_hour(8, "-0400"), 12)
        self.assertEqual(wanted_cron_for_ny_hour(8, "-0500"), "0 13 * * *")
        self.assertEqual(wanted_cron_for_ny_hour(8, "-0400"), "0 12 * * *")


class DecideShouldRunTests(unittest.TestCase):
    def test_dispatch_and_call_always_run(self) -> None:
        ok, reason = decide_should_run("workflow_dispatch", local_hour=22)
        self.assertTrue(ok)
        self.assertIn("workflow_dispatch", reason)
        ok, reason = decide_should_run("workflow_call", local_hour=7)
        self.assertTrue(ok)
        self.assertIn("workflow_call", reason)

    def test_schedule_matches_wanted_slot(self) -> None:
        ok, reason = decide_should_run(
            "schedule",
            schedule="0 3 * * *",
            local_hour=22,
            ny_offset="-0500",
        )
        self.assertTrue(ok)
        self.assertIn("DST-correct", reason)

        ok, reason = decide_should_run(
            "schedule",
            schedule="0 2 * * *",
            local_hour=22,
            ny_offset="-0500",
        )
        self.assertFalse(ok)
        self.assertIn("Wrong DST", reason)

    def test_unsupported_event_blocks(self) -> None:
        ok, reason = decide_should_run("push", local_hour=7)
        self.assertFalse(ok)
        self.assertIn("Unsupported", reason)


class GuardCliTests(unittest.TestCase):
    def test_cli_writes_should_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "github_output"
            os.environ["GITHUB_OUTPUT"] = str(output)
            try:
                code = main(
                    [
                        "--event-name",
                        "schedule",
                        "--schedule",
                        "0 12 * * *",
                        "--local-hour",
                        "7",
                        "--ny-offset",
                        "-0500",
                    ]
                )
            finally:
                os.environ.pop("GITHUB_OUTPUT", None)
            self.assertEqual(code, 0)
            self.assertIn("should_run=true", output.read_text(encoding="utf-8"))


class WorkflowScheduleWiringTests(unittest.TestCase):
    def test_prep_and_assemble_have_expected_crons(self) -> None:
        workflows = REPO_ROOT / ".github" / "workflows"
        for name in (
            "prepare_digest_content.yml",
            "prepare_twitter_headlines.yml",
            "prepare_community_headlines.yml",
        ):
            text = (workflows / name).read_text(encoding="utf-8")
            self.assertIn("schedule:", text, name)
            self.assertIn("0 2 * * *", text, name)
            self.assertIn("0 3 * * *", text, name)
            self.assertIn("execution/dst_cron_guard.py", text, name)
            self.assertIn("--local-hour 22", text, name)

        pipeline = (workflows / "digest_pipeline.yml").read_text(encoding="utf-8")
        self.assertIn("0 11 * * *", pipeline)
        self.assertIn("0 12 * * *", pipeline)
        self.assertIn("--local-hour 7", pipeline)
        self.assertIn("run_prep", pipeline)
        # Scheduled assemble must not put skipped prep jobs in send's needs graph.
        self.assertIn("finalize-after-prep:", pipeline)
        self.assertIn("send-after-prep:", pipeline)
        self.assertRegex(
            pipeline,
            r"send:\n(?:.*\n)*?    if: \$\{\{ always\(\) && needs\.finalize\.result == 'success' \}\}",
        )
        # Morning finalize depends only on decide (not prep).
        self.assertRegex(
            pipeline,
            r"  finalize:\n    needs: \[decide\]\n",
        )

        heartbeat = (workflows / "digest_heartbeat.yml").read_text(encoding="utf-8")
        self.assertIn("0 12 * * *", heartbeat)
        self.assertIn("0 13 * * *", heartbeat)
        self.assertIn("--local-hour 8", heartbeat)
        self.assertIn("Skipping alert email", heartbeat)


if __name__ == "__main__":
    unittest.main()
