#!/bin/bash
# Antigravity CLI (agy) PostToolUse hook (edit_file|write_file): fast lint after code edits.
# Always emits `{}` on stdout per agy's PostToolUse contract; writes lint failures to stderr.
set -u

parsed=$(python3 -c '
import json, sys
try:
    data = json.load(sys.stdin)
except Exception:
    data = {}
args = (data.get("toolCall") or {}).get("args") or {}
path = args.get("Path") or args.get("TargetFile") or ""
cwd = data.get("cwd") or ""
print(path)
print(cwd)
' 2>/dev/null)

file=$(printf '%s\n' "$parsed" | sed -n '1p')
cwd=$(printf '%s\n' "$parsed" | sed -n '2p')

case "$file" in
  *.py|*.ts|*.tsx|*.js|*.jsx) ;;
  *)
    echo '{}'
    exit 0
    ;;
esac

repo_root="${cwd:-$(cd "$(dirname "$0")/../.." && pwd)}"
cd "$repo_root" || { echo '{}'; exit 0; }

if ! out=$(make check-fast 2>&1); then
  echo "make check-fast failed after editing $file:" >&2
  echo "$out" | tail -40 >&2
fi

echo '{}'
exit 0
