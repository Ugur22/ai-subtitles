import asyncio
from types import SimpleNamespace

import httpx
import pytest

import llm_providers
from services.chat import frame_check

ALICE, BOB, HASH = "alice", "bob", "video-hash"


def _frame(i: int, caption=None) -> dict:
    return {"metadata": {"image_embedding_id": f"f{i}", "start": float(i * 10)}, "caption": caption}


@pytest.fixture
def world(monkeypatch, tmp_path):
    from config import settings
    from services.chat import providers
    from services.image_embedding_service import image_embedding_service

    state = SimpleNamespace(
        provider="xai", captions_on=True, key="saved-key", claims=[], released=[], calls=[], answers={},
        claim_error=None, grant=None, lookups=[], stored=[], delay=0.0,
    )
    monkeypatch.setattr(settings, "CHAT_FRAME_CHECK_ENABLED", True)
    monkeypatch.setattr(settings, "ENABLE_VISION_CAPTIONS", True)

    def caption_settings(video_hash, user_id):
        state.lookups.append(("job", video_hash, user_id))
        return state.provider, state.captions_on

    async def saved_key(user_id, name):
        state.lookups.append(("key", user_id, name))
        return state.key

    def claim(user_id, video_hash, check_ids, caption_ids):
        state.claims.append((user_id, video_hash, list(check_ids), list(caption_ids)))
        if state.claim_error:
            raise state.claim_error
        if state.grant is not None:
            return state.grant
        rows = [{"image_id": i, "call_kind": "check", "frame_url": f"{user_id}/{i}.jpg",
                 "frame_claimed_at": None} for i in check_ids[:4]]
        left = 4 - len(rows)
        rows += [{"image_id": i, "call_kind": "caption", "frame_url": f"{user_id}/{i}.jpg",
                  "frame_claimed_at": "t0"} for i in caption_ids[:left]]
        return rows

    async def release(user_id, video_hash, rows):
        state.released.append((user_id, video_hash, sorted(str(r["image_id"]) for r in rows)))

    async def materialize(row, user_id, video_hash):
        path = tmp_path / f"{row['image_id']}.jpg"
        path.write_bytes(b"jpg")
        return str(path)

    async def reply(provider, name, path, *, system, prompt, max_tokens, timeout_seconds):
        image_id = path.rsplit("/", 1)[-1].removesuffix(".jpg")
        state.calls.append((name, image_id, system, prompt, provider.api_key))
        if state.delay:
            await asyncio.sleep(state.delay)
        return llm_providers.VisionReply(text=state.answers.get(image_id, "A room."), input_tokens=100, output_tokens=1)

    async def store(user_id, video_hash, image_id, caption, client=None):
        state.stored.append((user_id, image_id, caption))
        return True

    monkeypatch.setattr(frame_check, "_video_caption_settings", caption_settings)
    monkeypatch.setattr(providers, "_get_saved_provider_key", saved_key)
    monkeypatch.setattr(frame_check, "_claim", claim)
    monkeypatch.setattr(frame_check, "_release", release)
    monkeypatch.setattr(frame_check, "_materialize", materialize)
    monkeypatch.setattr(llm_providers, "vision_reply", reply)
    monkeypatch.setattr(image_embedding_service, "store_caption", store)
    return state


def _run(to_check, to_caption=(), question="show me the police car", timeout=5.0, user=ALICE):
    return asyncio.run(frame_check.check_frames(HASH, user, question, list(to_check), list(to_caption), timeout))


def test_four_definite_no_answers_are_not_found_and_anything_less_is_not():
    planned = ["a", "b", "c", "d"]
    assert frame_check.verdict(planned, dict.fromkeys(planned, False)) == frame_check.NOT_FOUND
    assert frame_check.verdict(planned, {"a": False, "b": False, "c": False, "d": None}) == frame_check.CHECKED
    assert frame_check.verdict(planned, {"a": False, "b": False, "c": False}) == frame_check.CHECKED
    assert frame_check.verdict(planned[:3], dict.fromkeys(planned[:3], False)) == frame_check.CHECKED
    assert frame_check.verdict(planned, {"a": True, "b": False, "c": False, "d": False}) == frame_check.CHECKED


def test_yes_no_parsing_takes_only_a_leading_answer():
    assert llm_providers.parse_yes_no("Yes.") is True
    assert llm_providers.parse_yes_no("  no, only officers") is False
    assert llm_providers.parse_yes_no("**No**") is False
    assert llm_providers.parse_yes_no("I think yes") is None
    assert llm_providers.parse_yes_no("nobody is there") is None
    assert llm_providers.parse_yes_no(None) is None


def test_checks_use_the_callers_job_key_and_claim_and_return_answers(world):
    world.answers = {"f1": "yes", "f2": "no", "f3": "No.", "f4": "maybe"}
    outcome = _run([_frame(i) for i in (1, 2, 3, 4)])

    assert world.lookups == [("job", HASH, ALICE), ("key", ALICE, "xai")]
    assert world.claims == [(ALICE, HASH, ["f1", "f2", "f3", "f4"], [])]
    assert outcome.status == frame_check.CHECKED
    assert outcome.answers == {"f1": True, "f2": False, "f3": False, "f4": None}
    assert {c[4] for c in world.calls} == {"saved-key"}
    assert all("police car" in c[3] for c in world.calls)
    assert (outcome.checks, outcome.input_tokens, outcome.output_tokens) == (4, 400, 4)


def test_four_no_answers_come_back_not_found(world):
    world.answers = {f"f{i}": "no" for i in range(1, 5)}
    assert _run([_frame(i) for i in (1, 2, 3, 4)]).status == frame_check.NOT_FOUND


@pytest.mark.parametrize("problem", ["no_provider", "no_key", "disabled"])
def test_without_a_provider_key_or_switch_nothing_is_claimed_or_called(world, monkeypatch, problem):
    from config import settings

    if problem == "no_provider":
        world.provider = None
    elif problem == "no_key":
        world.key = None
    else:
        monkeypatch.setattr(settings, "CHAT_FRAME_CHECK_ENABLED", False)
    outcome = _run([_frame(i) for i in (1, 2, 3, 4)])
    assert outcome.status == frame_check.UNCHECKED
    assert world.claims == [] and world.calls == []


def test_a_failed_or_empty_claim_makes_no_vision_call(world):
    world.claim_error = RuntimeError("function claim_chat_vision_calls does not exist")
    assert _run([_frame(i) for i in (1, 2, 3, 4)]).status == frame_check.UNCHECKED
    world.claim_error, world.grant = None, []
    outcome = _run([_frame(i) for i in (1, 2, 3, 4)])
    assert (outcome.status, outcome.reason) == (frame_check.UNCHECKED, "budget_exhausted")
    assert world.calls == []


def test_a_partial_grant_is_never_not_found(world):
    world.grant = [{"image_id": f"f{i}", "call_kind": "check", "frame_url": "u", "frame_claimed_at": None}
                   for i in (1, 2)]
    world.answers = {"f1": "no", "f2": "no"}
    outcome = _run([_frame(i) for i in (1, 2, 3, 4)])
    assert outcome.status == frame_check.CHECKED
    assert len(world.calls) == 2


def test_leftover_budget_captions_neutrally_and_stores_the_caption(world):
    outcome = _run([_frame(1), _frame(2)], to_caption=[_frame(5), _frame(6, caption="old"), _frame(7)])
    checks = [c for c in world.calls if c[2] == llm_providers.FRAME_CHECK_SYSTEM_PROMPT]
    captions = [c for c in world.calls if c[2] == llm_providers.CAPTION_SYSTEM_PROMPT]
    assert len(checks) == 2 and len(captions) == 2
    assert all("police" not in c[3] for c in captions)
    assert outcome.captions_stored == 2
    assert {s[1] for s in world.stored} == {"f5", "f6"}
    assert world.released == []


def test_a_turn_where_no_check_answered_by_the_deadline_is_failed_and_counted(world):
    world.delay = 2.0
    outcome = _run([_frame(1)], to_caption=[_frame(5)], timeout=0.6)
    assert "f1" not in outcome.answers
    assert (outcome.status, outcome.reason) == (frame_check.FAILED, "no_answers")
    summary = outcome.summary()
    assert (summary["checks"], summary["failed"], summary["unclear"]) == (1, 1, 0)


def test_failed_calls_are_counted_apart_from_unclear_answers(world, monkeypatch):
    async def reply(provider, name, path, *, system, prompt, max_tokens, timeout_seconds):
        image_id = path.rsplit("/", 1)[-1].removesuffix(".jpg")
        text = {"f1": "no", "f2": "a car, maybe"}.get(image_id)
        return llm_providers.VisionReply(text=text, input_tokens=0 if image_id == "f1" else 900,
                                         output_tokens=1, usage_keys=("completion_tokens", "prompt_tokens"))

    monkeypatch.setattr(llm_providers, "vision_reply", reply)
    summary = _run([_frame(i) for i in (1, 2, 3, 4)]).summary()
    assert (summary["no"], summary["unclear"], summary["failed"]) == (1, 1, 2)
    assert summary["status"] == frame_check.CHECKED
    assert summary["calls_without_usage"] == 1
    assert summary["usage_keys"] == ["completion_tokens", "prompt_tokens"]
    assert summary["download_ms_max"] >= 0 and summary["vision_ms_max"] >= 0


def test_caption_frames_never_sent_are_released(world, monkeypatch):
    async def no_screenshot(row, user_id, video_hash):
        return None

    monkeypatch.setattr(frame_check, "_materialize", no_screenshot)
    _run([_frame(1)], to_caption=[_frame(5), _frame(6)])
    assert world.released == [(ALICE, HASH, ["f5", "f6"])]
    assert world.calls == []


def test_another_users_video_has_no_job_so_no_key_or_claim(monkeypatch, world):
    from services.transcription_repository import transcription_repository

    monkeypatch.undo()
    params = {(HASH, ALICE): {"caption_provider": "openai"}}
    monkeypatch.setattr(transcription_repository, "get_job_params", lambda vh, uid: params.get((vh, uid)))
    assert frame_check._video_caption_settings(HASH, ALICE) == ("openai", True)
    assert frame_check._video_caption_settings(HASH, BOB) == (None, False)


def test_captions_off_with_a_null_provider_still_checks_with_xai(monkeypatch):
    from services.transcription_repository import transcription_repository

    params = {"caption_frames": False, "caption_provider": None}
    monkeypatch.setattr(transcription_repository, "get_job_params", lambda vh, uid: params)
    assert frame_check._video_caption_settings(HASH, ALICE) == ("xai", False)


def test_on_a_video_with_captions_off_checks_run_but_no_caption_is_claimed_or_stored(world):
    world.captions_on = False
    world.answers = {"f1": "yes"}

    outcome = _run([_frame(1), _frame(2)], to_caption=[_frame(5), _frame(6)])

    assert world.claims == [(ALICE, HASH, ["f1", "f2"], [])]
    assert len(world.calls) == 2
    assert all(c[2] == llm_providers.FRAME_CHECK_SYSTEM_PROMPT for c in world.calls)
    assert world.stored == [] and world.released == []
    assert (outcome.answers["f1"], outcome.captions_claimed, outcome.captions_stored) == (True, 0, 0)


def test_vision_reply_makes_one_request_and_returns_usage(monkeypatch, tmp_path):
    from PIL import Image

    img = tmp_path / "frame.jpg"
    Image.new("RGB", (2, 2)).save(img, format="JPEG")
    posts = []

    def client(status, body):
        class FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def post(self, url, **kwargs):
                posts.append((url, kwargs["json"]))
                return httpx.Response(status, json=body, request=httpx.Request("POST", url))

        return FakeClient

    async def no_sleep(_seconds):
        raise AssertionError("a chat vision call must not retry")

    monkeypatch.setattr(llm_providers.asyncio, "sleep", no_sleep)
    provider = llm_providers.GrokProvider()
    provider.api_key = "k"
    monkeypatch.setattr(llm_providers.httpx, "AsyncClient", client(503, {"error": "busy"}))
    assert asyncio.run(llm_providers.vision_reply(
        provider, "xai", str(img), system="s", prompt="p", max_tokens=8, timeout_seconds=3,
    )).text is None
    assert len(posts) == 1

    monkeypatch.setattr(llm_providers.httpx, "AsyncClient", client(200, {
        "content": [{"type": "text", "text": "no"}], "usage": {"input_tokens": 812, "output_tokens": 1},
    }))
    anthropic = llm_providers.AnthropicProvider()
    anthropic.api_key = "k"
    reply = asyncio.run(llm_providers.vision_reply(
        anthropic, "anthropic", str(img), system="s", prompt="p", max_tokens=8, timeout_seconds=3,
    ))
    assert (reply.text, reply.input_tokens, reply.output_tokens) == ("no", 812, 1)
    assert reply.sent_size == (2, 2) and reply.sent_bytes > 0
    assert posts[-1][0].endswith("/messages") and posts[-1][1]["system"] == "s"


def test_the_ingest_caption_count_leaves_out_chat_captions():
    from services.image_embedding_service import ImageEmbeddingService

    filters = []

    class Query:
        def select(self, *_a, **_kw):
            return self

        def eq(self, column, value):
            filters.append(("eq", column, value))
            return self

        def neq(self, column, value):
            filters.append(("neq", column, value))
            return self

        def limit(self, _n):
            return self

        def execute(self):
            return SimpleNamespace(count=7, data=[])

    client = SimpleNamespace(table=lambda _name: Query())
    assert ImageEmbeddingService._count_captioned_frames(client, ALICE, HASH, "m") == 7
    assert ("neq", "caption_origin", "chat") in filters
    assert ("eq", "user_id", ALICE) in filters


def test_before_migration_031_the_ingest_count_counts_every_caption_instead_of_none():
    from services.image_embedding_service import ImageEmbeddingService

    class Query:
        def __init__(self):
            self.chat_filter = False

        def select(self, *_a, **_kw):
            return self

        def eq(self, *_a):
            return self

        def neq(self, *_a):
            self.chat_filter = True
            return self

        def limit(self, _n):
            return self

        def execute(self):
            if self.chat_filter:
                raise RuntimeError("column image_embeddings.caption_origin does not exist")
            return SimpleNamespace(count=250, data=[])

    client = SimpleNamespace(table=lambda _name: Query())
    assert ImageEmbeddingService._count_captioned_frames(client, ALICE, HASH, "m") == 250


def test_other_count_errors_are_not_mistaken_for_a_missing_migration():
    from services.image_embedding_service import ImageEmbeddingService

    class Query:
        def select(self, *_a, **_kw):
            return self

        def eq(self, *_a):
            return self

        def neq(self, *_a):
            return self

        def limit(self, _n):
            return self

        def execute(self):
            raise TimeoutError("read timed out")

    client = SimpleNamespace(table=lambda _name: Query())
    with pytest.raises(TimeoutError):
        ImageEmbeddingService._count_captioned_frames(client, ALICE, HASH, "m")


def test_three_no_and_one_failed_call_is_checked_not_not_found(world, monkeypatch):
    async def reply(provider, name, path, *, system, prompt, max_tokens, timeout_seconds):
        image_id = path.rsplit("/", 1)[-1].removesuffix(".jpg")
        return llm_providers.VisionReply(text=None if image_id == "f4" else "no", input_tokens=900, output_tokens=1)

    monkeypatch.setattr(llm_providers, "vision_reply", reply)
    outcome = _run([_frame(i) for i in (1, 2, 3, 4)])
    assert outcome.status == frame_check.CHECKED
    assert outcome.summary()["failed"] == 1


def test_every_check_records_its_frame_prompt_and_raw_reply(world):
    world.answers = {"f1": "Yes.", "f2": "no"}
    outcome = _run([_frame(1), _frame(2)], question="When does someone hold a pistol?")
    checks = sorted((c for c in outcome.calls if c["kind"] == "check"), key=lambda c: c["image_id"])
    assert [(c["image_id"], c["start"], c["reply"]) for c in checks] == [("f1", 10.0, "Yes."), ("f2", 20.0, "no")]
    assert all('"When does someone hold a pistol?"' in c["prompt"] for c in checks)
    assert all(c["system"] == llm_providers.FRAME_CHECK_SYSTEM_PROMPT for c in checks)
    assert all(c["reference"] == f"{ALICE}/{c['image_id']}.jpg" for c in checks)
    assert "calls" not in outcome.summary()


def test_the_production_wording_ignores_when_accepts_one_instance_and_needs_every_named_thing():
    system = llm_providers.FRAME_CHECK_SYSTEM_PROMPT
    assert '"when"' in system and "One clear instance is enough" in system
    assert "everything the request names must be visible" in system
    assert "if any part of it is missing" not in system
    assert frame_check.check_prompt("When does someone hold a pistol?") == (
        'The viewer is looking for: "When does someone hold a pistol?"\nIs it visible in this frame? Answer yes or no.'
    )
