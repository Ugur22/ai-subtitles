from evals.compare_visual_models import fused_scores, rank_metrics, summarize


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


def test_fused_scores_average_clip_with_siglip_mapped_onto_the_clip_scale():
    import numpy as np

    clip = np.array([[0.30, 0.20], [0.24, 0.26]])
    siglip = np.array([[0.0, 0.1], [0.1, -0.02]])
    fused = fused_scores(clip, siglip, offset=0.2, slope=0.5, weight=0.5)
    assert np.allclose(fused, [[0.25, 0.225], [0.245, 0.225]])
    assert np.allclose(fused_scores(clip, siglip, 0.2, 0.5, weight=0.0), clip)
    assert np.allclose(fused_scores(clip, siglip, 0.2, 0.5, weight=1.0), 0.2 + 0.5 * siglip)
