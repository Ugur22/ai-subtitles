from unittest.mock import Mock

import pytest

from evals.evaluate_retrieval import (
    DEFAULT_INDEX_CONFIG,
    INDEX_CONFIGS,
    main,
    run_case,
    transcript_embedding_service,
    validate_case,
)


def _case(**overrides):
    base = {
        "name": "case",
        "video_hash": "hash-1",
        "user_id": "user-1",
        "question": "why?",
        "expected_start_seconds": 100,
        "acceptable_window_seconds": 10,
    }
    base.update(overrides)
    return base


def _result(start):
    return {"metadata": {"start": start}}


@pytest.mark.parametrize("starts,passed", [
    pytest.param([105], True, id="inside-window"),
    pytest.param([200], False, id="outside-window"),
    pytest.param([500, 999, 101], True, id="one-hit-among-several"),
])
def test_a_case_passes_when_any_result_starts_inside_the_window(monkeypatch, starts, passed):
    monkeypatch.setattr(
        transcript_embedding_service, "search_transcript_chunks", Mock(return_value=[_result(t) for t in starts])
    )
    result = run_case(
        _case(expected_start_seconds=100, acceptable_window_seconds=10), top_k=5, index_config=DEFAULT_INDEX_CONFIG
    )
    assert result["passed"] is passed
    assert result["error"] is None


def test_run_case_passes_index_config_through_to_search(monkeypatch):
    search_mock = Mock(return_value=[_result(100)])
    monkeypatch.setattr(transcript_embedding_service, "search_transcript_chunks", search_mock)

    run_case(_case(), top_k=5, index_config="chunk_size_5")

    _, kwargs = search_mock.call_args
    assert kwargs["index_config"] == "chunk_size_5"
    assert kwargs["n_results"] == 5


def _without(field):
    case = _case()
    del case[field]
    return case


@pytest.mark.parametrize("case,named", [
    pytest.param(_case(video_hash="REPLACE_ME"), "REPLACE_ME", id="placeholder"),
    pytest.param(_without("user_id"), "user_id", id="missing-field"),
])
def test_invalid_case_names_the_problem(case, named):
    assert any(named in problem for problem in validate_case(case))


def test_valid_case_has_no_validation_problems():
    assert validate_case(_case()) == []


def test_retrieval_exception_does_not_prevent_later_cases(monkeypatch, tmp_path, capsys):
    def fake_search(video_hash, query, user_id, n_results=5, index_config=DEFAULT_INDEX_CONFIG):
        if video_hash == "broken":
            raise RuntimeError("Transcript chunk search failed")
        return [_result(100)]

    monkeypatch.setattr(transcript_embedding_service, "search_transcript_chunks", Mock(side_effect=fake_search))

    broken = _case(name="broken-case", video_hash="broken")
    ok = _case(name="ok-case")

    broken_result = run_case(broken, top_k=5, index_config=DEFAULT_INDEX_CONFIG)
    ok_result = run_case(ok, top_k=5, index_config=DEFAULT_INDEX_CONFIG)

    assert broken_result["passed"] is False
    assert "Transcript chunk search failed" in broken_result["error"]
    assert ok_result["passed"] is True
    assert ok_result["error"] is None


@pytest.mark.parametrize("result_start,exit_code", [
    pytest.param(9999, 1, id="a-case-fails"),
    pytest.param(100, 0, id="all-pass"),
])
def test_main_exit_code_reflects_the_cases(monkeypatch, tmp_path, result_start, exit_code):
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(
        '[{"name": "case", "video_hash": "hash-1", "user_id": "user-1", '
        '"question": "why?", "expected_start_seconds": 100, "acceptable_window_seconds": 10}]'
    )
    monkeypatch.setattr(
        transcript_embedding_service, "search_transcript_chunks", Mock(return_value=[_result(result_start)])
    )
    monkeypatch.setattr("sys.argv", ["evaluate_retrieval.py", "--allow-remote", "--cases", str(cases_path)])

    assert main() == exit_code


def test_main_fails_fast_on_invalid_case_without_calling_retrieval(monkeypatch, tmp_path):
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(
        '[{"name": "bad", "video_hash": "REPLACE_ME", "user_id": "user-1", '
        '"question": "why?", "expected_start_seconds": 100, "acceptable_window_seconds": 10}]'
    )
    search_mock = Mock(return_value=[_result(100)])
    monkeypatch.setattr(transcript_embedding_service, "search_transcript_chunks", search_mock)
    monkeypatch.setattr("sys.argv", ["evaluate_retrieval.py", "--allow-remote", "--cases", str(cases_path)])

    assert main() == 1
    search_mock.assert_not_called()


def test_main_defaults_index_config_to_baseline(monkeypatch, tmp_path):
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(
        '[{"name": "passes", "video_hash": "hash-1", "user_id": "user-1", '
        '"question": "why?", "expected_start_seconds": 100, "acceptable_window_seconds": 10}]'
    )
    search_mock = Mock(return_value=[_result(100)])
    monkeypatch.setattr(transcript_embedding_service, "search_transcript_chunks", search_mock)
    monkeypatch.setattr("sys.argv", ["evaluate_retrieval.py", "--allow-remote", "--cases", str(cases_path)])

    assert main() == 0
    _, kwargs = search_mock.call_args
    assert kwargs["index_config"] == DEFAULT_INDEX_CONFIG == "chunk_size_3"


def test_main_threads_index_config_flag_through_and_prints_summary(monkeypatch, tmp_path, capsys):
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(
        '[{"name": "passes", "video_hash": "hash-1", "user_id": "user-1", '
        '"question": "why?", "expected_start_seconds": 100, "acceptable_window_seconds": 10}]'
    )
    search_mock = Mock(return_value=[_result(100)])
    monkeypatch.setattr(transcript_embedding_service, "search_transcript_chunks", search_mock)
    monkeypatch.setattr(
        "sys.argv",
        ["evaluate_retrieval.py", "--allow-remote", "--cases", str(cases_path), "--top-k", "5", "--index-config", "chunk_size_5"],
    )

    assert main() == 0

    _, kwargs = search_mock.call_args
    assert kwargs["index_config"] == "chunk_size_5"

    out = capsys.readouterr().out
    assert f"Index config: chunk_size_5 (chunk_size={INDEX_CONFIGS['chunk_size_5']})" in out
    assert "Total cases: 1" in out
    assert "Hit@5:" in out
