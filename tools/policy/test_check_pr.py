import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("check_pr", Path(__file__).with_name("check_pr.py"))
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)

AGENT, OWNER, HEAD = "ai-subs-agent[bot]", cp.OWNER, "a" * 40


def f(name, status="modified", old=None):
    d = {"filename": name, "status": status}
    if old:
        d["previous_filename"] = old
    return d


def review(state, commit=HEAD, user=OWNER):
    return {"user": {"login": user}, "state": state, "commit_id": commit}


def test_app_change_by_agent_passes_file_rules():
    assert cp.file_violations([f("backend/services/jobs.py"), f("frontend/src/App.tsx", "added")], AGENT) == []


def test_agent_cannot_change_any_guard_path():
    for p in [".github/workflows/check.yml", "tools/policy/check_pr.py", "tools/agent-container/agent-checks.sh",
              "bin/agent", "tools/harness/stop_check.py", "tools/ratchets/baseline.json", "Makefile", "CLAUDE.md", "pytest.ini", "frontend/tsconfig.app.json", "frontend/package.json",
              ".claude/settings.json", "backend/evals/chat_cases.json", "infra/scripts/deploy_image.sh",
              "infra/terraform/iam.tf", "scripts/githooks/pre-commit"]:
        assert cp.file_violations([f(p)], AGENT), p
    assert cp.file_violations([f("ok.txt", "renamed", old=".github/workflows/deploy.yml")], AGENT)


def test_owner_may_change_guard_paths():
    assert cp.file_violations([f(".github/workflows/check.yml"), f("bin/agent")], OWNER) == []


def test_applied_migration_immutable_for_everyone():
    for status in ("modified", "removed", "renamed"):
        assert cp.file_violations([f("backend/sql/migrations/024_job_dedup_by_model.sql", status)], OWNER)


def test_new_migration_needs_rollback():
    m = "backend/sql/migrations/025_x.sql"
    assert cp.file_violations([f(m, "added")], AGENT)
    assert cp.file_violations([f(m, "added"), f("backend/sql/migrations/025_x_rollback.sql", "added")], AGENT) == []


def test_agent_cannot_remove_tests():
    assert cp.file_violations([f("backend/tests/test_job_security.py", "removed")], AGENT)
    assert cp.file_violations([f("frontend/src/a.test.tsx", "renamed", old="frontend/src/b.test.tsx")], AGENT)
    assert cp.file_violations([f("backend/tests/test_job_security.py", "modified")], AGENT) == []


def test_agent_pr_needs_owner_approval_on_exact_head():
    assert cp.approval_violations([], AGENT, HEAD)
    assert cp.approval_violations([review("APPROVED")], AGENT, HEAD) == []
    assert cp.approval_violations([review("APPROVED", commit="b" * 40)], AGENT, HEAD), "stale approval must not count"
    assert cp.approval_violations([review("APPROVED"), review("CHANGES_REQUESTED")], AGENT, HEAD)
    assert cp.approval_violations([review("APPROVED"), review("DISMISSED")], AGENT, HEAD)
    assert cp.approval_violations([review("APPROVED", user=AGENT)], AGENT, HEAD), "self-approval must not count"
    assert cp.approval_violations([review("APPROVED"), review("COMMENTED")], AGENT, HEAD) == []


def test_owner_pr_needs_no_review():
    assert cp.approval_violations([], OWNER, HEAD) == []


def test_main_reports_and_exits(tmp_path, capsys):
    files = tmp_path / "files.jsonl"
    files.write_text('{"filename": "Makefile", "status": "modified"}\n')
    reviews = tmp_path / "reviews.json"
    reviews.write_text("[]")
    assert cp.main(str(files), str(reviews), AGENT, HEAD) == 1
    out = capsys.readouterr().out
    assert "guard path" in out and "approving review" in out


RISK = """## Risk
- Impact: local config could load differently
- Verification: test_settings_sources.py and make check
- Rollback: revert and redeploy
- Reversibility: code-only
- Uncertainty: real backend/.env not exercised
"""
REVIEW = "## Review\n- R1 [should-fix] fixed: b07ac76 adds behaviour tests\n"


def af(name, patch="", changes=1, status="modified"):
    return {"filename": name, "status": status, "patch": patch, "changes": changes}


def test_agent_sensitive_pr_needs_title_risk_and_review():
    files = [af("backend/config.py")]
    found = cp.risk_violations(files, AGENT, "Load settings", "## Summary\nx")
    text = "\n".join(found)
    assert "[sensitive]" in text and "## Risk section is missing" in text and "## Review section is missing" in text
    assert all(v.startswith("risk sensitive (config and secrets loading") for v in found)
    assert cp.risk_violations(files, AGENT, "[sensitive] Load settings", RISK + REVIEW) == []


def test_sensitive_content_from_the_patch_counts():
    files = [af("backend/routers/video.py", patch='@@ -1 +1,2 @@\n+@router.get("/api/new")\n def x():')]
    assert any("[sensitive]" in v for v in cp.risk_violations(files, AGENT, "x", REVIEW))


def test_review_tier_needs_dispositions_not_none_run():
    files = [af("backend/main.py")]
    assert cp.risk_violations(files, AGENT, "x", "## Review\nnone run (Ordinary change)\n")
    assert cp.risk_violations(files, AGENT, "x", "## Review\nNo findings.\n") == []
    bad = "## Review\n- R1 [blocker] deferred: will do it later in another PR\n"
    assert any("can't be deferred" in v for v in cp.risk_violations(files, AGENT, "x", bad))


def test_ordinary_agent_pr_and_owner_pr_are_not_burdened():
    assert cp.risk_violations([af("frontend/src/utils/time.ts")], AGENT, "x", "") == []
    assert cp.risk_violations([af("backend/config.py")], OWNER, "x", "") == []
    malformed = "## Review\n- R1 (nit): no change needed\n"
    assert cp.risk_violations([af("frontend/src/utils/time.ts")], AGENT, "x", malformed)


def test_main_reads_pr_json_and_puts_fixable_violations_first(tmp_path, capsys):
    files = tmp_path / "files.jsonl"
    files.write_text(json.dumps(af("backend/config.py")) + "\n")
    reviews = tmp_path / "reviews.json"
    reviews.write_text("[]")
    pr = tmp_path / "pr.json"
    pr.write_text(json.dumps({"title": "x", "body": None}))
    assert cp.main(str(files), str(reviews), AGENT, HEAD, str(pr)) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("risk sensitive") and "approving review" in lines[-2]


def test_policy_loads_only_pure_rules():
    """The trusted check imports risk and prbody, never the git- and file-touching harness modules."""
    import subprocess
    import sys
    code = ("import importlib.util, sys; p = sys.argv[1]; s = importlib.util.spec_from_file_location('c', p); "
            "m = importlib.util.module_from_spec(s); s.loader.exec_module(m); "
            "print(sorted(n for n in ('ledger', 'gate', 'stop_check', 'subprocess') if n in sys.modules))")
    out = subprocess.run([sys.executable, "-I", "-c", code, str(Path(__file__).with_name("check_pr.py"))],
                         capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"


def test_invariant_tests_are_add_only_for_agents():
    inv = "backend/tests/invariants/test_ownership.py"
    assert cp.file_violations([f(inv, "added")], AGENT) == []
    for status in ("modified", "removed"):
        assert any("protected invariant test" in v for v in cp.file_violations([f(inv, status)], AGENT)), status
    assert cp.file_violations([f("backend/tests/x.py", "renamed", old=inv)], AGENT)
    assert cp.file_violations([f(inv, "modified")], OWNER) == []


MUT = cp.MUTATIONS
PYTEST = ["{python}", "-m", "pytest", "-q", "-p", "no:cacheprovider"]


def control(id_="c1", **over):
    m = {"id": id_, "file": "backend/routers/jobs.py", "find": "@require_auth\n", "replace": "",
         "test": PYTEST + ["backend/tests/invariants/test_ownership.py", "-k", "b_gets_404"], "why": "proves auth"}
    return {**m, **over}


def mutations(*controls):
    return json.dumps({"mutations": list(controls)})


def mv(base, head, author=AGENT, status="modified", old=None):
    return cp.mutation_violations([f(MUT, status, old)], author, base, head)


def test_agent_may_append_a_mutation_control():
    base = mutations(control("a"))
    assert cp.file_violations([f(MUT)], AGENT) == []
    assert mv(base, mutations(control("a"), control("b"))) == []


def test_agent_may_not_change_drop_or_reorder_existing_controls():
    base = mutations(control("a"), control("b"))
    for head in (mutations(control("a")),                                    # dropped
                 mutations(control("a"), control("b", find="other")),        # changed
                 mutations(control("b"), control("a")),                      # reordered
                 mutations(control("a"), control("c"), control("b"))):       # inserted before an existing one
        assert any("existing mutation control" in v for v in mv(base, head)), head


def test_removing_or_renaming_mutations_stays_a_guard_violation():
    for status, old in (("removed", None), ("renamed", None), ("renamed", "tools/ratchets/other.json")):
        assert any("guard path" in v for v in cp.file_violations([f(MUT, status, old)], AGENT)), (status, old)
    assert cp.file_violations([f("tools/ratchets/baseline.json")], AGENT), "only mutations.json is exempt"
    assert cp.file_violations([f("tools/ratchets/run_mutations.py")], AGENT)


def test_new_control_must_be_a_plain_pytest_run_of_a_test_file():
    base = mutations(control("a"))
    bad = [PYTEST[:3] + ["-p", "evil_plugin", "backend/tests/test_x.py"],
           ["sh", "-c", "grep -q x backend/routers/jobs.py"],
           PYTEST + ["backend/tests/../conftest.py"],
           PYTEST + ["frontend/src/x.test.ts"],
           PYTEST + ["-o", "addopts=-p evil", "backend/tests/test_x.py"],
           PYTEST + ["-k", "x"],                                             # no test file
           "pytest backend/tests/test_x.py"]
    for argv in bad:
        assert mv(base, mutations(control("a"), control("b", test=argv))), argv
    good = PYTEST + ["backend/tests/invariants/test_access_boundaries.py::test_b_cannot[retry]", "-x", "-rs"]
    assert mv(base, mutations(control("a"), control("b", test=good))) == []
    assert mv(base, mutations(control("a"), control("b", test=PYTEST + ["tools/ratchets/rules/test_polling.py"]))) == []


def test_new_control_shape_is_checked():
    base = mutations(control("a"))
    for m in (control("a"),                                   # duplicate of an existing id
              control("b", cwd="backend"),                    # cwd is owner-only
              control("b", find=["x", "y"]),                  # alternatives are owner-only
              control("b", replace="@require_auth\n"),        # no-op mutation
              control("b", why=" "),
              control("b", file="/etc/passwd"),
              control("b", file="backend/../tools/x.py"),
              "not-an-object"):
        assert mv(base, mutations(control("a"), m)), m
    assert mv(base, mutations(control("a"), control("b"), control("b")))


def test_mutations_judge_fails_closed():
    base = mutations(control("a"))
    assert mv(base, None) and mv(None, base), "a missing copy must not pass"
    assert any("not valid JSON" in v for v in mv(base, "{"))
    assert mv(base, json.dumps({"mutations": [], "extra": 1}))
    assert mv(base, json.dumps([]))


def test_owner_and_untouched_prs_skip_the_mutations_judge():
    assert mv(mutations(control("a")), mutations(), author=OWNER) == []
    assert cp.mutation_violations([f("backend/x.py")], AGENT, None, None) == []


def test_main_judges_mutations_from_the_two_files(tmp_path, capsys):
    files = tmp_path / "files.jsonl"
    files.write_text(json.dumps(f(MUT)) + "\n")
    reviews = tmp_path / "reviews.json"
    reviews.write_text(json.dumps([review("APPROVED")]))
    base, head = tmp_path / "base.json", tmp_path / "head.json"
    base.write_text(mutations(control("a")))
    head.write_text(mutations(control("a"), control("b")))
    assert cp.main(str(files), str(reviews), AGENT, HEAD, None, str(base), str(head)) == 0
    head.write_text(mutations())
    assert cp.main(str(files), str(reviews), AGENT, HEAD, None, str(base), str(head)) == 1
    assert cp.main(str(files), str(reviews), AGENT, HEAD, None, str(base), str(tmp_path / "missing.json")) == 1
    assert "existing mutation control" in capsys.readouterr().out


def test_real_mutations_file_has_the_shape_the_judge_expects():
    text = (Path(__file__).resolve().parents[1] / "ratchets/mutations.json").read_text()
    assert mv(text, text) == []


def test_pytest_config_that_would_reach_the_ratchet_run_is_guarded():
    """`pytest tools/ratchets/rules` also loads conftest.py and the nearest pytest config above it."""
    for p in ("conftest.py", "tools/conftest.py", "tools/pytest.ini", "tools/pyproject.toml", "tools/setup.cfg"):
        assert cp.file_violations([f(p, "added")], AGENT), p
    assert cp.file_violations([f("backend/tests/conftest.py", "added")], AGENT) == []
