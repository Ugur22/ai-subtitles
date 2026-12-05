"""The frame-check eval, offline: the real retrieval path (CLIP pool, fusion, selection, frame
check) with mocked frames and mocked yes/no answers, scored against the pass bar."""
from evals import evaluate_frame_check as ev
from services.chat import frame_check
from test_visual_retrieval_fusion import _clip_frame, _run_retrieval

USER, HASH = "alice", "video-hash-123"


def _case(name, category, windows, question):
    return {"name": name, "category": category, "user_id": USER, "video_hash": HASH,
            "question": question, "expected_windows": windows}


CASES = [
    # The police car is at 40-90 s; CLIP ranks three officers-only frames first.
    _case("P4 police car", "visual_action", [[40.0, 90.0]], "show me the police car"),
    # A one-thing question CLIP already gets right.
    _case("P1 the vault", "visual_action", [[10.0, 30.0]], "show me the vault"),
    # Absent: nothing in the video shows it.
    _case("A1 a helicopter", "insufficient_evidence", [], "show me the helicopter"),
]

# What the vision model answers per question, by frame id (frames not listed: unclear).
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

    assert rows["P4"]["baseline"]["hits"] == 3  # CLIP's six are 10-60 s
    assert rows["P4"]["checked"]["starts"] == [40.0, 50.0, 60.0, 70.0, 80.0, 90.0]
    assert rows["P4"]["checked"]["precision"] == 6 / 6
    assert rows["P1"]["checked"]["hits"] >= rows["P1"]["baseline"]["hits"] == 3
    assert rows["A1"]["checked"]["not_found"] and not rows["A1"]["baseline"]["not_found"]
    assert rows["P4"]["checked"]["correct_at_ranks_5_10"] == 5  # 50-90 s at ranks 5-9
    assert rows["P4"]["calls"] == 4
    assert abs(rows["P4"]["cost_usd"] - (3600 * 0.2 + 4 * 0.5) / 1e6) < 1e-12
    assert len(calls) == 3  # the checks ran only in the checked pass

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
    assert scored["precision"] == 1 / 6  # one frame shown: still divided by 6


def test_correct_frames_only_below_rank_4_give_a_false_not_found_the_bar_catches(monkeypatch):
    """The known limit of checking 4 frames (ADR 0006): when CLIP's top 4 are all wrong and the
    right frames sit at ranks 5-10, four definite no answers say not found."""
    async def all_no(video_hash, user_id, question, to_check, to_caption, timeout):
        planned = [frame_check.frame_id(r) for r in to_check]
        answers = dict.fromkeys(planned, False)
        return frame_check.FrameCheck(planned=planned, answers=answers, status=frame_check.verdict(planned, answers))

    monkeypatch.setattr(frame_check, "check_frames", all_no)
    case = _case("P4 police car", "visual_action", [[70.0, 90.0]], "show me the police car")
    report = ev.run([case], lambda c: _run_retrieval(monkeypatch, c["question"], _pool(), []), 6, 0.0)
    row = report["cases"][0]
    assert row["checked"]["not_found"] and row["checked"]["correct_at_ranks_5_10"] == 3
    status = {r["rule"]: r["status"] for r in report["pass_bar"]}
    assert status["no false not-found on present cases"] == "FAIL"
