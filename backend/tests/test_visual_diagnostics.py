import json

from evals.evaluate_visual_retrieval import jaccard, percentile, summarize, validate_case, window_hits
from services.chat.visual_diagnostics import VisualDiagnostics, time_clusters, temporal_spread


def test_time_clusters_merge_frames_from_the_same_moment():
    assert time_clusters([]) == 0
    assert time_clusters([100.0, 104.0, 112.0, 300.0, 301.0]) == 2
    assert time_clusters([300.0, 100.0, 200.0]) == 3
    assert temporal_spread([300.0, 100.0, 104.0]) == {"clusters": 2, "span_seconds": 200.0, "min_gap_seconds": 4.0}


def test_exclusions_ignore_non_positive_counts_and_log_dict_is_json():
    diag = VisualDiagnostics(eligible_frames=10)
    diag.exclude("duplicate", 0)
    diag.exclude("duplicate", -2)
    diag.exclude("not_selected", 3)
    diag.strategy("clip", 6, 4)
    diag.strategy("clip", 6, 1)
    assert diag.excluded == {"not_selected": 3}
    assert diag.strategies["clip"] == {"returned": 12, "added": 5, "calls": 2}
    logged = json.loads(json.dumps(diag.log_dict()))
    assert "pool_ids" not in logged and "selected_ids" not in logged


def _case(**overrides):
    case = {
        "name": "c1", "video_hash": "h", "user_id": "u", "question": "who swims?",
        "category": "visual_action", "expected_windows": [[100, 110]],
    }
    case.update(overrides)
    return case


def test_validate_case_rules():
    assert validate_case(_case()) == []
    assert validate_case(_case(category="nope"))
    assert validate_case(_case(expected_windows=[[10, 5]]))
    assert validate_case(_case(expected_windows=[]))
    assert validate_case(_case(expected_windows=[], category="insufficient_evidence")) == []
    assert validate_case(_case(user_id="REPLACE_ME"))
    assert validate_case(_case(prior_visual_ranges=[[1]]))


def test_window_hits_use_tolerance_per_window():
    assert window_hits([96.0, 500.0], [[100, 110], [200, 210]], 5.0) == [True, False]
    assert window_hits([], [[100, 110]], 5.0) == [False]


def test_summary_measures_repeats_across_paraphrases_and_follow_ups():
    def result(name, ids, hit=True, **extra):
        base = {
            "name": name, "category": "visual_action", "hit": hit, "window_recall": 1.0 if hit else 0.0,
            "selected_ids": ids, "distinct_moments": len(ids), "captioned_selected": 1,
            "captioned_pool": 2, "pool_size": 4, "latency_ms": 100.0, "diagnostics": {"vision_calls": 0},
            "paraphrase_group": None, "must_differ_from": None,
        }
        base.update(extra)
        return base

    summary = summarize([
        result("a", ["1", "2"], paraphrase_group="g"),
        result("b", ["2", "3"], hit=False, paraphrase_group="g"),
        result("c", ["2", "4"], must_differ_from="a"),
    ], {})
    assert summary["hit_rate"] == 2 / 3
    assert summary["paraphrase_overlap_mean"] == jaccard(["1", "2"], ["2", "3"]) == 1 / 3
    assert summary["follow_up_repeated_frames_mean"] == 1
    assert summary["captioned_share_selected"] == 3 / 6
    assert summary["captioned_share_pool"] == 6 / 12
    assert percentile([5.0, 1.0, 3.0], 50) == 3.0


def test_a_diagnostics_failure_never_raises_into_retrieval():
    diag = VisualDiagnostics()
    diag.record_selection([{"metadata": {"start": "not-a-number"}}])
    diag.caption_merge("caption", [{"similarity": "bad"}], 0, 0.3)
    assert diag.incomplete == "caption_merge: ValueError"
    assert diag.log_dict()["incomplete"] == "caption_merge: ValueError"
