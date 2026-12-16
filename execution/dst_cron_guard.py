#!/usr/bin/env python3
"""Decide whether a dual-UTC GitHub cron should run for an America/New_York hour.

GitHub Actions ``schedule`` uses UTC only. Workflows that want a fixed Eastern
clock list both EST and EDT UTC hours, then skip the wrong slot with this
guard. ``workflow_dispatch`` and ``workflow_call`` always proceed.
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import Tuple


def utc_hour_for_ny_local_hour(local_hour: int, ny_offset: str) -> int:
    """Map an America/New_York wall-clock hour to the UTC hour for today's offset.

    ``ny_offset`` is ``date +%z`` output such as ``-0500`` (EST) or ``-0400`` (EDT).
    """
    if local_hour < 0 or local_hour > 23:
        raise ValueError(f"local_hour must be 0-23, got {local_hour}")
    raw = (ny_offset or "").strip()
    if len(raw) < 3 or raw[0] not in "+-" or not raw[1:3].isdigit():
        raise ValueError(f"ny_offset must look like -0500, got {ny_offset!r}")
    offset_hours = int(raw[1:3])
    if raw[0] == "-":
        return (local_hour + offset_hours) % 24
    return (local_hour - offset_hours) % 24


def wanted_cron_for_ny_hour(local_hour: int, ny_offset: str) -> str:
    """Return the ``m H * * *`` cron string for this NY hour under ``ny_offset``."""
    return f"0 {utc_hour_for_ny_local_hour(local_hour, ny_offset)} * * *"


def decide_should_run(
    event_name: str,
    schedule: str = "",
    local_hour: int = 0,
    ny_offset: str = "-0500",
) -> Tuple[bool, str]:
    """Return (should_run, reason) for a scheduled Eastern-hour workflow."""
    name = (event_name or "").strip()

    if name in ("workflow_dispatch", "workflow_call"):
        return True, f"Proceeding ({name})."

    if name == "schedule":
        wanted = wanted_cron_for_ny_hour(local_hour, ny_offset)
        triggered = (schedule or "").strip()
        if triggered == wanted:
            return True, (
                f"DST-correct cron slot for {local_hour:02d}:00 America/New_York "
                f"(wanted {wanted})."
            )
        return False, (
            f"Wrong DST cron slot for {local_hour:02d}:00 America/New_York "
            f"(wanted {wanted}, got {triggered or '(empty)'})."
        )

    return False, f"Unsupported event: {name or '(empty)'}."


def _write_github_output(should_run: bool) -> None:
    output_path = (os.getenv("GITHUB_OUTPUT") or "").strip()
    line = f"should_run={'true' if should_run else 'false'}"
    if output_path:
        with open(output_path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    else:
        print(line)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Guard dual-UTC crons for an America/New_York local hour"
    )
    parser.add_argument(
        "--event-name",
        required=True,
        help="github.event_name (schedule|workflow_dispatch|workflow_call|...)",
    )
    parser.add_argument(
        "--schedule",
        default="",
        help="github.event.schedule cron expression that fired",
    )
    parser.add_argument(
        "--local-hour",
        type=int,
        required=True,
        help="Target America/New_York hour (0-23)",
    )
    parser.add_argument(
        "--ny-offset",
        required=True,
        help="Current America/New_York offset from date +%%z (e.g. -0500)",
    )
    args = parser.parse_args(argv)

    should_run, reason = decide_should_run(
        args.event_name,
        schedule=args.schedule,
        local_hour=args.local_hour,
        ny_offset=args.ny_offset,
    )

    if should_run:
        print(f"Guard: proceeding. Reason: {reason}")
    else:
        print(f"Guard: skipping later jobs. Reason: {reason}")

    _write_github_output(should_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
