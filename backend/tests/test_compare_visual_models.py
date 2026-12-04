from evals.compare_visual_models import rank_metrics, summarize


def test_rank_metrics_counts_hits_in_the_top_k_and_the_first_hit_rank():
    starts = [10.0, 100.0, 200.0, 300.0, 400.0]
    scores = [0.9, 0.8, 0.7, 0.6, 0.5]
    metrics = rank_metrics(scores, starts, [[195.0, 205.0], [395.0, 405.0]], top_k=3, tolerance=0.0)
    assert metrics["top_starts"] == [10.0, 100.0, 200.0]
    assert metrics["hits_at_k"] == 1
    assert metrics["first_hit_rank"] == 3
    assert metrics["windows_found"] == 1
    assert metrics["top_score"] == 0.9


def test_rank_metrics_for_an_absent_case_reports_only_scores():
    metrics = rank_metrics([0.2, 0.3], [1.0, 2.0], [], top_k=6, tolerance=10.0)
    assert metrics["hits_at_k"] is None and metrics["first_hit_rank"] is None
    assert metrics["top_score"] == 0.3 and metrics["top_starts"] == [2.0, 1.0]


def test_summary_reports_precision_recall_and_whether_top_scores_separate():
    cases = [
        {"hits_at_k": 2, "first_hit_rank": 1, "top_score": 0.30},
        {"hits_at_k": 0, "first_hit_rank": 9, "top_score": 0.27},
        {"hits_at_k": None, "first_hit_rank": None, "top_score": 0.25},
    ]
    summary = summarize(cases, top_k=6)
    assert summary["precision_at_k"] == (2 / 6 + 0) / 2
    assert summary["recall_at_k"] == 0.5
    assert summary["mean_reciprocal_rank"] == (1 + 1 / 9) / 2
    assert summary["lowest_present_top"] == 0.27 and summary["highest_absent_top"] == 0.25
    assert summary["top_score_separates"] is True


def test_selection_metrics_runs_the_production_selection_at_each_diversity_weight():
    import numpy as np

    from evals.compare_visual_models import selection_metrics
    from services.chat import visual_retrieval

    # One matching scene (frames 10 s apart) scoring slightly above unrelated frames elsewhere.
    starts = [2000.0 + i * 10.0 for i in range(6)] + [500.0 * (i + 1) for i in range(6)]
    scores = [0.30 - i * 0.001 for i in range(6)] + [0.27] * 6
    ids = [f"f{i}" for i in range(12)]
    vectors = np.eye(12, dtype=np.float32)
    window = [[1990.0, 2060.0]]

    default = visual_retrieval._MMR_LAMBDA
    relevance_only = selection_metrics(scores, starts, ids, vectors, window, 6, 0.0, 1.0, 60)
    diverse = selection_metrics(scores, starts, ids, vectors, window, 6, 0.0, 0.5, 60)

    assert relevance_only["hits"] == 6 and relevance_only["moments"] == 1
    assert diverse["hits"] < relevance_only["hits"] and diverse["moments"] > 1
    assert visual_retrieval._MMR_LAMBDA == default  # restored after the sweep


def test_selection_summary_handles_only_absent_cases():
    from evals.compare_visual_models import summarize_selection

    summary = summarize_selection([{"hits": None, "moments": 6}], 6)
    assert summary["precision_at_k"] is None and summary["recall_at_k"] is None
    assert summary["mean_moments"] == 6


def test_score_percentiles_over_all_frames():
    from evals.compare_visual_models import score_percentiles

    pct = score_percentiles([i / 100 for i in range(100)])
    assert pct == {"p50": 0.5, "p90": 0.9, "p99": 0.99, "max": 0.99}
    assert score_percentiles([]) == {}



def _part_frames():
    """Frames 0-2 show one part strongly; frame 3 shows both parts, its second part weakly
    (a small stack of money): the whole phrase favours frame 0, a one-part frame."""
    import numpy as np

    whole = np.array([0.30, 0.25, 0.20, 0.27] + [0.18] * 6, dtype=np.float32)
    first = np.array([0.31, 0.30, 0.17, 0.28] + [0.18] * 6, dtype=np.float32)  # "people in jumpsuits"
    second = np.array([0.16, 0.17, 0.25, 0.21] + [0.15] * 6, dtype=np.float32)  # "money": lower everywhere
    return whole, np.stack([first, second], axis=1)


def test_part_scores_promote_the_frame_that_shows_every_part():
    import numpy as np

    from evals.compare_visual_models import combine_part_scores

    whole, parts = _part_frames()
    assert int(np.argmax(whole)) == 0
    for mode in ("min", "z", "blend"):
        assert int(np.argmax(combine_part_scores(whole, parts, mode))) == 3, mode


def test_z_scored_parts_judge_a_weak_word_against_its_own_scores_in_the_video():
    import numpy as np

    from evals.compare_visual_models import combine_part_scores

    # "people" scores ~0.22 on an ordinary frame, "money" ~0.15. Frame 0 shows only money
    # (people at an ordinary 0.22); frame 1 shows both, with a small stack of money (0.21).
    people = np.array([0.22, 0.28] + [0.22, 0.21, 0.23, 0.22, 0.21, 0.23], dtype=np.float32)
    money = np.array([0.26, 0.21] + [0.15, 0.14, 0.16, 0.15, 0.14, 0.16], dtype=np.float32)
    parts = np.stack([people, money], axis=1)
    whole = (people + money) / 2

    raw = combine_part_scores(whole, parts, "min")
    z = combine_part_scores(whole, parts, "z")
    # Raw: the money-only frame's ordinary people score (0.22) beats the both frame's weak
    # money score (0.21), because the two words sit on different scales.
    assert int(np.argmax(raw)) == 0
    # z: each word is judged against its own scores in the video, so the frame with both wins.
    assert int(np.argmax(z)) == 1


def test_a_question_with_one_part_keeps_todays_ranking():
    import numpy as np

    from evals.compare_visual_models import combine_part_scores

    whole = np.array([0.2, 0.3, 0.1], dtype=np.float32)
    none = np.zeros((3, 0), dtype=np.float32)
    assert np.allclose(combine_part_scores(whole, none, "min"), whole)
    for mode in ("z", "blend"):
        assert list(np.argsort(-combine_part_scores(whole, none, mode))) == [1, 0, 2]


def test_window_ranks_report_where_each_expected_frame_lands():
    from evals.compare_visual_models import window_ranks

    starts = [10.0, 100.0, 200.0, 300.0]
    scores = [0.9, 0.8, 0.7, 0.6]
    assert window_ranks(scores, starts, [[295.0, 305.0], [95.0, 105.0], [900.0, 910.0]], 0.0) == [4, 2, None]


def test_side_by_side_prints_a_line_per_model_with_the_margin():
    from evals.compare_visual_models import side_by_side

    def model(margin):
        return {
            "summary": {"top_score_separates": margin > 0, "separation_margin": margin},
            "selection": {"1.0": {"precision_at_k": 0.5, "cases": [
                {"name": "P2 jumpsuits", "hits": 3}, {"name": "A1 absent", "hits": None},
            ]}},
        }

    lines = side_by_side({"models": {"clip": model(-0.01), "clip-parts-z": model(0.4)}}, 6)
    assert len(lines) == 3
    assert "clip " in lines[1] and "margin=-0.01" in lines[1] and "[P2=3]" in lines[1]
    assert "clip-parts-z" in lines[2] and "separates=True" in lines[2] and "λ=1.0:0.50" in lines[2]
