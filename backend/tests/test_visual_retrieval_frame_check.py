import pytest

from services.chat import frame_check
from test_visual_retrieval_fusion import _clip_frame, _run_retrieval


def _pool():
    return [_clip_frame(10.0 * (i + 1), similarity=0.33 - 0.005 * i) for i in range(10)]


@pytest.fixture
def check(monkeypatch):
    calls = []

    def answer_with(answers, status=None, error=None):
        async def fake(video_hash, user_id, question, to_check, to_caption, timeout):
            calls.append({"question": question, "to_check": [frame_check.frame_id(r) for r in to_check],
                          "to_caption": [frame_check.frame_id(r) for r in to_caption]})
            if error:
                raise error
            planned = [frame_check.frame_id(r) for r in to_check]
            outcome = frame_check.FrameCheck(planned=planned, answers=dict(answers))
            outcome.status = status or frame_check.verdict(planned, outcome.answers)
            return outcome

        monkeypatch.setattr(frame_check, "check_frames", fake)

    return answer_with, calls


def _starts(result):
    return [s["start"] for s in result["visual_sources"]]


def test_yes_frames_lead_no_frames_are_dropped_and_refilled(monkeypatch, check):
    answer_with, calls = check
    answer_with({"clip-10": False, "clip-20": False, "clip-30": True, "clip-40": False})

    result = _run_retrieval(monkeypatch, "show me the police car", _pool(), [])

    assert calls[0]["to_check"] == ["clip-10", "clip-20", "clip-30", "clip-40"]
    assert _starts(result) == [30.0, 50.0, 60.0, 70.0, 80.0, 90.0]
    labels = [s["frame_check"] for s in result["visual_sources"]]
    assert labels == ["yes", None, None, None, None, None]
    assert result["visual_diagnostics"].excluded["frame_check_no"] == 3
    assert result.get("visual_evidence") is None


def test_three_no_and_one_unclear_keep_the_unclear_frame_and_never_say_not_found(monkeypatch, check):
    answer_with, _ = check
    answer_with({"clip-10": False, "clip-20": None, "clip-30": False, "clip-40": False})

    result = _run_retrieval(monkeypatch, "show me the police car", _pool(), [])

    assert result.get("visual_evidence") is None
    assert 20.0 in _starts(result)
    assert not {10.0, 30.0, 40.0} & set(_starts(result))
    assert len(_starts(result)) == 6


def test_four_definite_no_answers_show_the_unchecked_frames_with_a_not_found_note(monkeypatch, check):
    answer_with, _ = check
    answer_with({f"clip-{t}": False for t in (10, 20, 30, 40)})

    result = _run_retrieval(monkeypatch, "show me the police car", _pool(), [])

    assert result["visual_evidence"] == "not_found_in_checked"
    assert _starts(result) == [50.0, 60.0, 70.0, 80.0, 90.0, 100.0]
    assert all(s["frame_check"] is None for s in result["visual_sources"])
    assert len(result["image_paths"]) == 6 and result["followup_ranges"]
    assert result["visual_context"].startswith("Screenshot check: the 4 screenshots")
    assert "wasn't found in the frames checked" in result["visual_context"]
    assert "absent from the video" in result["visual_context"]
    assert "Screenshot 1 - Timestamp: 50.00s" in result["visual_context"]


def test_four_no_answers_with_nothing_unchecked_left_show_no_screenshots(monkeypatch, check):
    answer_with, _ = check
    answer_with({f"clip-{t}": False for t in (10, 20, 30, 40)})

    result = _run_retrieval(monkeypatch, "show me the police car", _pool()[:4], [])

    assert result["visual_evidence"] == "not_found_in_checked"
    for key in ("image_paths", "visual_sources", "image_results", "followup_ranges"):
        assert result[key] == []
    assert result["visual_context"].startswith("Screenshot check: the 4 screenshots")


def test_a_failing_check_keeps_todays_selection(monkeypatch, check):
    answer_with, _ = check
    answer_with({}, error=RuntimeError("boom"))
    result = _run_retrieval(monkeypatch, "show me the police car", _pool(), [])
    assert _starts(result) == [10.0, 20.0, 30.0, 40.0, 50.0, 60.0]
    assert result["visual_diagnostics"].frame_check["status"] == frame_check.UNCHECKED


@pytest.mark.parametrize("status", [frame_check.UNCHECKED, frame_check.FAILED])
def test_an_unchecked_or_failed_turn_keeps_todays_selection(monkeypatch, check, status):
    answer_with, _ = check
    answer_with({}, status=status)
    result = _run_retrieval(monkeypatch, "show me the police car", _pool(), [])
    assert _starts(result) == [10.0, 20.0, 30.0, 40.0, 50.0, 60.0]


def test_dialogue_questions_are_not_checked(monkeypatch, check):
    answer_with, calls = check
    answer_with({f"clip-{t}": False for t in (10, 20, 30, 40)})
    result = _run_retrieval(monkeypatch, "what did they say about the plan", _pool(), [])
    assert calls == []
    assert len(result["visual_sources"]) == 6


def test_captioned_frames_are_not_offered_for_captioning_and_ranks_are_recorded(monkeypatch, check):
    answer_with, calls = check
    answer_with({"clip-10": True})
    pool = _pool()
    pool[5]["caption"] = "Officers stand by a wall."
    result = _run_retrieval(monkeypatch, "show me the police car", pool, [])
    assert "clip-60" not in calls[0]["to_caption"]
    assert "clip-50" in calls[0]["to_caption"]
    assert result["visual_diagnostics"]._selection_rank_starts == [10.0 * (i + 1) for i in range(10)]
    assert "_selection_rank_starts" not in result["visual_diagnostics"].log_dict()


def test_a_frame_without_an_id_lowers_the_plan_so_it_can_never_be_not_found():
    face_tag = {"metadata": {"start": 5.0}, "source": "face_tag"}
    frames = [face_tag] + [{"metadata": {"image_embedding_id": f"f{i}", "start": 10.0 * i}} for i in (1, 2, 3)]
    planned = [i for i in (frame_check.frame_id(r) for r in frames) if i]
    assert len(planned) == 3
    assert frame_check.verdict(planned, dict.fromkeys(planned, False)) == frame_check.CHECKED


def test_after_a_not_found_check_the_unchecked_frames_are_labelled_not_checked(monkeypatch, check):
    answer_with, _ = check
    answer_with({f"clip-{t}": False for t in (10, 20, 30, 40)})

    result = _run_retrieval(monkeypatch, "show me the police car", _pool(), [])

    assert result["visual_evidence"] == "not_found_in_checked"
    assert [s["evidence_label"] for s in result["visual_sources"]] == ["Not checked"] * 6


def test_without_a_not_found_check_labels_are_unchanged(monkeypatch, check):
    answer_with, _ = check
    answer_with({"clip-10": False, "clip-20": False, "clip-30": True, "clip-40": False})

    result = _run_retrieval(monkeypatch, "show me the police car", _pool(), [])

    assert "Not checked" not in {s["evidence_label"] for s in result["visual_sources"]}
