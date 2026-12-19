#!/usr/bin/env python3
"""Standalone zero-dependency CLI bridge capturing agent sessions + git diff.

Modes:
  1. CLI Agent Mode (default): python bridge/interview_bridge.py <session_id> agy
  2. GUI IDE Watch Mode:       python bridge/interview_bridge.py <session_id> --watch
  3. Demo Replay Mode:         python bridge/interview_bridge.py <session_id> --replay
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")
TEST_CMD_RE = re.compile(r"\b(?:pytest|npm test|go test|cargo test)\b", re.IGNORECASE)
TEST_DONE_RE = re.compile(
    r"(?:=+\s*\d+\s+(?:passed|failed|error)|Tests:\s+\d+|\bok\s+\S+\s+\d+\.\d+s)",
    re.IGNORECASE,
)

# Embedded copy of the 3 seeded checkpoints so --replay works standalone with zero backend imports.
REPLAY_CHECKPOINTS: list[dict[str, str]] = [
    {
        "raw_transcript": (
            "User: Add Pydantic request validation to POST /tasks in app.py. "
            "Reject empty titles and enforce priority between 1 and 5.\n"
            "Agent: Added TaskCreate Pydantic model with min_length=1 on title and ge=1, le=5 on priority.\n"
            "Updated app.py with TaskCreate validation schema."
        ),
        "raw_diff": (
            "diff --git a/app.py b/app.py\n"
            "--- a/app.py\n"
            "+++ b/app.py\n"
            "@@ -1,8 +1,14 @@\n"
            " from fastapi import FastAPI\n"
            "+from pydantic import BaseModel, Field\n"
            "+\n"
            "+class TaskCreate(BaseModel):\n"
            "+    title: str = Field(..., min_length=1, max_length=120)\n"
            "+    priority: int = Field(..., ge=1, le=5)\n"
            " \n"
            "-def create_task(payload: dict):\n"
            "+def create_task(payload: TaskCreate):\n"
            "     return payload\n"
        ),
    },
    {
        "raw_transcript": (
            "User: Write pytest coverage in test_app.py for valid, empty, whitespace-only, and invalid priority payloads.\n"
            "Agent: Created 4 pytest cases in test_app.py.\n"
            "$ pytest -v\n"
            "test_app.py::test_create_valid_task PASSED\n"
            "test_app.py::test_reject_empty_title PASSED\n"
            "test_app.py::test_reject_whitespace_title FAILED\n"
            "test_app.py::test_reject_invalid_priority PASSED\n"
            "=== 3 passed, 1 failed in 0.21s ==="
        ),
        "raw_diff": (
            "diff --git a/test_app.py b/test_app.py\n"
            "--- a/test_app.py\n"
            "+++ b/test_app.py\n"
            "@@ -1,4 +1,16 @@\n"
            "+def test_create_valid_task(): assert True\n"
            "+def test_reject_empty_title(): assert True\n"
            "+def test_reject_whitespace_title(): assert False\n"
            "+def test_reject_invalid_priority(): assert True\n"
        ),
    },
    {
        "raw_transcript": (
            "User: Whitespace-only title passed min_length=1. Add a field validator and priority=0 test.\n"
            "Agent: Added @field_validator('title') to strip and reject blank titles.\n"
            "$ pytest -v\n"
            "=== 5 passed in 0.17s ==="
        ),
        "raw_diff": (
            "diff --git a/app.py b/app.py\n"
            "--- a/app.py\n"
            "+++ b/app.py\n"
            "@@ -5,2 +5,8 @@\n"
            "+    @field_validator('title')\n"
            "+    @classmethod\n"
            "+    def reject_blank_title(cls, value: str) -> str:\n"
            "+        if not value.strip(): raise ValueError('blank')\n"
            "+        return value.strip()\n"
        ),
    },
]


def strip_ansi(text: str) -> str:
    return ANSI_ESCAPE_RE.sub("", text)


def get_git_diff() -> str:
    try:
        proc = subprocess.run(
            ["git", "diff", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout
        proc2 = subprocess.run(
            ["git", "diff"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return proc2.stdout if proc2.returncode == 0 else ""
    except OSError:
        return ""


def diff_hash(diff_text: str) -> str:
    return hashlib.sha256(diff_text.encode("utf-8", errors="ignore")).hexdigest()


def post_checkpoint(
    server_url: str,
    session_id: str,
    raw_transcript: str,
    raw_diff: str,
) -> dict[str, object] | None:
    url = f"{server_url.rstrip('/')}/api/sessions/{session_id}/checkpoints"
    payload = json.dumps(
        {
            "raw_transcript": strip_ansi(raw_transcript),
            "raw_diff": raw_diff,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            facts = body.get("facts", {})
            print(
                f"[interview-bridge] synced checkpoint {body.get('checkpoint_id')} "
                f"(lines={facts.get('lines_changed', 0)}, tests={facts.get('tests_passed', 0)}/{facts.get('tests_run', 0)})",
                file=sys.stderr,
                flush=True,
            )
            return body
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        print(
            f"[interview-bridge] HTTP {exc.code} syncing checkpoint: {detail}",
            file=sys.stderr,
            flush=True,
        )
    except Exception as exc:
        print(
            f"[interview-bridge] Failed to sync checkpoint: {exc}",
            file=sys.stderr,
            flush=True,
        )
    return None


def run_replay(server_url: str, session_id: str, delay_seconds: float) -> int:
    print(
        f"[interview-bridge] Replaying {len(REPLAY_CHECKPOINTS)} seeded checkpoints to {server_url} (session={session_id})",
        file=sys.stderr,
        flush=True,
    )
    for idx, ckpt in enumerate(REPLAY_CHECKPOINTS, start=1):
        res = post_checkpoint(
            server_url,
            session_id,
            ckpt["raw_transcript"],
            ckpt["raw_diff"],
        )
        if res is None:
            return 1
        if idx < len(REPLAY_CHECKPOINTS) and delay_seconds > 0:
            time.sleep(delay_seconds)
    return 0


def _collect_agent_log_tails(offsets: dict[Path, int]) -> str:
    """Optionally tail recently updated logs in ~/.gemini/ and ~/.claude/projects/."""
    home = Path.home()
    roots = [home / ".gemini", home / ".claude" / "projects"]
    snippets: list[str] = []
    for root in roots:
        if not root.is_dir():
            continue
        try:
            candidates = sorted(
                (p for p in root.rglob("*.jsonl") if p.is_file()),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )[:2]
        except OSError:
            continue
        for path in candidates:
            try:
                size = path.stat().st_size
                prev = offsets.get(path, size)
                if size > prev:
                    with path.open("r", encoding="utf-8", errors="ignore") as fh:
                        fh.seek(prev)
                        chunk = fh.read(8192)
                    if chunk.strip():
                        snippets.append(chunk)
                offsets[path] = size
            except OSError:
                continue
    return "\n".join(snippets)


def run_watch(server_url: str, session_id: str, poll_seconds: float = 3.0) -> int:
    print(
        f"[interview-bridge] Watching git diff every {poll_seconds:.1f}s for session={session_id}. Press Ctrl+C to stop.",
        file=sys.stderr,
        flush=True,
    )
    last_hash = diff_hash(get_git_diff())
    log_offsets: dict[Path, int] = {}
    try:
        while True:
            time.sleep(poll_seconds)
            current_diff = get_git_diff()
            current_hash = diff_hash(current_diff)
            log_chunk = _collect_agent_log_tails(log_offsets)
            if current_hash != last_hash or log_chunk.strip():
                last_hash = current_hash
                threading.Thread(
                    target=post_checkpoint,
                    args=(server_url, session_id, log_chunk, current_diff),
                    daemon=True,
                ).start()
    except KeyboardInterrupt:
        print("\n[interview-bridge] Stopped watch mode.", file=sys.stderr)
        return 0


def run_cli_agent(server_url: str, session_id: str, command: list[str]) -> int:
    """Wrap a CLI coding agent (PTY on POSIX, pipe fallback on Windows)."""
    buffer_lock = threading.Lock()
    transcript_buffer: list[str] = []
    last_output_ts = [time.monotonic()]
    last_hash = [diff_hash(get_git_diff())]
    stop_event = threading.Event()

    def _flush_checkpoint(reason: str) -> None:
        with buffer_lock:
            transcript = "".join(transcript_buffer)
            transcript_buffer.clear()
        current_diff = get_git_diff()
        current_hash = diff_hash(current_diff)
        if not transcript.strip() and current_hash == last_hash[0]:
            return
        last_hash[0] = current_hash
        if reason:
            print(f"[interview-bridge] Trigger: {reason}", file=sys.stderr, flush=True)
        threading.Thread(
            target=post_checkpoint,
            args=(server_url, session_id, transcript, current_diff),
            daemon=True,
        ).start()

    def _monitor() -> None:
        while not stop_event.is_set():
            time.sleep(1.5)
            current_hash = diff_hash(get_git_diff())
            if current_hash != last_hash[0]:
                _flush_checkpoint("git diff changed")
                continue
            with buffer_lock:
                has_data = bool("".join(transcript_buffer).strip())
            if has_data and (time.monotonic() - last_output_ts[0]) >= 6.0:
                _flush_checkpoint("idle after agent turn")

    monitor_thread = threading.Thread(target=_monitor, daemon=True)
    monitor_thread.start()

    exit_code = 0
    try:
        if os.name == "posix":
            import pty
            import select

            master_fd, slave_fd = pty.openpty()
            proc = subprocess.Popen(
                command,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                close_fds=True,
            )
            os.close(slave_fd)
            stdin_fd = sys.stdin.fileno()
            while proc.poll() is None:
                readable, _, _ = select.select([master_fd, stdin_fd], [], [], 0.2)
                if master_fd in readable:
                    try:
                        chunk = os.read(master_fd, 4096)
                    except OSError:
                        break
                    if not chunk:
                        break
                    os.write(sys.stdout.fileno(), chunk)
                    text = chunk.decode("utf-8", errors="ignore")
                    with buffer_lock:
                        transcript_buffer.append(text)
                    last_output_ts[0] = time.monotonic()
                    if TEST_DONE_RE.search(strip_ansi(text)):
                        _flush_checkpoint("test command finished")
                if stdin_fd in readable:
                    user_bytes = os.read(stdin_fd, 1024)
                    if user_bytes:
                        os.write(master_fd, user_bytes)
                        user_text = user_bytes.decode("utf-8", errors="ignore")
                        with buffer_lock:
                            transcript_buffer.append(f"User: {user_text}" if user_text.endswith("\n") else user_text)
                        if TEST_CMD_RE.search(user_text):
                            last_output_ts[0] = time.monotonic()
            os.close(master_fd)
            exit_code = proc.wait()
        else:
            print(
                "[interview-bridge] Running in Windows subprocess mode (PTY unavailable).",
                file=sys.stderr,
                flush=True,
            )
            proc = subprocess.Popen(
                command,
                stdin=sys.stdin,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                sys.stdout.write(line)
                sys.stdout.flush()
                with buffer_lock:
                    transcript_buffer.append(line)
                last_output_ts[0] = time.monotonic()
                if TEST_DONE_RE.search(strip_ansi(line)):
                    _flush_checkpoint("test command finished")
            exit_code = proc.wait()
    finally:
        stop_event.set()
        _flush_checkpoint("session exit")
        time.sleep(0.3)

    return exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Zero-friction local capture bridge for Agent-Assisted Coding Interviews."
    )
    parser.add_argument("session_id", help="Interview session ID (e.g. demo-session-1)")
    parser.add_argument(
        "--server",
        default=os.environ.get("INTERVIEW_API_URL", "http://127.0.0.1:8080"),
        help="Backend API base URL (default: $INTERVIEW_API_URL or http://127.0.0.1:8080)",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="GUI IDE mode: poll git diff every 3s and tail local agent logs",
    )
    parser.add_argument(
        "--replay",
        action="store_true",
        help="Demo safety mode: stream 3 seeded checkpoints to the server",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=2.0,
        help="Delay in seconds between checkpoints in --replay mode (default: 2.0)",
    )
    args, remainder = parser.parse_known_args(argv)

    if args.replay:
        return run_replay(args.server, args.session_id, args.delay)
    if args.watch:
        return run_watch(args.server, args.session_id)

    cmd = list(remainder)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        print(
            "Error: Provide a CLI agent command (e.g. agy), or pass --watch / --replay.",
            file=sys.stderr,
        )
        return 2
    return run_cli_agent(args.server, args.session_id, cmd)


if __name__ == "__main__":
    raise SystemExit(main())
