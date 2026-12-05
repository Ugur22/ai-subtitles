from evals import evaluate_frame_check as ev
from services.chat import frame_check
from test_visual_retrieval_fusion import _clip_frame, _run_retrieval

USER, HASH = "alice", "video-hash-123"


def _case(name, category, windows, question):
    return {"name": name, "category": category, "user_id": USER, "video_hash": HASH,
            "question": question, "expected_windows": windows}


CASES = [
    _case("P4 police car", "visual_action", [[40.0, 90.0]], "show me the police car"),
    _case("P1 the vault", "visual_action", [[10.0, 30.0]], "show me the vault"),
    _case("A1 a helicopter", "insufficient_evidence", [], "show me the helicopter"),
]

ANSWERS = {
    "show me the police car": {"clip-10": False, "clip-20": False, "clip-30": False, "clip-40": True},
    "show me the vault": {"clip-10": True, "clip-20": True, "clip-30": True, "clip-40": False},
    "show me the helicopter": {f"clip-{t}": False for t in (10, 20, 30, 40)},
}


def _pool():
    return [_clip_frame(10.0 * (i + 1), similarity=0.33 - 0.005 * i) for i in range(10)]


def test_the_eval_runs_the_full_path_and_scores_the_pass_bar(monkeypatch):
    from config import settings

    calls = []

    async def fake_check(video_hash, user_id, question, to_check, to_caption, timeout):
        if not settings.CHAT_FRAME_CHECK_ENABLED:
            return frame_check.FrameCheck(reason="disabled")
        planned = [frame_check.frame_id(r) for r in to_check]
        calls.append((question, planned))
        answers = {i: ANSWERS[question].get(i) for i in planned}
        outcome = frame_check.FrameCheck(planned=planned, answers=answers, checks=len(planned),
                                         input_tokens=900 * len(planned), output_tokens=len(planned))
        outcome.status = frame_check.verdict(planned, answers)
        return outcome

    monkeypatch.setattr(frame_check, "check_frames", fake_check)

    def retrieve(case):
        return _run_retrieval(monkeypatch, case["question"], _pool(), [])

    report = ev.run(CASES, retrieve, top_k=6, tolerance=0.0, price_in=0.2, price_out=0.5)
    rows = {r["code"]: r for r in report["cases"]}

    assert rows["P4"]["baseline"]["hits"] == 3
    assert rows["P4"]["checked"]["starts"] == [40.0, 50.0, 60.0, 70.0, 80.0, 90.0]
    assert rows["P4"]["checked"]["precision"] == 6 / 6
    assert rows["P1"]["checked"]["hits"] >= rows["P1"]["baseline"]["hits"] == 3
    assert rows["A1"]["checked"]["not_found"] and not rows["A1"]["baseline"]["not_found"]
    assert rows["P4"]["checked"]["correct_at_ranks_5_10"] == 5
    assert rows["P4"]["calls"] == 4
    assert abs(rows["P4"]["cost_usd"] - (3600 * 0.2 + 4 * 0.5) / 1e6) < 1e-12
    assert len(calls) == 3

    status = {r["rule"]: r["status"] for r in report["pass_bar"]}
    assert status == {
        "two-thing cases improve": "PASS",
        "absent cases come back not found": "PASS",
        "one-thing cases are not worse": "PASS",
        "no false not-found on present cases": "PASS",
    }
    assert report["summary"]["false_not_found"] == 0
    assert report["summary"]["absent_not_found"] == 1


def test_a_present_case_answered_not_found_fails_the_bar_and_precision_counts_dropped_frames():
    present = _case("P1 vault", "visual_action", [[0.0, 10.0]], "q")
    absent = _case("A2 dragon", "insufficient_evidence", [], "q")
    base = {"starts": [5.0], "hits": 1, "precision": 1 / 6, "not_found": False, "check": {},
            "correct_at_ranks_5_10": None}
    wrong = {**base, "hits": 0, "precision": 0.0, "not_found": True}
    rows = ev.compare([present, absent], [base, {**base, "hits": None}], [wrong, {**base, "hits": None}])
    status = {r["rule"]: (r["status"], r["failing"]) for r in ev.pass_bar(rows)}
    assert status["no false not-found on present cases"] == ("FAIL", ["P1 vault"])
    assert status["absent cases come back not found"] == ("FAIL", ["A2 dragon"])
    assert status["two-thing cases improve"] == ("n/a", [])

    vis = {"visual_sources": [{"start": 5.0}], "visual_diagnostics": None}
    scored = ev.score_run(present, vis, top_k=6, tolerance=0.0)
    assert scored["precision"] == 1 / 6


def test_correct_frames_only_below_rank_4_give_a_false_not_found_the_bar_catches(monkeypatch):
    async def all_no(video_hash, user_id, question, to_check, to_caption, timeout):
        planned = [frame_check.frame_id(r) for r in to_check]
        answers = dict.fromkeys(planned, False)
        return frame_check.FrameCheck(planned=planned, answers=answers, status=frame_check.verdict(planned, answers))

    monkeypatch.setattr(frame_check, "check_frames", all_no)
    case = _case("P4 police car", "visual_action", [[70.0, 90.0]], "show me the police car")
    report = ev.run([case], lambda c: _run_retrieval(monkeypatch, c["question"], _pool(), []), 6, 0.0)
    row = report["cases"][0]
    assert row["checked"]["not_found"] and row["checked"]["correct_at_ranks_5_10"] == 3
    assert row["checked"]["starts"] == [50.0, 60.0, 70.0, 80.0, 90.0, 100.0]
    assert row["checked"]["hits"] == 3
    status = {r["rule"]: r["status"] for r in report["pass_bar"]}
    assert status["no false not-found on present cases"] == "FAIL"


def _vis(starts, check=None, chosen=True):
    from services.chat.visual_diagnostics import VisualDiagnostics

    diag = VisualDiagnostics()
    diag.frame_check = check or {}
    if chosen:
        diag._chosen = [{"start": t, "reference": f"u/{t}.jpg"} for t in starts]
    return {"visual_sources": [], "visual_diagnostics": diag}


def test_frames_are_scored_as_selected_even_when_signing_dropped_them():
    case = _case("P1 vault", "visual_action", [[0.0, 30.0]], "show me the vault")
    scored = ev.score_run(case, _vis([10.0, 20.0, 50.0]), top_k=6, tolerance=0.0)
    assert (scored["starts"], scored["hits"]) == ([10.0, 20.0, 50.0], 2)


def test_preflight_spends_nothing_and_catches_an_empty_selection_or_a_failed_download():
    from config import settings

    calls = []

    def retrieve(case):
        calls.append(settings.CHAT_FRAME_CHECK_ENABLED)
        return _vis([10.0] if case["question"] == "ok" else [])

    ok = _case("P1 a", "visual_action", [[0.0, 1.0]], "ok")
    empty = _case("P1 b", "visual_action", [[0.0, 1.0]], "empty")
    assert ev.preflight([ok], retrieve, lambda ref, uid, vh: ref == "u/10.0.jpg") is None
    assert "empty" in ev.preflight([empty], retrieve, lambda *_: True)
    assert "download" in ev.preflight([ok], retrieve, lambda *_: False)
    assert calls == [False, False, False]


def test_the_run_stops_when_most_checks_return_no_answer_and_restores_settings():
    import pytest
    from config import settings

    failing = {"status": "failed", "checks": 4, "failed": 4}
    cases = [_case(f"P{i} x", "visual_action", [[0.0, 1.0]], "q") for i in range(5)]
    seen = []

    def retrieve(case):
        seen.append(settings.CHAT_FRAME_CHECK_TIMEOUT_SECONDS)
        return _vis([0.5], check=failing if settings.CHAT_FRAME_CHECK_ENABLED else {})

    before = (settings.CHAT_FRAME_CHECK_ENABLED, settings.CHAT_FRAME_CHECK_TIMEOUT_SECONDS)
    with pytest.raises(ev.EvalAborted, match="8 of 8"):
        ev.run(cases, retrieve, 6, 0.0, check_timeout=30.0)
    assert len(seen) == 5 + 2 and seen[-1] == 30.0
    assert (settings.CHAT_FRAME_CHECK_ENABLED, settings.CHAT_FRAME_CHECK_TIMEOUT_SECONDS) == before


def test_cost_is_unknown_when_the_provider_reported_no_usage():
    assert ev.cost({"input_tokens": 0, "output_tokens": 4, "calls_without_usage": 4}, 0.2, 0.5) is None
    assert ev.cost({"input_tokens": 1000, "output_tokens": 4, "calls_without_usage": 0}, 0.2, 0.5) == (200 + 2) / 1e6


def test_the_run_stops_when_no_case_was_checked_at_all():
    import pytest
    from config import settings

    cases = [_case(f"P{i} x", "visual_action", [[0.0, 1.0]], "q") for i in range(3)]
    unchecked = {"status": "unchecked", "reason": "no_saved_key", "checks": 0}

    def retrieve(case):
        return _vis([0.5], check=unchecked if settings.CHAT_FRAME_CHECK_ENABLED else {})

    with pytest.raises(ev.EvalAborted, match="no_saved_key"):
        ev.run(cases, retrieve, 6, 0.0)


def test_only_selects_cases_by_code():
    cases = [_case("P2 jumpsuits", "visual_action", [[0.0, 1.0]], "q"),
             _case("R1 pistol", "visual_action", [[0.0, 1.0]], "q"),
             _case("P1 gun", "visual_action", [[0.0, 1.0]], "q")]
    assert [c["name"] for c in ev.select_cases(cases, ["P2", "R1"])] == ["P2 jumpsuits", "R1 pistol"]
    assert ev.select_cases(cases, None) == cases


def test_three_wordings_can_be_compared_on_the_same_frames(monkeypatch):
    import llm_providers

    monkeypatch.setattr(llm_providers, "FRAME_CHECK_SYSTEM_PROMPT", llm_providers.FRAME_CHECK_SYSTEM_PROMPT)
    monkeypatch.setattr(frame_check, "check_prompt", frame_check.check_prompt)
    production = llm_providers.FRAME_CHECK_SYSTEM_PROMPT

    ev.use_check_prompt("current")
    assert llm_providers.FRAME_CHECK_SYSTEM_PROMPT == production
    ev.use_check_prompt("frame")
    assert llm_providers.FRAME_CHECK_SYSTEM_PROMPT == ev.FRAME_PROMPT_SYSTEM
    assert frame_check.check_prompt("q").startswith('The viewer is looking for: "q"')
    ev.use_check_prompt("strict")
    assert llm_providers.FRAME_CHECK_SYSTEM_PROMPT == ev.STRICT_PROMPT_SYSTEM
    assert frame_check.check_prompt("q").startswith('The viewer asked: "q"')


def test_hits_count_the_screenshot_sent_not_the_segment_start():
    from services.chat.visual_diagnostics import VisualDiagnostics

    diag = VisualDiagnostics()
    diag.record_chosen([{"metadata": {"start": 1995.8}, "screenshot_url": "screens/u/v/2003.21.jpg"}])
    diag.record_selection_ranks([{"metadata": {"start": 1995.8}, "screenshot_url": "screens/u/v/2003.21.jpg"}] * 6)
    case = _case("R1 pistol", "visual_action", [[2000.0, 2010.0]], "q")
    scored = ev.score_run(case, {"visual_sources": [], "visual_diagnostics": diag}, 6, 0.0)
    assert (scored["starts"], scored["hits"]) == ([2003.2], 1)
    assert scored["correct_at_ranks_5_10"] == 2
    early = _case("R1 pistol", "visual_action", [[1990.0, 1999.0]], "q")
    assert ev.score_run(early, {"visual_sources": [], "visual_diagnostics": diag}, 6, 0.0)["hits"] == 0


def test_per_frame_check_records_reach_the_report():
    case = _case("R1 pistol", "visual_action", [[0.0, 30.0]], "q")
    vis = _vis([10.0])
    vis["visual_diagnostics"]._frame_check_calls = [{"image_id": "f1", "kind": "check", "reply": "No"}]
    assert ev.score_run(case, vis, 6, 0.0)["calls"] == [{"image_id": "f1", "kind": "check", "reply": "No"}]
