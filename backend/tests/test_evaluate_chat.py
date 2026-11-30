"""
Pure unit tests for evals/evaluate_chat.py's standalone scoring functions and
validate_case -- no network, no LLM calls, no FastAPI TestClient, no
LOCAL_MODE. These functions are deliberately dependency-free so they can be
tested in isolation from the real chat endpoint.

Run: python -m pytest tests/test_evaluate_chat.py -q  (from backend/)
"""
import os
import sys
import json

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evals.evaluate_chat import (  # noqa: E402
    answer_terms_ok,
    citation_overlap,
    forbidden_claims_ok,
    parse_sse_stream,
    run_case,
    validate_case,
)


def _case(**overrides):
    base = {
        "id": "case",
        "video_hash": "hash-1",
        "user_id": "user-1",
        "question": "why?",
        "expected_answer": "because reasons",
        "required_terms": ["reasons"],
        "expected_time_range": {"start": 100.0, "end": 110.0},
    }
    base.update(overrides)
    return base


# --- citation_overlap ---------------------------------------------------

EXPECTED_RANGE = {"start": 100.0, "end": 110.0}


@pytest.mark.parametrize("sources,expected", [
    pytest.param([{"start": 102.0, "end": 105.0}], True, id="fully-inside"),
    pytest.param([{"start": 95.0, "end": 101.0}], True, id="partial-overlap"),
    pytest.param([{"start": 90.0, "end": 100.0}], True, id="touches-at-edge"),
    pytest.param([{"start": 200.0, "end": 210.0}], False, id="no-overlap"),
    pytest.param([], False, id="no-sources"),
    pytest.param([{"start": 0.0, "end": 1.0}, {"start": 105.0, "end": 106.0}], True, id="any-of-several"),
    pytest.param([{"start": None, "end": None}, {"start": 105.0, "end": 106.0}], True,
                 id="ignores-source-without-times"),
])
def test_citation_overlap(sources, expected):
    assert citation_overlap(sources, EXPECTED_RANGE) is expected


# --- answer_terms_ok ------------------------------------------------------

SPIRIT = ["Matthew", "the visiting spirit", "the wind spirit"]


@pytest.mark.parametrize("answer,required,expected", [
    pytest.param("Trust me, I saw you. I didn't see you at first.", ["saw you", "trust me"], True,
                 id="all-present"),
    pytest.param("Because people feel sorry for me.", ["sorry", "differently"], False, id="one-missing"),
    pytest.param("anything at all", [], True, id="none-required"),
    pytest.param("TRUFFLE was discovered by ACCIDENT, apparently.", ["accident", "truffle"], True,
                 id="case-insensitive"),
    pytest.param("The visiting spirit says the colonel was ashamed.", [SPIRIT, "ashamed"], True,
                 id="synonym-group-any-match"),
    pytest.param("Matthew says the colonel was ashamed.", [SPIRIT, "ashamed"], True,
                 id="synonym-group-literal-term"),
    pytest.param("SPEAKER_03 says the colonel was ashamed.", [SPIRIT, "ashamed"], False,
                 id="synonym-group-none-present"),
    pytest.param("The visiting spirit says the colonel was proud.", [["Matthew", "the visiting spirit"], "ashamed"],
                 False, id="synonym-group-still-needs-strict-terms"),
])
def test_answer_terms_ok(answer, required, expected):
    assert answer_terms_ok(answer, required) is expected


# --- forbidden_claims_ok ---------------------------------------------------


@pytest.mark.parametrize("answer,forbidden,expected", [
    pytest.param("any answer text", [], True, id="none-forbidden"),
    pytest.param("a scene about trust and honesty", ["cafeteria", "girlfriend"], True, id="absent"),
    pytest.param("a girlfriend confrontation scene", ["girlfriend"], False, id="present"),
    pytest.param("A CAFETERIA scene", ["cafeteria"], False, id="case-insensitive"),
])
def test_forbidden_claims_ok(answer, forbidden, expected):
    assert forbidden_claims_ok(answer, forbidden) is expected


# --- validate_case ----------------------------------------------------------


def _without(field):
    case = _case()
    del case[field]
    return case


@pytest.mark.parametrize("case", [
    pytest.param(_case(), id="base"),
    pytest.param(_case(what_must_not_be_claimed=["foo", "bar"]), id="with-what-must-not-be-claimed"),
    pytest.param(_case(required_terms=[["Matthew", "the visiting spirit"], "ashamed"]), id="synonym-group"),
])
def test_valid_case_has_no_validation_problems(case):
    assert validate_case(case) == []


@pytest.mark.parametrize("case,named", [
    pytest.param(_without("expected_answer"), "expected_answer", id="missing-field"),
    pytest.param(_case(question="REPLACE_ME"), "REPLACE_ME", id="placeholder"),
    pytest.param(_case(expected_time_range=[100, 110]), "expected_time_range", id="time-range-not-a-dict"),
    pytest.param(_case(expected_time_range={"start": 100.0}), "end", id="time-range-missing-key"),
    pytest.param(_case(expected_time_range={"start": "soon", "end": 110.0}), "expected_time_range.start",
                 id="time-range-not-numeric"),
    pytest.param(_case(what_must_not_be_claimed="not a list"), "what_must_not_be_claimed",
                 id="what-must-not-be-claimed-not-a-list"),
    pytest.param(_without("required_terms"), "required_terms", id="required-terms-missing"),
    pytest.param(_case(required_terms=[]), "required_terms", id="required-terms-empty"),
    pytest.param(_case(required_terms="not a list"), "required_terms", id="required-terms-not-a-list"),
    pytest.param(_case(required_terms=["ok", "  "]), "required_terms", id="required-terms-blank-string"),
    pytest.param(_case(required_terms=[[], "ashamed"]), "required_terms", id="required-terms-empty-group"),
    pytest.param(_case(required_terms=[["Matthew", "  "], "ashamed"]), "required_terms",
                 id="required-terms-blank-in-group"),
])
def test_invalid_case_names_the_problem(case, named):
    assert any(named in problem for problem in validate_case(case))


def test_non_dict_case_fails_validation():
    assert len(validate_case(["not", "a", "dict"])) == 1


# --- run_case top_k passthrough -----------------------------------------


class _FakeResponse:
    status_code = 200

    def json(self):
        return {"answer": "because reasons", "sources": []}


class _FakeClient:
    def __init__(self):
        self.last_payload = None

    def post(self, url, json):
        self.last_payload = json
        return _FakeResponse()


def test_run_case_includes_n_results_when_top_k_given():
    client = _FakeClient()
    run_case(_case(), client, provider=None, top_k=5)
    assert client.last_payload["n_results"] == 5


def test_run_case_omits_n_results_when_top_k_not_given():
    client = _FakeClient()
    run_case(_case(), client, provider=None)
    assert "n_results" not in client.last_payload


@pytest.mark.parametrize("origin", [
    "http://staging.example.com", "https://user:secret@example.com",
    "https://example.com/?token=secret", "https://example.com/api",
])
def test_authenticated_client_rejects_unsafe_origins(origin):
    from evals.evaluate_chat import _AuthenticatedHTTPClient

    with pytest.raises(ValueError):
        _AuthenticatedHTTPClient(origin, "session-secret")


def test_authenticated_client_sends_cookie_and_checks_session_owner(monkeypatch):
    import httpx
    from evals.evaluate_chat import _AuthenticatedHTTPClient

    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(200, json={"user_id": "user-1"})

    real_client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: real_client(
        transport=httpx.MockTransport(handle), **kwargs,
    ))
    client = _AuthenticatedHTTPClient("https://staging.example.com", "session-secret")
    try:
        client.verify_owner("user-1")
        with pytest.raises(ValueError, match="does not match"):
            client.verify_owner("user-2")
    finally:
        client.close()

    assert requests[0].url.path == "/api/auth/me"
    assert "auth_token=session-secret" in requests[0].headers["cookie"]


def test_chat_runner_rejects_wrong_owner_before_submitting_cases(monkeypatch, tmp_path, capsys):
    from evals import evaluate_chat

    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps([_case(user_id="other-user")]))
    monkeypatch.setenv("EVAL_BASE_URL", "https://staging.example.com")
    monkeypatch.setenv("EVAL_AUTH_TOKEN", "session-secret")
    monkeypatch.setenv("EVAL_USER_ID", "user-1")
    monkeypatch.setattr(sys, "argv", ["evaluate_chat.py", "--cases", str(cases)])
    monkeypatch.setattr(evaluate_chat, "_AuthenticatedHTTPClient", lambda *_args: pytest.fail("unexpected request"))

    assert evaluate_chat.main() == 1
    assert "session-secret" not in capsys.readouterr().out


def test_request_failures_do_not_store_session_material():
    class BrokenClient:
        def post(self, *_args, **_kwargs):
            raise RuntimeError("request failed with auth_token=session-secret")

    result = run_case(_case(), BrokenClient(), provider=None)
    assert result["passed"] is False
    assert result["error"] == "Request failed (RuntimeError)"


# --- SSE / --stream mode --------------------------------------------------


def _sse_lines(events):
    lines = []
    for event in events:
        lines.append(f"data: {json.dumps(event)}")
        lines.append("")
    return lines


def test_parse_sse_stream_assembles_tokens_sources_tool_calls_and_handles_reset():
    lines = [
        ": keepalive",
        *_sse_lines([
            {"type": "phase", "phase": "planning", "label": "Planning lookups"},
            {
                "type": "sources",
                "sources": [{"start": 102.0, "end": 105.0, "text": "hit"}],
                "tool_calls": [{"name": "read_transcript", "label": "Reading transcript 00:01:40-00:01:50"}],
            },
            {"type": "token", "content": "partial"},
            {"type": "reset"},
            {"type": "token", "content": "because "},
            {"type": "token", "content": "reasons"},
            {"type": "done", "provider_used": "grok", "video_hash": "hash-1"},
        ]),
    ]
    parsed = parse_sse_stream(lines)
    assert parsed == {
        "answer": "because reasons",
        "sources": [{"start": 102.0, "end": 105.0, "text": "hit"}],
        "provider_used": "grok",
        "tool_calls": [{"name": "read_transcript", "label": "Reading transcript 00:01:40-00:01:50"}],
    }


def test_parse_sse_stream_reports_safe_error_without_leaking_details():
    lines = _sse_lines([
        {"type": "error", "code": "rate_limited", "detail": "secret auth_token=xyz"},
    ])
    parsed = parse_sse_stream(lines)
    assert parsed == {"error": "Stream error (rate_limited)"}
    assert "xyz" not in parsed["error"]


def test_parse_sse_stream_fails_when_done_event_missing():
    lines = _sse_lines([
        {"type": "token", "content": "incomplete"},
    ])
    assert parse_sse_stream(lines) == {"error": "Stream ended without done event"}


def test_run_case_stream_mode_uses_stream_endpoint_and_scores_answer():
    class _FakeStreamResponse:
        status_code = 200

        def __init__(self, lines):
            self._lines = lines

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def iter_lines(self):
            return iter(self._lines)

    class _FakeStreamClient:
        def __init__(self, lines, status_code=200):
            self._lines = lines
            self._status_code = status_code
            self.last_url = None
            self.last_payload = None

        def stream_post(self, url, json):
            self.last_url = url
            self.last_payload = json
            resp = _FakeStreamResponse(self._lines)
            resp.status_code = self._status_code
            return resp

    lines = _sse_lines([
        {
            "type": "sources",
            "sources": [{"start": 101.0, "end": 108.0}],
            "tool_calls": [{"name": "list_scenes", "label": "Reading scene summaries"}],
        },
        {"type": "token", "content": "because reasons"},
        {"type": "done", "provider_used": "grok"},
    ])
    client = _FakeStreamClient(lines)
    result = run_case(_case(), client, provider="grok", top_k=5, stream=True)
    assert client.last_url == "/api/chat/stream"
    assert client.last_payload["n_results"] == 5
    assert result["passed"] is True
    assert result["provider_used"] == "grok"
    assert result["tool_calls"] == [{"name": "list_scenes", "label": "Reading scene summaries"}]

    err_client = _FakeStreamClient([], status_code=503)
    err_result = run_case(_case(), err_client, provider="grok", stream=True)
    assert err_result["passed"] is False
    assert err_result["error"] == "HTTP 503"
