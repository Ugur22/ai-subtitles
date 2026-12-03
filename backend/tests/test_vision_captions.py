import asyncio
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi import HTTPException

from services import image_embedding_service as image_module
from services.background_worker import _compute_dense_timestamps, _extract_dense_segments


class Query:
    def __init__(self, client, name):
        self.client, self.name, self.filters = client, name, {}
        self.operation, self.payload = None, None

    def eq(self, name, value):
        self.filters[name] = value
        return self

    def delete(self):
        self.operation = "delete"
        return self

    def update(self, payload):
        self.operation, self.payload = "update", payload
        return self

    def insert(self, payload):
        self.operation, self.payload = "insert", payload
        return self

    def execute(self):
        self.client.writes.append((self.name, self.operation, dict(self.filters), self.payload))
        if self.operation == "update":
            for row in self.client.rows:
                if all(row.get(key) == value for key, value in self.filters.items()):
                    row.update(self.payload)
        return SimpleNamespace(data=[])


class Client:
    def __init__(self, rows):
        self.rows, self.writes, self.calls = rows, [], []

    def table(self, name):
        return Query(self, name)

    def rpc(self, name, params):
        self.calls.append((name, params))
        if name == "store_image_caption":
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=True))
        rows = [dict(row) for row in self.rows
                if row["user_id"] == params["p_user_id"]
                and row["video_hash"] == params["target_video_hash"]]
        if name == "claim_caption_frames":
            rows = rows[:params["batch_limit"]]
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=rows))


class Encoder:
    def __init__(self):
        self.inputs = []

    def encode(self, texts, **_kwargs):
        self.inputs.extend(texts)
        return np.array([[1.0, 0.0] for _ in texts])


def image(owner, frame):
    return dict(id=frame, user_id=owner, video_hash="same-hash", segment_id=frame,
                screenshot_url=f"{owner}/{frame}.jpg", caption=None, claimed_at="2026-11-30T12:00:00+00:00",
                start_time=1.0, end_time=2.0, speaker=None, similarity=0.9)


@pytest.fixture
def caption_setup(monkeypatch, tmp_path):
    rows = [image("alice", "a1"), image("alice", "a2"), image("bob", "b1")]
    client, encoder, generated = Client(rows), Encoder(), []

    class Provider:
        def is_available(self):
            return True

        async def caption_image(self, path):
            generated.append(path)
            return "A person is swimming across the lake."

    def materialize(key, owner, video, _legacy):
        assert key.startswith(f"{owner}/") and video == "same-hash"
        path = tmp_path / Path(key).name
        path.write_bytes(b"image")
        return str(path)

    storage = SimpleNamespace(
        parse_screenshot_key=lambda reference: reference,
        is_owned_screenshot_key=lambda key, owner, _video, **_kwargs: key.startswith(f"{owner}/"),
        materialize_screenshot=materialize,
        generate_download_url=lambda key: f"fresh:{key}",
    )
    monkeypatch.setattr(image_module.settings, "ENABLE_VISION_CAPTIONS", True)
    monkeypatch.setattr(image_module, "supabase", lambda: client)
    monkeypatch.setattr(image_module, "get_media_storage", lambda: storage)
    monkeypatch.setattr(image_module.ImageEmbeddingService, "caption_embedding_model", property(lambda _: encoder))
    import llm_providers
    monkeypatch.setattr(llm_providers, "GrokProvider", Provider)
    return image_module.ImageEmbeddingService(), client, encoder, generated


def test_caption_generation_is_bounded_and_owner_scoped(caption_setup):
    service, client, _, generated = caption_setup
    run = asyncio.run(service.caption_video_images("same-hash", "alice", max_frames=1))

    assert (run.claimed, run.attempted, run.stored) == (1, 1, 1) and len(generated) == 1
    assert not Path(generated[0]).exists()
    assert client.rows[-1]["caption"] is None
    assert not client.writes
    discovery = next(params for name, params in client.calls if name == "claim_caption_frames")
    assert discovery["batch_limit"] == 1
    assert discovery["max_attempts"] == image_module.settings.CAPTION_MAX_ATTEMPTS
    assert discovery["lease_seconds"] == image_module.settings.CAPTION_CLAIM_LEASE_SECONDS
    stored = [params for name, params in client.calls if name == "store_image_caption"]
    assert len(stored) == 1
    assert stored[0]["p_user_id"] == "alice" and stored[0]["target_video_hash"] == "same-hash"
    assert stored[0]["target_embedding_model"] == image_module.settings.TEXT_EMBEDDING_MODEL
    assert all(params["p_user_id"] == "alice" for _, params in client.calls)


def test_caption_search_passes_owner_model_and_returns_fresh_owned_urls(caption_setup):
    service, client, encoder, _ = caption_setup
    results = service.search_images_by_caption("same-hash", "swimming", "alice")

    assert {item["metadata"]["image_embedding_id"] for item in results} == {"a1", "a2"}
    assert all(item["screenshot_url"].startswith("fresh:alice/") for item in results)
    name, params = client.calls[-1]
    assert name == "search_images_by_caption_sentences"
    assert params["p_user_id"] == "alice"
    assert params["target_embedding_model"] == image_module.settings.TEXT_EMBEDDING_MODEL
    assert encoder.inputs[0].endswith("swimming")


def test_caption_failure_keeps_rows_retryable(caption_setup, monkeypatch):
    service, client, _, _ = caption_setup
    import llm_providers

    class Provider:
        def is_available(self):
            return True

        async def caption_image(self, _path):
            raise RuntimeError("provider unavailable")

    monkeypatch.setattr(llm_providers, "GrokProvider", Provider)
    run = asyncio.run(service.caption_video_images("same-hash", "alice"))
    assert (run.claimed, run.attempted, run.stored) == (2, 2, 0)
    assert not client.writes
    assert not [name for name, _ in client.calls if name == "store_image_caption"]


def test_caption_search_missing_migration_falls_back(caption_setup, monkeypatch):
    service, _, _, _ = caption_setup
    monkeypatch.setattr(image_module, "supabase", lambda: (_ for _ in ()).throw(RuntimeError("missing schema")))
    assert service.search_images_by_caption("same-hash", "swimming", "alice") == []


def test_dense_sampling_is_spread_bounded_and_avoids_existing_frames():
    assert _compute_dense_timestamps(100, [], 0, 2) == []
    frames = _compute_dense_timestamps(100, [5, 35], 10, 2, 3)
    assert len(frames) == 3 and frames[-1] > 50
    assert all(abs(frame - known) > 2 for frame in frames for known in [5, 35])


def test_dense_upload_preserves_owner_and_cleans_failed_frames(monkeypatch, tmp_path):
    from services import background_worker as worker
    extracted = tmp_path / "frame.jpg"
    extracted.write_bytes(b"frame")
    captured = {}

    def upload(**kwargs):
        captured.update(kwargs)
        return {5.0: "owned/frame.jpg"}

    monkeypatch.setattr(worker.VideoService, "extract_screenshots_parallel_from_url", lambda **_kwargs: {5.0: str(extracted), 15.0: None})
    monkeypatch.setattr(worker, "get_media_storage", lambda: SimpleNamespace(upload_screenshots_batch=upload))
    frames = asyncio.run(_extract_dense_segments("video", "alice", "read-url", 20, [], str(tmp_path), 2))

    assert captured["user_id"] == "alice" and captured["video_hash"] == "video"
    assert list(captured["screenshot_paths"]) == [5.0]
    assert not extracted.exists()
    assert len(frames) == 1 and frames[0]["id"].startswith("dense_")


def test_targeted_backfill_requires_owner():
    from routers.jobs import backfill_captions
    with pytest.raises(HTTPException) as error:
        asyncio.run(backfill_captions.__wrapped__(
            SimpleNamespace(), batch_size=3, video_hash="same-hash", user_id=None,
            force=False, dense=False, max_frames=8,
        ))
    assert error.value.status_code == 400


def test_backfill_caps_attempts_to_the_total_request_budget(monkeypatch):
    from routers import jobs
    from services.chat import providers
    from services import supabase_service, transcription_repository

    captured = []

    async def caption(video, owner, **kwargs):
        captured.append((video, owner, kwargs))
        return image_module.CaptionRun(claimed=1, attempted=1, stored=1)

    async def key(owner, _provider):
        return f"{owner}-key"

    monkeypatch.setattr(jobs.settings, "ENABLE_VISION_CAPTIONS", True)
    monkeypatch.setattr(jobs.settings, "CAPTION_BACKFILL_MAX_FRAMES", 4)
    monkeypatch.setattr(supabase_service, "supabase", lambda: SimpleNamespace())
    monkeypatch.setattr(transcription_repository.transcription_repository, "get_job", lambda _video, _owner: {"id": "owned-job"})
    monkeypatch.setattr(jobs, "get_media_storage", lambda: SimpleNamespace())
    monkeypatch.setattr(providers, "_get_saved_provider_key", key)
    monkeypatch.setattr(image_module.image_embedding_service, "caption_video_images", caption)

    response = asyncio.run(jobs.backfill_captions.__wrapped__(
        SimpleNamespace(), batch_size=3, video_hash="same-hash", user_id="alice",
        force=False, dense=False, max_frames=32,
    ))

    assert response.processed_videos == 1 and response.captioned_images == 1
    assert captured[0][:2] == ("same-hash", "alice")
    assert captured[0][2]["max_frames"] == 4
    assert 0 < captured[0][2]["timeout_seconds"] <= 240
    assert captured[0][2]["api_key"] == "alice-key" and captured[0][2]["require_user_key"] is True


def test_background_captions_never_fall_back_to_the_server_key(caption_setup, monkeypatch):
    service, client, _, generated = caption_setup
    import llm_providers
    built = []

    class ServerKeyProvider:
        def __init__(self):
            built.append(True)
            self.api_key = "server-key"

        def is_available(self):
            return True

        async def caption_image(self, path):
            generated.append(path)
            return "billed to the platform"

    monkeypatch.setenv("XAI_API_KEY", "server-key")
    monkeypatch.setattr(llm_providers, "GrokProvider", ServerKeyProvider)
    run = asyncio.run(service.caption_video_images("same-hash", "alice", api_key=None, require_user_key=True))

    assert (run.claimed, run.attempted, run.stored) == (0, 0, 0)
    assert not built and not generated
    assert not client.calls  # nothing claimed, so no frame loses an attempt


def test_captions_are_stored_per_frame_and_survive_a_timeout(caption_setup, monkeypatch):
    service, client, _, _ = caption_setup
    import llm_providers
    monkeypatch.setattr(image_module.settings, "XAI_CAPTION_CONCURRENCY", 1)

    class SlowSecondFrame:
        calls = 0

        def is_available(self):
            return True

        async def caption_image(self, _path):
            SlowSecondFrame.calls += 1
            if SlowSecondFrame.calls > 1:
                await asyncio.sleep(30)
            return "A boat on a calm sea."

    monkeypatch.setattr(llm_providers, "GrokProvider", SlowSecondFrame)
    run = asyncio.run(service.caption_video_images("same-hash", "alice", timeout_seconds=0.5))

    assert (run.claimed, run.attempted, run.stored) == (2, 2, 1)
    stored = [params["image_id"] for name, params in client.calls if name == "store_image_caption"]
    assert stored == ["a1"]


@pytest.fixture
def backfill(monkeypatch):
    from routers import jobs
    from services.chat import providers
    from services import supabase_service, transcription_repository

    state = SimpleNamespace(captured=[], discovery=[], candidates=[], keys={}, claimed=3)

    async def caption(video, owner, **kwargs):
        state.captured.append((video, owner, kwargs))
        return image_module.CaptionRun(claimed=min(state.claimed, kwargs["max_frames"]), attempted=1, stored=1)

    async def key(owner, provider):
        assert provider == "xai"
        return state.keys.get(owner)

    def rpc(name, params):
        state.discovery.append((name, params))
        rows = [dict(user_id=owner, video_hash=video) for owner, video in state.candidates]
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=rows))

    # A dense pass would touch media storage; an empty namespace makes it fail loudly.
    monkeypatch.setattr(jobs, "get_media_storage", lambda: SimpleNamespace())
    monkeypatch.setattr(jobs.settings, "ENABLE_VISION_CAPTIONS", True)
    monkeypatch.setattr(jobs.settings, "CAPTION_BACKFILL_ENABLED", True)
    monkeypatch.setattr(jobs.settings, "CAPTION_BACKFILL_MAX_FRAMES", 4)
    monkeypatch.setattr(supabase_service, "supabase", lambda: SimpleNamespace(rpc=rpc))
    monkeypatch.setattr(transcription_repository.transcription_repository, "get_job",
                        lambda _video, owner: {"id": f"{owner}-job", "gcs_path": f"uploads/{owner}/movie.mp4"})
    monkeypatch.setattr(providers, "_get_saved_provider_key", key)
    monkeypatch.setattr(image_module.image_embedding_service, "caption_video_images", caption)

    def call(**overrides):
        args = dict(batch_size=3, video_hash=None, user_id=None, force=False, dense=None, max_frames=32)
        args.update(overrides)
        return asyncio.run(jobs.backfill_captions.__wrapped__(SimpleNamespace(), **args))

    state.call = call
    state.settings = jobs.settings
    return state


def test_cron_backfill_skips_keyless_owners_and_bills_each_owner_their_own_key(backfill):
    backfill.candidates = [("bob", "bob-video"), ("alice", "alice-video")]
    backfill.keys = {"alice": "alice-key"}
    backfill.claimed = 2

    response = backfill.call()

    name, params = backfill.discovery[0]
    assert name == "videos_missing_captions_recent"
    assert params["max_age_hours"] == backfill.settings.CAPTION_BACKFILL_RECENT_HOURS
    assert params["max_attempts"] == backfill.settings.CAPTION_MAX_ATTEMPTS
    assert [(video, owner, kwargs["api_key"]) for video, owner, kwargs in backfill.captured] == [
        ("alice-video", "alice", "alice-key")
    ]
    assert backfill.captured[0][2]["require_user_key"] is True
    assert response.skipped == 1 and response.processed_videos == 1 and response.failed == 0
    assert response.dense_frames_added == 0


def test_cron_backfill_spends_the_budget_on_claimed_frames_across_videos(backfill):
    backfill.candidates = [("alice", "first"), ("bob", "second"), ("carol", "third")]
    backfill.keys = {"alice": "alice-key", "bob": "bob-key", "carol": "carol-key"}
    backfill.claimed = 3

    response = backfill.call()

    assert [(video, kwargs["max_frames"]) for video, _owner, kwargs in backfill.captured] == [
        ("first", 4), ("second", 1)
    ]
    assert response.processed_videos == 2 and response.stopped_early


def test_cron_backfill_kill_switch_does_nothing(backfill, monkeypatch):
    backfill.candidates = [("alice", "alice-video")]
    backfill.keys = {"alice": "alice-key"}
    monkeypatch.setattr(backfill.settings, "CAPTION_BACKFILL_ENABLED", False)

    response = backfill.call()

    assert not backfill.discovery and not backfill.captured
    assert response.processed_videos == 0 and response.captioned_images == 0


def test_claimed_frames_never_sent_to_the_api_are_released(caption_setup, monkeypatch):
    service, client, _, _ = caption_setup
    import llm_providers
    monkeypatch.setattr(image_module.settings, "XAI_CAPTION_CONCURRENCY", 1)

    class Hangs:
        def is_available(self):
            return True

        async def caption_image(self, _path):
            await asyncio.sleep(30)

    monkeypatch.setattr(llm_providers, "GrokProvider", Hangs)
    run = asyncio.run(service.caption_video_images("same-hash", "alice", timeout_seconds=0.5))

    assert (run.claimed, run.attempted, run.stored) == (2, 1, 0)
    released = [params for name, params in client.calls if name == "release_caption_frames"]
    assert released == [{"p_user_id": "alice", "target_video_hash": "same-hash", "image_ids": ["a2"],
                         "p_claimed_at": "2026-11-30T12:00:00+00:00"}]


def test_cron_backfill_keyless_videos_do_not_use_batch_slots(backfill):
    backfill.candidates = [("bob", "b1"), ("bob", "b2"), ("bob", "b3"), ("alice", "alice-video")]
    backfill.keys = {"alice": "alice-key"}
    backfill.claimed = 1

    response = backfill.call(batch_size=1)

    assert backfill.discovery[0][1]["batch_limit"] == 10
    assert [video for video, _owner, _kwargs in backfill.captured] == ["alice-video"]
    assert response.skipped == 3 and response.processed_videos == 1


def test_a_cancelled_worker_releases_the_frames_it_never_started(caption_setup, monkeypatch):
    service, client, _, generated = caption_setup
    monkeypatch.setattr(image_module.settings, "XAI_CAPTION_CONCURRENCY", 1)

    class JobCancelled(Exception):
        pass

    def cancel_after_first(done, _total):
        raise JobCancelled()

    with pytest.raises(JobCancelled):
        asyncio.run(service.caption_video_images("same-hash", "alice", progress_cb=cancel_after_first))

    assert len(generated) == 1
    stored = [params["image_id"] for name, params in client.calls if name == "store_image_caption"]
    released = [params["image_ids"] for name, params in client.calls if name == "release_caption_frames"]
    assert stored == ["a1"] and released == [["a2"]]


def test_spread_order_covers_timeline_on_early_stop():
    assert image_module._bisect_order([0, 1]) == [0, 1]
    ordered = image_module._bisect_order(list(range(12)))
    assert len(ordered) == 12 and set(ordered) == set(range(12))
    assert ordered[0] == 0 and ordered[1] == 11
    assert 3 <= ordered[2] <= 8


def test_chronological_rows_sorts_out_of_order_urls_before_bisect():
    rows = [
        {"id": "t300", "screenshot_url": "https://gcs/alice/300.00.jpg?sig=x"},
        {"id": "t10", "screenshot_url": "https://gcs/alice/10.00.jpg?sig=x"},
        {"id": "t150", "screenshot_url": "https://gcs/alice/150.00.jpg?sig=x"},
        {"id": "t400", "screenshot_url": "https://gcs/alice/400.00.jpg?sig=x"},
    ]
    ordered = image_module._bisect_order(image_module._chronological_rows(rows))
    assert [row["id"] for row in ordered] == ["t10", "t400", "t150", "t300"]


def test_caption_run_aborts_early_on_provider_fatal_error_and_releases_remaining(caption_setup, monkeypatch):
    service, client, _, generated = caption_setup
    import llm_providers

    client.rows = [image("alice", f"a{i}") for i in range(6)]
    monkeypatch.setattr(image_module.settings, "XAI_CAPTION_CONCURRENCY", 1)

    class QuotaExceededAfterFirst:
        calls = 0

        def __init__(self):
            self.caption_abort_reason = None

        def is_available(self):
            return True

        async def caption_image(self, _path):
            QuotaExceededAfterFirst.calls += 1
            if QuotaExceededAfterFirst.calls == 1:
                return "First frame captioned."
            self.caption_abort_reason = "HTTP 403"
            return None

    monkeypatch.setattr(llm_providers, "GrokProvider", QuotaExceededAfterFirst)
    run = asyncio.run(service.caption_video_images("same-hash", "alice", max_frames=6))

    assert (run.claimed, run.attempted, run.stored) == (6, 2, 1)
    assert len(generated) == 0
    stored = [params["image_id"] for name, params in client.calls if name == "store_image_caption"]
    released = [params["image_ids"] for name, params in client.calls if name == "release_caption_frames"]
    assert stored == ["a0"]
    assert released == [["a1", "a2", "a3", "a4"]]


def test_grok_caption_image_sets_abort_reason_on_403(monkeypatch, tmp_path):
    import httpx
    from PIL import Image
    import llm_providers

    img = tmp_path / "frame.jpg"
    Image.new("RGB", (2, 2)).save(img, format="JPEG")

    def make_client(status_code):
        class FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def post(self, url, **kwargs):
                request = httpx.Request("POST", url)
                return httpx.Response(status_code, json={"error": "quota"}, request=request)

        return FakeClient

    provider = llm_providers.GrokProvider()
    provider.api_key = "test-key"

    monkeypatch.setattr(llm_providers.httpx, "AsyncClient", make_client(403))
    assert asyncio.run(provider.caption_image(str(img))) is None
    assert provider.caption_abort_reason == "HTTP 403"

    provider_500 = llm_providers.GrokProvider()
    provider_500.api_key = "test-key"
    monkeypatch.setattr(llm_providers.httpx, "AsyncClient", make_client(500))
    assert asyncio.run(provider_500.caption_image(str(img))) is None
    assert provider_500.caption_abort_reason is None


def test_job_submit_request_caption_frames_defaults_true_and_accepts_false():
    from pydantic import ValidationError
    from routers.jobs import JobSubmitRequest

    base = dict(filename="a.mp4", gcs_path="uploads/u/a.mp4", file_size_bytes=1, video_hash="0" * 64)
    assert JobSubmitRequest(**base).caption_frames is True
    assert JobSubmitRequest(**base).caption_provider is None
    assert JobSubmitRequest(**base, caption_frames=False).caption_frames is False
    assert JobSubmitRequest(**base, caption_provider="openai").caption_provider == "openai"
    assert JobSubmitRequest(**base, caption_provider="anthropic").caption_provider == "anthropic"
    with pytest.raises(ValidationError):
        JobSubmitRequest(**base, caption_provider="groq")


def test_submit_job_forwards_and_normalizes_caption_provider(monkeypatch):
    from fastapi import BackgroundTasks
    from routers import jobs

    created_calls = []

    class FakeJobQueueService:
        @staticmethod
        def create_job(**kwargs):
            created_calls.append(kwargs)
            return {"id": f"job-{len(created_calls)}", "access_token": "tok", "cached": True}

    fake_storage = SimpleNamespace(
        is_user_upload_path=lambda path, uid: path.startswith(f"uploads/{uid}/"),
        file_exists=lambda _path: True,
        get_file_size=lambda _path: 10,
    )
    monkeypatch.setattr(jobs, "get_media_storage", lambda: fake_storage)
    import services.job_queue_service as jqs
    import middleware.quota as quota
    monkeypatch.setattr(jqs, "JobQueueService", FakeJobQueueService)
    monkeypatch.setattr(quota, "check_can_transcribe", lambda *a, **kw: None)
    monkeypatch.setattr(
        quota, "_get_plan_limits", lambda _profile: {"monthly_transcription_seconds": 1800, "max_concurrent_jobs": 2}
    )

    request = SimpleNamespace(state=SimpleNamespace(user={"id": "alice"}, profile=None))
    base = dict(filename="a.mp4", gcs_path="uploads/alice/a.mp4", file_size_bytes=10, video_hash="0" * 64)

    asyncio.run(jobs.submit_job.__wrapped__(
        request,
        jobs.JobSubmitRequest(**base, caption_frames=True, caption_provider="openai"),
        BackgroundTasks(),
    ))
    asyncio.run(jobs.submit_job.__wrapped__(
        request,
        jobs.JobSubmitRequest(**base, caption_frames=False, caption_provider="anthropic"),
        BackgroundTasks(),
    ))

    assert created_calls[0]["caption_frames"] is True
    assert created_calls[0]["caption_provider"] == "openai"
    assert created_calls[1]["caption_frames"] is False
    assert created_calls[1]["caption_provider"] is None


def test_worker_caption_job_frames_skips_when_disabled_or_missing_user_key(monkeypatch):
    from services import background_worker as worker
    from services.chat import providers

    key_lookups = []
    caption_calls = []

    async def fake_key(user_id, provider_name):
        key_lookups.append((user_id, provider_name))
        return "user-xai-key"

    async def fake_caption(video_hash, user_id, **kwargs):
        caption_calls.append((video_hash, user_id, kwargs))
        return image_module.CaptionRun(claimed=2, attempted=2, stored=2)

    monkeypatch.setattr(worker.settings, "ENABLE_VISION_CAPTIONS", True)
    monkeypatch.setattr(providers, "_get_saved_provider_key", fake_key)
    monkeypatch.setattr(image_module.image_embedding_service, "caption_video_images", fake_caption)
    monkeypatch.setattr(worker, "_check_cancelled", lambda _job_id: None)
    monkeypatch.setattr(worker.JobQueueService, "update_progress", lambda *a, **kw: None)

    assert asyncio.run(worker._caption_job_frames("job-1", "vh-1", "alice", [], False)) is None
    assert key_lookups == [] and caption_calls == []

    async def no_key(_user_id, _provider):
        return None

    monkeypatch.setattr(providers, "_get_saved_provider_key", no_key)
    assert asyncio.run(worker._caption_job_frames("job-1", "vh-1", "alice", [], True)) is None
    assert caption_calls == []

    monkeypatch.setattr(providers, "_get_saved_provider_key", fake_key)
    run = asyncio.run(worker._caption_job_frames("job-1", "vh-1", "alice", [], True))
    assert run.stored == 2
    assert len(caption_calls) == 1
    assert caption_calls[0][2]["api_key"] == "user-xai-key"
    assert caption_calls[0][2]["require_user_key"] is True


def test_transcription_repository_get_job_selects_params():
    from services.transcription_repository import TranscriptionRepository

    selected = []

    class FakeQuery:
        def select(self, fields):
            selected.append(fields)
            return self

        def eq(self, *_args):
            return self

        def order(self, *_args, **_kwargs):
            return self

        def limit(self, *_args):
            return self

        def execute(self):
            return SimpleNamespace(data=[{"id": "j1", "params": {"caption_frames": False}}])

    repo = TranscriptionRepository(
        client_factory=lambda: SimpleNamespace(table=lambda _name: FakeQuery())
    )
    job = repo.get_job("same-hash", "alice")
    assert "params" in selected[0].split(",")
    assert job["params"] == {"caption_frames": False}


def test_cron_backfill_skips_opted_out_job_but_captions_other_owners_same_video(backfill, monkeypatch):
    from services import transcription_repository

    backfill.candidates = [("alice", "same-hash"), ("bob", "same-hash")]
    backfill.keys = {"alice": "alice-key", "bob": "bob-key"}
    backfill.claimed = 1

    def get_job_by_owner(_video, owner):
        return {
            "id": f"{owner}-job",
            "gcs_path": f"uploads/{owner}/movie.mp4",
            "params": {"caption_frames": owner != "alice"},
        }

    monkeypatch.setattr(transcription_repository.transcription_repository, "get_job", get_job_by_owner)

    response = backfill.call()
    assert [(v, o) for v, o, _kw in backfill.captured] == [("same-hash", "bob")]
    assert response.skipped == 1 and response.processed_videos == 1

    backfill.captured.clear()
    targeted = backfill.call(video_hash="same-hash", user_id="alice", dense=False)
    assert [(v, o) for v, o, _kw in backfill.captured] == [("same-hash", "alice")]
    assert targeted.processed_videos == 1


def test_openai_and_anthropic_caption_image_and_quota_abort(monkeypatch, tmp_path):
    import httpx
    from PIL import Image
    import llm_providers

    img = tmp_path / "frame.jpg"
    Image.new("RGB", (2, 2)).save(img, format="JPEG")
    captured_posts = []

    def make_client(status_code, json_body):
        class FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def post(self, url, **kwargs):
                captured_posts.append((url, kwargs))
                request = httpx.Request("POST", url)
                return httpx.Response(status_code, json=json_body, request=request)

        return FakeClient

    async def no_sleep(_sec):
        raise AssertionError("Should abort quota errors immediately without sleeping/retrying")

    monkeypatch.setattr(llm_providers.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(llm_providers.httpx, "AsyncClient", make_client(200, {
        "choices": [{"message": {"content": "A person opens a folder."}}]
    }))
    monkeypatch.setattr("config.settings.OPENAI_CAPTION_MODEL", "gpt-5-mini")
    openai_p = llm_providers.OpenAIProvider()
    openai_p.api_key = "sk-test"
    assert asyncio.run(openai_p.caption_image(str(img))) == "A person opens a folder."
    assert "temperature" not in captured_posts[-1][1]["json"]
    assert captured_posts[-1][1]["json"]["max_completion_tokens"] == 250

    monkeypatch.setattr(llm_providers.httpx, "AsyncClient", make_client(429, {
        "error": {"message": "You exceeded your current quota", "code": "insufficient_quota"}
    }))
    posts_before = len(captured_posts)
    assert asyncio.run(openai_p.caption_image(str(img))) is None
    assert len(captured_posts) == posts_before + 1
    assert openai_p.caption_abort_reason == "HTTP 429 (quota)"

    monkeypatch.setattr(llm_providers.httpx, "AsyncClient", make_client(200, {
        "content": [{"type": "text", "text": "Two speakers sit at a desk."}]
    }))
    anthropic_p = llm_providers.AnthropicProvider()
    anthropic_p.api_key = "sk-ant-test"
    assert asyncio.run(anthropic_p.caption_image(str(img))) == "Two speakers sit at a desk."
    assert captured_posts[-1][0].endswith("/messages")

    monkeypatch.setattr(llm_providers.httpx, "AsyncClient", make_client(400, {
        "error": {"message": "Your credit balance is too low to access the Anthropic API."}
    }))
    posts_before = len(captured_posts)
    assert asyncio.run(anthropic_p.caption_image(str(img))) is None
    assert len(captured_posts) == posts_before + 1
    assert anthropic_p.caption_abort_reason == "HTTP 400 (quota)"


def test_caption_video_images_routes_provider_and_rechecks_abort_after_materialize(caption_setup, monkeypatch):
    service, client, _, _ = caption_setup
    import llm_providers

    seen_providers = []

    class FakeOpenAI:
        def __init__(self):
            self.api_key = None
            self.caption_abort_reason = None

        def is_available(self):
            return bool(self.api_key)

        async def caption_image(self, _path):
            seen_providers.append(("openai", self.api_key))
            return "A car pulls up to a curb."

    class FakeAnthropic:
        def __init__(self):
            self.api_key = None
            self.caption_abort_reason = None

        def is_available(self):
            return bool(self.api_key)

        async def caption_image(self, _path):
            seen_providers.append(("anthropic", self.api_key))
            return "A presenter points at a chart."

    monkeypatch.setattr(llm_providers, "OpenAIProvider", FakeOpenAI)
    monkeypatch.setattr(llm_providers, "AnthropicProvider", FakeAnthropic)

    run_oa = asyncio.run(service.caption_video_images(
        "same-hash", "alice", api_key="alice-oa", require_user_key=True, caption_provider="openai"
    ))
    run_an = asyncio.run(service.caption_video_images(
        "same-hash", "bob", api_key="bob-an", require_user_key=True, caption_provider="anthropic"
    ))
    run_bad = asyncio.run(service.caption_video_images(
        "same-hash", "alice", api_key="k", require_user_key=True, caption_provider="unknown"
    ))

    assert run_oa.stored == 2 and run_an.stored == 1 and run_bad.claimed == 0
    assert seen_providers == [("openai", "alice-oa"), ("openai", "alice-oa"), ("anthropic", "bob-an")]

    client.rows = [image("alice", "a1"), image("alice", "a2")]
    client.calls.clear()
    monkeypatch.setattr(image_module.settings, "XAI_CAPTION_CONCURRENCY", 2)
    started_calls = []

    class AbortDuringMaterialize:
        def __init__(self):
            self.api_key = None
            self.caption_abort_reason = None

        def is_available(self):
            return True

        async def caption_image(self, path):
            started_calls.append(path)
            self.caption_abort_reason = "HTTP 403"
            return None

    orig_materialize = image_module.get_media_storage().materialize_screenshot
    materialize_count = 0

    def racy_materialize(key, owner, video, legacy):
        nonlocal materialize_count
        materialize_count += 1
        if materialize_count == 2:
            import time as _t
            _t.sleep(0.05)
        return orig_materialize(key, owner, video, legacy)

    image_module.get_media_storage().materialize_screenshot = racy_materialize
    monkeypatch.setattr(llm_providers, "GrokProvider", AbortDuringMaterialize)

    run_abort = asyncio.run(service.caption_video_images(
        "same-hash", "alice", api_key="k", require_user_key=True, caption_provider="xai"
    ))
    assert (run_abort.claimed, run_abort.attempted, run_abort.stored) == (2, 1, 0)
    assert len(started_calls) == 1
    released = [params["image_ids"] for name, params in client.calls if name == "release_caption_frames"]
    assert released == [["a2"]]


def test_worker_and_backfill_use_each_owners_selected_caption_provider(monkeypatch):
    from routers import jobs
    from services import background_worker as worker, supabase_service, transcription_repository
    from services.chat import providers

    worker_calls = []
    backfill_calls = []

    async def fake_key(owner, provider_name):
        return f"{owner}-{provider_name}-key"

    async def fake_worker_caption(video_hash, user_id, **kwargs):
        worker_calls.append((video_hash, user_id, kwargs))
        return image_module.CaptionRun(claimed=1, attempted=1, stored=1)

    async def fake_backfill_caption(video_hash, user_id, **kwargs):
        backfill_calls.append((video_hash, user_id, kwargs))
        return image_module.CaptionRun(claimed=1, attempted=1, stored=1)

    monkeypatch.setattr(worker.settings, "ENABLE_VISION_CAPTIONS", True)
    monkeypatch.setattr(providers, "_get_saved_provider_key", fake_key)
    monkeypatch.setattr(image_module.image_embedding_service, "caption_video_images", fake_worker_caption)
    monkeypatch.setattr(worker, "_check_cancelled", lambda _job_id: None)
    monkeypatch.setattr(worker.JobQueueService, "update_progress", lambda *a, **kw: None)

    run = asyncio.run(worker._caption_job_frames("job-1", "vh-1", "alice", [], True, caption_provider="openai"))
    assert run.stored == 1
    assert worker_calls[0][2]["caption_provider"] == "openai"
    assert worker_calls[0][2]["api_key"] == "alice-openai-key"

    def rpc(_name, _params):
        rows = [{"user_id": "alice", "video_hash": "shared-vh"}, {"user_id": "bob", "video_hash": "shared-vh"}]
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=rows))

    monkeypatch.setattr(jobs, "get_media_storage", lambda: SimpleNamespace())
    monkeypatch.setattr(jobs.settings, "ENABLE_VISION_CAPTIONS", True)
    monkeypatch.setattr(jobs.settings, "CAPTION_BACKFILL_ENABLED", True)
    monkeypatch.setattr(jobs.settings, "CAPTION_BACKFILL_MAX_FRAMES", 4)
    monkeypatch.setattr(supabase_service, "supabase", lambda: SimpleNamespace(rpc=rpc))
    monkeypatch.setattr(
        transcription_repository.transcription_repository,
        "get_job",
        lambda _v, owner: {
            "id": f"{owner}-job",
            "gcs_path": f"uploads/{owner}/m.mp4",
            "params": {"caption_provider": "openai" if owner == "alice" else "anthropic"},
        },
    )
    monkeypatch.setattr(image_module.image_embedding_service, "caption_video_images", fake_backfill_caption)

    response = asyncio.run(jobs.backfill_captions.__wrapped__(
        SimpleNamespace(), batch_size=3, video_hash=None, user_id=None, force=False, dense=False, max_frames=8
    ))
    assert response.processed_videos == 2
    assert [(owner, kw["caption_provider"], kw["api_key"]) for _v, owner, kw in backfill_calls] == [
        ("alice", "openai", "alice-openai-key"),
        ("bob", "anthropic", "bob-anthropic-key"),
    ]


def _install_key_problem_provider(monkeypatch, status, body):
    import httpx
    import llm_providers

    real_client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(status, json=body))

    class Provider:
        def __init__(self):
            self.caption_abort_reason = None

        def is_available(self):
            return True

        async def caption_image(self, _path):
            await llm_providers._post_caption_json(
                self, url="https://x/v1", headers={}, payload={}, timeout_seconds=5
            )
            return None

    monkeypatch.setattr(llm_providers, "GrokProvider", Provider)
    monkeypatch.setattr(
        llm_providers.httpx, "AsyncClient", lambda **kw: real_client(transport=transport, **kw)
    )


def _flag_calls(monkeypatch):
    from services import key_status

    calls = []
    monkeypatch.setattr(
        key_status, "mark_saved_key_unusable", lambda *args: calls.append(args) or True
    )
    return calls


@pytest.mark.parametrize("status,body", [
    (402, {"error": "Payment required"}),
    (403, {"error": "Your team has used all available credits."}),
    (401, {"error": "Incorrect API key"}),
])
def test_user_key_run_flags_owner_key_on_credit_or_auth_failure(caption_setup, monkeypatch, status, body):
    service, _client, _, _ = caption_setup
    import llm_providers

    _install_key_problem_provider(monkeypatch, status, body)
    calls = _flag_calls(monkeypatch)

    asyncio.run(service.caption_video_images(
        "same-hash", "alice", api_key="alice-xai-key", require_user_key=True, caption_provider="grok",
    ))

    assert len(calls) == 1
    user_id, provider_name, api_key, message, observed_at = calls[0]
    assert (user_id, provider_name, api_key) == ("alice", "xai", "alice-xai-key")
    assert message in (llm_providers.CAPTION_KEY_OUT_OF_CREDITS, llm_providers.CAPTION_KEY_REJECTED)
    assert observed_at.tzinfo is not None
    assert "Payment" not in message and "Incorrect" not in message


def test_plain_403_and_server_key_runs_never_flag_a_user_key(caption_setup, monkeypatch):
    service, _client, _, _ = caption_setup

    calls = _flag_calls(monkeypatch)
    _install_key_problem_provider(monkeypatch, 403, {"error": "Model not available to this team"})
    asyncio.run(service.caption_video_images(
        "same-hash", "alice", api_key="alice-xai-key", require_user_key=True,
    ))

    _install_key_problem_provider(monkeypatch, 402, {"error": "Payment required"})
    asyncio.run(service.caption_video_images("same-hash", "alice", api_key="server-key"))

    assert calls == []


def test_key_problem_is_written_even_when_the_run_times_out(caption_setup, monkeypatch):
    service, client, _, _ = caption_setup
    import llm_providers

    client.rows = [image("alice", f"a{i}") for i in range(3)]
    monkeypatch.setattr(image_module.settings, "XAI_CAPTION_CONCURRENCY", 1)
    calls = _flag_calls(monkeypatch)

    class FlagThenHang:
        def __init__(self):
            self.caption_abort_reason = None
            self.caption_key_problem = None

        def is_available(self):
            return True

        async def caption_image(self, _path):
            if self.caption_key_problem:
                await asyncio.sleep(10)
            self.caption_key_problem = llm_providers.CAPTION_KEY_OUT_OF_CREDITS
            return None

    monkeypatch.setattr(llm_providers, "GrokProvider", FlagThenHang)
    asyncio.run(service.caption_video_images(
        "same-hash", "alice", api_key="alice-xai-key", require_user_key=True, timeout_seconds=0.3,
    ))

    assert len(calls) == 1


def test_video_caption_cap_scales_with_duration_and_bounds(monkeypatch):
    monkeypatch.setattr(image_module.settings, "CAPTION_MAX_FRAMES", 300)
    monkeypatch.setattr(image_module.settings, "CAPTION_WORKER_MAX_FRAMES", 120)
    monkeypatch.setattr(image_module.settings, "CAPTION_TARGET_INTERVAL_SECONDS", 15.0)

    cap = image_module.ImageEmbeddingService._video_caption_cap
    assert cap(5 * 60) == 120
    assert cap(30 * 60) == 120
    assert cap(60 * 60) == 240
    assert cap(80 * 60) == 300
    assert cap(120 * 60) == 300
    assert cap(None) == 300


def test_per_video_cumulative_caption_cap_is_owner_scoped_and_bypassed_by_force(caption_setup, monkeypatch):
    service, client, _, generated = caption_setup
    monkeypatch.setattr(image_module.settings, "CAPTION_MAX_FRAMES", 300)
    monkeypatch.setattr(image_module.settings, "CAPTION_WORKER_MAX_FRAMES", 120)
    monkeypatch.setattr(image_module.settings, "CAPTION_TARGET_INTERVAL_SECONDS", 15.0)

    counts = {"alice": 300, "bob": 299}
    monkeypatch.setattr(
        image_module.ImageEmbeddingService,
        "_video_image_duration",
        staticmethod(lambda _c, _u, _vh: 4800.0),
    )
    monkeypatch.setattr(
        image_module.ImageEmbeddingService,
        "_count_captioned_frames",
        staticmethod(lambda _c, uid, _vh, _m: counts.get(uid, 0)),
    )

    # Alice already hit 300: zero frames claimed, zero API calls.
    alice_run = asyncio.run(service.caption_video_images("same-hash", "alice", max_frames=32))
    assert (alice_run.claimed, alice_run.attempted, alice_run.stored) == (0, 0, 0)
    assert generated == []
    assert not any(name == "claim_caption_frames" for name, _ in client.calls)

    # Bob is at 299 on the same video_hash: clamps batch_limit to 1.
    bob_run = asyncio.run(service.caption_video_images("same-hash", "bob", max_frames=32))
    assert (bob_run.claimed, bob_run.attempted, bob_run.stored) == (1, 1, 1)
    bob_claim = next(p for n, p in client.calls if n == "claim_caption_frames" and p["p_user_id"] == "bob")
    assert bob_claim["batch_limit"] == 1

    # force=True bypasses the cumulative cap for Alice.
    client.calls.clear()
    forced = asyncio.run(service.caption_video_images("same-hash", "alice", max_frames=2, force=True))
    assert forced.claimed == 2
    assert any(n == "claim_caption_frames" and p["p_user_id"] == "alice" for n, p in client.calls)


def test_cron_backfill_skips_capped_video_without_consuming_batch_slot(backfill):
    backfill.candidates = [("alice", "capped-video")]
    backfill.keys = {"alice": "alice-key"}
    backfill.claimed = 0

    response = backfill.call(batch_size=3)

    assert response.skipped == 1
    assert response.processed_videos == 0
    assert response.captioned_images == 0
