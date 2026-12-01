#!/usr/bin/env python3
"""Antigravity CLI (agy) PostToolUse adapter for `tools/harness/ledger.py`.

Translates agy's PostToolUse payload for `run_command` into the Claude Code
payload expected by `tools/harness/ledger.py`, without modifying `tools/harness/`.
"""

import json
import os
import re
import subprocess
import sys

MAKE_CHECK = re.compile(r"(^|[;&|(\s])make\s+(-\S+\s+)*check(\s|$|[;&|)])")


def main():
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        print("{}")
        return 0

    tool_call = payload.get("toolCall") or {}
    args = tool_call.get("args") or {}
    cmd = str(args.get("CommandLine") or "")

    if not MAKE_CHECK.search(cmd):
        print("{}")
        return 0

    cwd = payload.get("cwd") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    ledger_script = os.path.join(repo_root, "tools", "harness", "ledger.py")

    if os.path.isfile(ledger_script):
        error = payload.get("error")
        claude_payload = {
            "hook_event_name": "PostToolUseFailure" if error else "PostToolUse",
            "session_id": payload.get("conversationId", ""),
            "cwd": cwd,
            "tool_name": "Bash",
            "tool_input": {"command": cmd},
            "error": error or "",
        }
        try:
            subprocess.run(
                [sys.executable, "-I", ledger_script],
                input=json.dumps(claude_payload),
                text=True,
                capture_output=True,
                cwd=cwd,
                timeout=25,
            )
        except Exception:
            pass

    print("{}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
