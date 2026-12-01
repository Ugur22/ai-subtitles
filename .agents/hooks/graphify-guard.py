#!/usr/bin/env python3
"""Antigravity CLI (agy) PreToolUse adapter for `graphify hook-guard`.

Translates agy's camelCase PreToolUse JSON payload into Claude Code's format,
invokes `graphify hook-guard <mode>` if available, and emits agy's decision
contract (`{"decision": "allow"}` or `{"decision": "deny", "reason": "..."}`).
"""

import json
import os
import shutil
import subprocess
import sys

TOOL_MAP = {
    "run_command": "Bash",
    "grep_search": "Grep",
    "read_file": "Read",
    "find_by_name": "Glob",
}


def find_graphify():
    found = shutil.which("graphify")
    if found:
        return found
    candidate = os.path.expanduser("~/.local/bin/graphify")
    return candidate if os.path.isfile(candidate) and os.access(candidate, os.X_OK) else None


def to_claude_input(tool_name, args):
    if tool_name == "run_command":
        return {"command": args.get("CommandLine", "")}
    if tool_name == "read_file":
        return {"file_path": args.get("Path", "")}
    if tool_name == "grep_search":
        return {"pattern": args.get("Query", ""), "path": args.get("SearchPath", "")}
    if tool_name == "find_by_name":
        return {"pattern": args.get("Pattern", ""), "path": args.get("SearchDirectory", "")}
    return args


def emit(decision, reason=None):
    out = {"decision": decision}
    if reason:
        out["reason"] = reason
    print(json.dumps(out))


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "search"
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        emit("allow")
        return 0

    cwd = payload.get("cwd") or os.getcwd()
    graphify_bin = find_graphify()
    if not graphify_bin or not os.path.isfile(os.path.join(cwd, "graphify-out", "graph.json")):
        emit("allow")
        return 0

    tool_call = payload.get("toolCall") or {}
    agy_tool = tool_call.get("name", "")
    args = tool_call.get("args") or {}

    claude_payload = {
        "hook_event_name": "PreToolUse",
        "session_id": payload.get("conversationId", ""),
        "cwd": cwd,
        "tool_name": TOOL_MAP.get(agy_tool, agy_tool),
        "tool_input": to_claude_input(agy_tool, args),
    }

    try:
        proc = subprocess.run(
            [graphify_bin, "hook-guard", mode],
            input=json.dumps(claude_payload),
            text=True,
            capture_output=True,
            cwd=cwd,
            timeout=8,
        )
    except Exception:
        emit("allow")
        return 0

    if proc.returncode == 2:
        reason = (proc.stderr or proc.stdout or "Blocked by graphify hook-guard.").strip()
        emit("deny", reason)
        return 0

    stdout = (proc.stdout or "").strip()
    if stdout:
        try:
            data = json.loads(stdout)
            hook_out = data.get("hookSpecificOutput") or {}
            decision = hook_out.get("permissionDecision") or data.get("decision")
            if decision in ("deny", "block"):
                reason = (
                    hook_out.get("permissionDecisionReason")
                    or data.get("reason")
                    or "Blocked by graphify hook-guard."
                )
                emit("deny", reason)
                return 0
        except ValueError:
            pass

    emit("allow")
    return 0


if __name__ == "__main__":
    sys.exit(main())
