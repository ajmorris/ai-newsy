#!/usr/bin/env python3
"""Run the daily digest pipeline on an always-on Mac mini.

Mirrors digest_pipeline.yml: prep (RSS required; Twitter/community best-effort),
finalize, Resend send, web archive, then one git push to main.

Use a dedicated clone (for example ~/ai-newsy-digest), not a dirty editor tree.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LOCK_PATH = REPO_ROOT / ".tmp" / "local-digest.lock"
GIT_AUTHOR_NAME = "ai-newsy-local[bot]"
GIT_AUTHOR_EMAIL = "ai-newsy-local[bot]@users.noreply.github.com"

def _load_env(repo_root: Path) -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(repo_root / ".env")


class DigestLock:
    """Exclusive file lock so a second 2:00 AM start cannot overlap."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._fd: Optional[int] = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fd = os.open(str(self.path), os.O_CREAT | os.O_RDWR, 0o644)
        try:
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(self._fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            os.close(self._fd)
            self._fd = None
            raise SystemExit(f"Another local digest run holds {self.path}") from exc
        os.write(self._fd, f"{os.getpid()} {datetime.now(timezone.utc).isoformat()}\n".encode())

    def release(self) -> None:
        if self._fd is None:
            return
        try:
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(self._fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._fd, fcntl.LOCK_UN)
        finally:
            os.close(self._fd)
            self._fd = None


def utc_digest_date(now: Optional[datetime] = None) -> str:
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc).date().isoformat()


def run_command(
    argv: Sequence[str],
    *,
    cwd: Path,
    env: Optional[dict] = None,
    check: bool = True,
) -> subprocess.CompletedProcess:
    print(f"+ {' '.join(argv)}", flush=True)
    result = subprocess.run(
        list(argv),
        cwd=str(cwd),
        env=env,
        check=False,
        text=True,
    )
    if check and result.returncode != 0:
        raise SystemExit(f"Command failed ({result.returncode}): {' '.join(argv)}")
    return result


def git_env() -> dict:
    env = os.environ.copy()
    env["GIT_AUTHOR_NAME"] = GIT_AUTHOR_NAME
    env["GIT_AUTHOR_EMAIL"] = GIT_AUTHOR_EMAIL
    env["GIT_COMMITTER_NAME"] = GIT_AUTHOR_NAME
    env["GIT_COMMITTER_EMAIL"] = GIT_AUTHOR_EMAIL
    return env


def git_pull_ff_only(repo_root: Path, branch: str = "main") -> None:
    run_command(["git", "fetch", "origin", branch], cwd=repo_root)
    run_command(["git", "checkout", branch], cwd=repo_root)
    run_command(["git", "pull", "--ff-only", "origin", branch], cwd=repo_root)


def ensure_email_dependencies(repo_root: Path) -> None:
    node_modules = repo_root / "emails" / "node_modules"
    if node_modules.is_dir():
        return
    run_command(["npm", "ci", "--prefix", "emails"], cwd=repo_root)


def verify_canonical_payload(repo_root: Path, digest_date: str) -> None:
    path = repo_root / "data" / "digests" / f"{digest_date}.json"
    if not path.is_file():
        raise SystemExit(f"Canonical digest payload missing for {digest_date}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    intro = str(payload.get("intro") or "").strip()
    if not intro:
        raise SystemExit(f"Digest intro is empty for {digest_date}")
    stories = list(payload.get("stories") or [])
    missing = [
        story.get("id", story.get("title", "unknown"))
        for story in stories
        if not str(story.get("opinion", "") or "").strip()
    ]
    if missing:
        raise SystemExit(
            "Digest invariant failed: every story must have a non-empty opinion "
            f"(Why it matters). Missing for: {missing!r}"
        )
    print(
        f"finalize verification for {digest_date}: "
        f"stories={len(stories)}, "
        f"tweet_headlines={len(payload.get('tweet_headlines') or [])}, "
        f"community_headlines={len(payload.get('community_headlines') or [])}",
        flush=True,
    )


def verify_sent_snapshot(repo_root: Path, digest_date: str, *, dry_run: bool, test_email: Optional[str]) -> None:
    if dry_run or test_email:
        return
    expected = repo_root / "data" / "digests" / "snapshots" / f"{digest_date}.sent.json"
    if expected.is_file():
        return
    status_file = repo_root / "data" / "digests" / "snapshots" / f"{digest_date}.status.json"
    if status_file.is_file() and "duplicate_prevented" in status_file.read_text(encoding="utf-8"):
        print("Digest was already sent. Continuing without a new snapshot.", flush=True)
        return
    raise SystemExit(f"Missing sent snapshot for {digest_date}")


def maybe_publish_cloudflare(repo_root: Path, digest_date: str, python_bin: str) -> None:
    if not os.getenv("CLOUDFLARE_PUBLISH_URL", "").strip():
        print("CLOUDFLARE_PUBLISH_URL unset; skipping Cloudflare publish.", flush=True)
        return
    run_command(
        [python_bin, "execution/publish_issue.py", "--digest-date", digest_date],
        cwd=repo_root,
    )


def commit_if_changes(repo_root: Path, paths: Sequence[str], message: str) -> bool:
    """Stage explicit paths and globs; commit only when the index changes."""
    to_add: list[str] = []
    for pattern in paths:
        matches = sorted(
            str(path.relative_to(repo_root))
            for path in repo_root.glob(pattern)
            if path.is_file()
        )
        if matches:
            to_add.extend(matches)
            continue
        candidate = repo_root / pattern
        if candidate.exists():
            to_add.append(pattern)
    # Deduplicate while preserving order.
    seen: set[str] = set()
    unique: list[str] = []
    for item in to_add:
        if item in seen:
            continue
        seen.add(item)
        unique.append(item)
    if not unique:
        print(f"No files for commit: {message}", flush=True)
        return False
    run_command(["git", "add", "--"] + unique, cwd=repo_root, env=git_env(), check=False)
    staged = run_command(
        ["git", "diff", "--cached", "--quiet"],
        cwd=repo_root,
        env=git_env(),
        check=False,
    )
    if staged.returncode == 0:
        print(f"No staged changes for: {message}", flush=True)
        return False
    run_command(["git", "commit", "-m", message], cwd=repo_root, env=git_env())
    return True


def push_with_retry(repo_root: Path, branch: str = "main", attempts: int = 2) -> None:
    for attempt in range(1, attempts + 1):
        result = run_command(
            ["git", "push", "origin", f"HEAD:{branch}"],
            cwd=repo_root,
            env=git_env(),
            check=False,
        )
        if result.returncode == 0:
            return
        if attempt >= attempts:
            raise SystemExit(
                "The email may already have been sent. Saving the digest on main failed."
            )
        print("Push rejected; pulling --ff-only and retrying once.", flush=True)
        run_command(["git", "pull", "--ff-only", "origin", branch], cwd=repo_root, env=git_env())


def run_prep_parallel(repo_root: Path, python_bin: str) -> None:
    def rss() -> str:
        run_command([python_bin, "execution/fetch_ai_news.py", "--limit", "10"], cwd=repo_root)
        run_command([python_bin, "-u", "execution/analyze_articles_single_pass.py"], cwd=repo_root)
        return "rss"

    def tweets() -> str:
        run_command([python_bin, "execution/generate_tweet_headlines.py"], cwd=repo_root)
        return "tweets"

    def community() -> str:
        run_command([python_bin, "execution/generate_community_headlines.py"], cwd=repo_root)
        return "community"

    jobs: dict = {
        "rss": rss,
        "tweets": tweets,
        "community": community,
    }
    errors: dict[str, BaseException] = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(fn): name for name, fn in jobs.items()}
        for future in as_completed(futures):
            name = futures[future]
            try:
                future.result()
                print(f"Prep stage ok: {name}", flush=True)
            except BaseException as exc:  # noqa: BLE001 - record and continue for soft stages
                errors[name] = exc
                print(f"Prep stage failed: {name}: {exc}", flush=True)

    if "rss" in errors:
        raise SystemExit(f"RSS prep failed; refusing to finalize. {errors['rss']}")
    for name in ("tweets", "community"):
        if name in errors:
            print(
                f"Continuing after {name} failure (finalize only requires RSS success).",
                flush=True,
            )


def run_parity_check(repo_root: Path, python_bin: str, digest_date: str) -> None:
    run_command(
        [
            python_bin,
            "execution/validate_digest_parity.py",
            "--digest-date",
            digest_date,
            "--snapshot-dir",
            "data/digests/snapshots",
            "--report",
            "parity-report.json",
        ],
        cwd=repo_root,
    )


def run_local_digest(
    *,
    repo_root: Path,
    dry_run: bool = False,
    test_email: Optional[str] = None,
    skip_git_pull: bool = False,
    skip_push: bool = False,
    branch: str = "main",
    python_bin: Optional[str] = None,
    lock_path: Optional[Path] = None,
    run_prep: Callable[[Path, str], None] = run_prep_parallel,
) -> int:
    python = python_bin or sys.executable
    _load_env(repo_root)
    lock = DigestLock(lock_path or (repo_root / ".tmp" / "local-digest.lock"))
    lock.acquire()
    try:
        if not skip_git_pull:
            git_pull_ff_only(repo_root, branch=branch)

        run_prep(repo_root, python)

        run_command([python, "execution/digest_payload.py"], cwd=repo_root)
        digest_date = utc_digest_date()
        verify_canonical_payload(repo_root, digest_date)
        maybe_publish_cloudflare(repo_root, digest_date, python)

        ensure_email_dependencies(repo_root)
        run_command(
            [python, "execution/build_digest_markdown.py", "--digest-date", digest_date],
            cwd=repo_root,
        )

        send_argv = [python, "execution/send_daily_email.py"]
        if dry_run:
            send_argv.append("--dry-run")
        if test_email:
            send_argv.extend(["--test-email", test_email])
        # Local production path sets GITHUB_EVENT_NAME so logs and claims are clear.
        send_env = os.environ.copy()
        send_env.setdefault("GITHUB_EVENT_NAME", "local")
        send_env.setdefault("GITHUB_RUN_ID", f"local-{int(time.time())}")
        send_env.setdefault("GITHUB_RUN_ATTEMPT", "1")
        print(f"+ {' '.join(send_argv)}", flush=True)
        send_result = subprocess.run(send_argv, cwd=str(repo_root), env=send_env, check=False, text=True)
        if send_result.returncode != 0:
            raise SystemExit(f"send_daily_email failed ({send_result.returncode})")
        verify_sent_snapshot(repo_root, digest_date, dry_run=dry_run, test_email=test_email)

        if dry_run or test_email:
            print("Dry-run/test mode: skipping archive commit and push.", flush=True)
            return 0

        run_command(
            [python, "execution/build_web_archive.py", "--use-canonical-fallback"],
            cwd=repo_root,
        )
        run_parity_check(repo_root, python, digest_date)

        if skip_push:
            print("skip_push set: leaving commits unpushed.", flush=True)
            return 0

        commit_if_changes(
            repo_root,
            [
                f"data/digests/{digest_date}.json",
                "data/digests/snapshots/*.sent.json",
                "data/digests/snapshots/*.status.json",
            ],
            f"chore: persist sent digest for {digest_date}",
        )
        commit_if_changes(
            repo_root,
            ["frontend/issues"],
            "chore: publish web issue archive",
        )
        push_with_retry(repo_root, branch=branch)
        return 0
    finally:
        lock.release()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run the AI Newsy digest on a local Mac mini")
    parser.add_argument(
        "--repo-root",
        default=str(REPO_ROOT),
        help="Dedicated digest checkout (default: this repository)",
    )
    parser.add_argument("--branch", default="main", help="Branch to pull and push")
    parser.add_argument("--dry-run", action="store_true", help="Prep + payload + dry-run send; no commit/push")
    parser.add_argument("--test-email", default=None, help="Send only to this address; skip commit/push")
    parser.add_argument("--skip-git-pull", action="store_true", help="Do not git pull before prep")
    parser.add_argument("--skip-push", action="store_true", help="Commit locally but do not push")
    parser.add_argument("--python", default=None, help="Python binary (default: current interpreter)")
    parser.add_argument(
        "--lock-path",
        default=None,
        help="Override lock file path (default: .tmp/local-digest.lock)",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    return run_local_digest(
        repo_root=Path(args.repo_root).resolve(),
        dry_run=bool(args.dry_run),
        test_email=args.test_email,
        skip_git_pull=bool(args.skip_git_pull),
        skip_push=bool(args.skip_push),
        branch=args.branch,
        python_bin=args.python,
        lock_path=Path(args.lock_path) if args.lock_path else None,
    )


if __name__ == "__main__":
    raise SystemExit(main())
