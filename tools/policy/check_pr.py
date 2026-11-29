#!/usr/bin/env python3
"""Trusted static PR policy. Runs from main's revision (.github/workflows/policy.yml) and reads the PR only as
data: the files API list and the reviews API list. Stdlib only; never imports or executes anything from the PR.

Usage: check_pr.py <files.jsonl> <reviews.json> <author-login> <head-sha> [<pr.json> [<base-mutations.json>
       <head-mutations.json>]]
Exit 1 with one line per violation. The two mutations files are main's tools/ratchets/mutations.json and the PR
head's copy (fetched as data); they are read only when the PR changes that file.

Agent PRs are also judged by risk (tools/harness/risk.py and prbody.py, pure rules from main like this file; neither
touches git or the filesystem): review and sensitive changes
need a well-formed ## Review section (a disposition per finding, no deferred blocker), sensitive ones also
[sensitive] in the title and a complete ## Risk section. This checks the form of what the owner will read,
not that a review really happened; the owner's approval of the exact commit stays the decision.
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "harness"))
import prbody  # noqa: E402
import risk  # noqa: E402

OWNER = "Ugur22"
MIGRATIONS = "backend/sql/migrations/"
# Paths that decide whether a change is acceptable, or how the agent is confined: only the owner changes them.
GUARD = re.compile(
    r"^(\.github/|tools/policy/|tools/agent-container/|tools/harness/|tools/ratchets/|(tools/)?conftest\.py$|tools/(pytest|tox)\.ini$|tools/(setup\.cfg|pyproject\.toml)$|bin/agent$|scripts/hooks/|scripts/githooks/|\.claude/|"
    r"skills/|\.agents/|infra/|Makefile$|CLAUDE\.md$|AGENTS\.md$|skills-lock\.json$|pytest\.ini$|"
    r"backend/ruff\.toml$|frontend/eslint\.config\.js$|frontend/tsconfig[^/]*\.json$|frontend/vite\.config\.ts$|"
    r"frontend/package\.json$|backend/evals/[^/]*cases[^/]*\.json$)"
)
TEST = re.compile(r"^backend/tests/.*\.py$|\.test\.tsx?$")
# Protected behavioural tests: agents may add files here, never change or remove one, so a later change can't
# weaken the test that guards it.
INVARIANTS = "backend/tests/invariants/"
# The one guard file agents may change, and only by appending: a new mutation control only adds proof, and CI's
# mutation-controls job proves it (the test passes, then fails under the mutation). Changing or dropping an existing
# control could stop it guarding the protection the same PR weakens, so that stays with the owner.
MUTATIONS = "tools/ratchets/mutations.json"
_CONTROL_KEYS = {"id", "file", "find", "replace", "test", "why"}
# A plain pytest run of a test file: no plugins (-p), no config overrides, no other executable.
_TEST_FILE = re.compile(r"^(backend/tests|tools/ratchets/rules)/([\w-]+/)*test_[\w-]+\.py(::\S+)?$")
_REPO_PATH = re.compile(r"^[\w-]+(\.[\w-]+)*(/[\w-]+(\.[\w-]+)*)*$")


def _is_mutations_append(f):
    return f["filename"] == MUTATIONS and f["status"] == "modified" and not f.get("previous_filename")


def file_violations(files, author):
    out = []
    added = {f["filename"] for f in files if f["status"] == "added"}
    for f in files:
        name, status, old = f["filename"], f["status"], f.get("previous_filename", "")
        if (name.startswith(MIGRATIONS) or old.startswith(MIGRATIONS)) and status != "added":
            out.append(f"{old or name}: applied migrations are immutable ({status}); add a new numbered migration")
        if name in added and name.startswith(MIGRATIONS) and name.endswith(".sql") and not name.endswith("_rollback.sql"):
            if name[:-4] + "_rollback.sql" not in added:
                out.append(f"{name}: needs {name[:-4]}_rollback.sql in the same PR")
        if author != OWNER and (GUARD.match(name) or GUARD.match(old)) and not _is_mutations_append(f):
            out.append(f"{name}: guard path; only {OWNER} may change it")
        if author != OWNER and TEST.search(old or name) and status in ("removed", "renamed"):
            out.append(f"{old or name}: test {status}; only {OWNER} may remove tests")
        if author != OWNER and (old or name).startswith(INVARIANTS) and status != "added":
            out.append(f"{old or name}: protected invariant test {status}; agents may add invariant tests, "
                       f"only {OWNER} may change them")
    return out


def _test_problem(argv):
    if not isinstance(argv, list) or not all(isinstance(a, str) for a in argv) or argv[:3] != ["{python}", "-m", "pytest"]:
        return '`test` must start with ["{python}", "-m", "pytest"]'
    rest, files, i = argv[3:], 0, 0
    while i < len(rest):
        a = rest[i]
        if a in ("-q", "-x", "-rs"):
            pass
        elif (a == "-p" and rest[i + 1:i + 2] == ["no:cacheprovider"]) or (a == "-k" and i + 1 < len(rest)):
            i += 1
        elif _TEST_FILE.match(a):
            files += 1
        else:
            return (f"`test` argument {a!r} is not allowed: only -q -x -rs, -k <expr>, -p no:cacheprovider and "
                    "test files under backend/tests/ or tools/ratchets/rules/")
        i += 1
    return None if files else "`test` names no test file"


def _control_problem(m, ids):
    if not isinstance(m, dict) or set(m) != _CONTROL_KEYS:
        return f"needs exactly the keys {', '.join(sorted(_CONTROL_KEYS))} (no cwd, no alternatives)"
    if not all(isinstance(m[k], str) for k in ("id", "file", "find", "replace", "why")):
        return "id, file, find, replace and why must be strings"
    if not (m["id"] and m["find"] and m["why"].strip()) or m["find"] == m["replace"]:
        return "id, find and why must be non-empty, and replace must differ from find"
    if m["id"] in ids:
        return "duplicate id"
    if not _REPO_PATH.match(m["file"]):
        return f"file {m['file']!r} is not a plain repository path"
    return _test_problem(m["test"])


def mutation_violations(files, author, base_text, head_text):
    """Agents may append controls to mutations.json; every control on main must stay, unchanged and in order."""
    touched = [f for f in files if MUTATIONS in (f["filename"], f.get("previous_filename"))]
    if author == OWNER or not touched or not _is_mutations_append(touched[0]):
        return []  # owner, untouched, or removed/renamed: file_violations already reports it as a guard path
    if base_text is None or head_text is None:
        return [f"{MUTATIONS}: changed, but the policy job could not read both versions"]
    try:
        base, head = json.loads(base_text), json.loads(head_text)
    except json.JSONDecodeError as e:
        return [f"{MUTATIONS}: not valid JSON ({e.msg} at line {e.lineno})"]
    if not isinstance(head, dict) or set(head) != set(base) or not isinstance(head.get("mutations"), list):
        return [f"{MUTATIONS}: must keep main's top-level shape {{\"mutations\": [...]}}"]
    old, new = base["mutations"], head["mutations"]
    if new[:len(old)] != old:
        return [f"{MUTATIONS}: an existing mutation control was changed, removed or reordered; agents may only "
                f"append new ones at the end (rebase onto main if {OWNER} added controls since)"]
    out, ids = [], {m.get("id") for m in old}
    for m in new[len(old):]:
        problem = _control_problem(m, ids)
        if problem:
            name = m.get("id") if isinstance(m, dict) else None
            out.append(f"{MUTATIONS}: new control {name!r}: {problem}")
        if isinstance(m, dict):
            ids.add(m.get("id"))
    return out


def approval_violations(reviews, author, head_sha):
    """A PR by anyone but the owner needs the owner's approval of the exact head commit; any later push
    produces a new head SHA, so the approval no longer counts."""
    if author == OWNER:
        return []
    latest = None
    for r in reviews:  # API order is chronological
        if (r.get("user") or {}).get("login") == OWNER and r.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest = r
    if latest is None or latest["state"] != "APPROVED":
        return [f"needs an approving review from {OWNER}"]
    if latest.get("commit_id") != head_sha:
        return [f"{OWNER}'s approval is for {latest.get('commit_id', '?')[:12]}, not the head {head_sha[:12]}; re-review"]
    return []


_STATUS = {"added": "A", "modified": "M", "removed": "D", "renamed": "R", "copied": "A", "changed": "M"}


def risk_files(files):
    """The files API entries in risk.classify_files() form; added lines come from the patch when GitHub sends one."""
    out = []
    for f in files:
        patch = f.get("patch") or ""
        out.append({"path": f["filename"], "old": f.get("previous_filename", ""),
                    "status": _STATUS.get(f.get("status"), "M"), "changes": f.get("changes", 0),
                    "added": [ln[1:] for ln in patch.splitlines() if ln.startswith("+") and not ln.startswith("+++")]})
    return out


def risk_violations(files, author, title, body):
    if author == OWNER:
        return []
    res = risk.classify_files(risk_files(files))
    why = "; ".join(res["reasons"][:3])
    return [f"risk {res['tier']} ({why}): {p}" for p in prbody.problems(res["tier"], title or "", body)]


def _read(path):
    return open(path).read() if path and os.path.isfile(path) else None


def main(files_path, reviews_path, author, head_sha, pr_path=None, base_mutations=None, head_mutations=None):
    files = [json.loads(line) for line in open(files_path) if line.strip()]
    reviews = json.load(open(reviews_path))
    pr = json.load(open(pr_path)) if pr_path else {}
    # Approval last: the first line becomes the status description, and it should name what the agent can fix.
    found = (file_violations(files, author)
             + mutation_violations(files, author, _read(base_mutations), _read(head_mutations))
             + risk_violations(files, author, pr.get("title", ""), pr.get("body") or "")
             + approval_violations(reviews, author, head_sha))
    for v in found:
        print(v)
    print(f"policy: author={author} head={head_sha[:12]} files={len(files)} violations={len(found)}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:8]))
