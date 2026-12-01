#!/usr/bin/env python3
"""Antigravity CLI (agy) Stop hook adapter for `tools/harness/stop_check.py`.

Translates agy's Stop payload into the format expected by `tools/harness/stop_check.py`
and converts exit code 2 into `{"decision": "continue", "reason": "..."}` or
exit code 0 into `{"decision": "allow"}`.
"""

import json
import os
import subprocess
import sys

SKIP_REASONS = {
    "USER_CANCELED",
    "ERROR",
    "MAX_INVOCATIONS",
    "MAX_FORCED_INVOCATIONS",
    "MAX_TOKEN_BUDGET_EXCEEDED",
}


def emit(decision, reason=None):
    out = {"decision": decision}
    if reason:
        out["reason"] = reason
    print(json.dumps(out))


def main():
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        emit("allow")
        return 0

    if payload.get("terminationReason") in SKIP_REASONS:
        emit("allow")
        return 0

    cwd = payload.get("cwd") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    stop_script = os.path.join(repo_root, "tools", "harness", "stop_check.py")

    if not os.path.isfile(stop_script):
        emit("allow")
        return 0

    claude_payload = {
        "hook_event_name": "Stop",
        "session_id": payload.get("conversationId", ""),
        "cwd": cwd,
    }

    try:
        proc = subprocess.run(
            [sys.executable, "-I", stop_script],
            input=json.dumps(claude_payload),
            text=True,
            capture_output=True,
            cwd=cwd,
            timeout=290,
        )
    except Exception:
        emit("allow")
        return 0

    if proc.returncode == 2:
        reason = (proc.stderr or "make check failed; fix before finishing.").strip()
        emit("continue", reason)
        return 0

    emit("allow")
    return 0


if __name__ == "__main__":
    sys.exit(main())
