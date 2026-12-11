"""Unit tests for the Mac mini local heartbeat runner."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from execution.run_local_heartbeat import run_local_heartbeat


class LocalHeartbeatTests(unittest.TestCase):
    def test_ok_when_production_snapshot_exists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshots = root / "data" / "digests" / "snapshots"
            snapshots.mkdir(parents=True)
            # America/New_York date depends on "now"; write several nearby dates.
            for day in ("2026-12-10", "2026-12-11", "2026-12-12"):
                (snapshots / f"{day}.sent.json").write_text(
                    json.dumps(
                        {
                            "build_meta": {
                                "snapshot_meta": {
                                    "send_mode": "production",
                                    "send_completed_at": "2026-12-11T07:00:00Z",
                                }
                            }
                        }
                    ),
                    encoding="utf-8",
                )
            code = run_local_heartbeat(repo_root=root, skip_git_pull=True, alert=False)
            self.assertEqual(code, 0)

    def test_alert_on_missing_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data" / "digests" / "snapshots").mkdir(parents=True)
            with patch("execution.run_local_heartbeat.send_missed_send_alert") as alert:
                code = run_local_heartbeat(repo_root=root, skip_git_pull=True, alert=True)
            self.assertEqual(code, 1)
            alert.assert_called_once()


if __name__ == "__main__":
    unittest.main()
