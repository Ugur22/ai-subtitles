from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from config import settings
from services import image_embedding_service as image_module
from services import visual_encoder

USER, OTHER, VIDEO, MODEL = "user-1", "user-2", "hash-1", "siglip-test"


class _Cancelled(Exception):
    pass


class _Query:
    def __init__(self, db, table):
        self.db, self.table, self.filters, self.op, self.limited = db, table, [], "select", False

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, column, value):
        self.filters.append((column, {value}))
        return self

    def in_(self, column, values):
        self.filters.append((column, set(values)))
        return self

    def limit(self, *_args):
        self.limited = True
        return self

    def upsert(self, records, on_conflict=None):
        self.op, self.records, self.on_conflict = "upsert", records, on_conflict
        return self

    def _matches(self, row):
        return all(row.get(column) in values for column, values in self.filters)

    def execute(self):
        rows = self.db.tables.setdefault(self.table, [])
        if self.op == "upsert":
            if self.table == "image_visual_embeddings" and self.db.fail_visual_store:
                raise RuntimeError("store failed")
            keys = self.on_conflict.split(",")
            for record in self.records:
                record = dict(record)
                existing = next((r for r in rows if all(r.get(k) == record[k] for k in keys)), None)
                if existing:
                    existing.update(record)
                else:
                    record.setdefault("id", f"{record['user_id']}/{record.get('segment_id', record.get('image_embedding_id'))}")
                    rows.append(record)
            return SimpleNamespace(data=[])
        # Newest first, so an unscoped lookup would map a segment to the other user's later row.
        found = [r for r in reversed(rows) if self._matches(r)]
        return SimpleNamespace(count=len(found), data=found[:1] if self.limited else found)


class _Db:
    def __init__(self):
        self.tables = {}
        self.fail_visual_store = False

    def table(self, name):
        return _Query(self, name)

    def visual(self, user_id=USER):
        return {
            r["image_embedding_id"]: r for r in self.tables.get("image_visual_embeddings", [])
            if r["user_id"] == user_id
        }


class _Clip:
    def encode(self, images, **_kwargs):
        return np.array([[0.1, 0.2] for _ in images])


@pytest.fixture
def setup(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "VISUAL_EMBEDDING_INDEXING", True)
    monkeypatch.setattr(settings, "VISUAL_EMBEDDING_MODEL", MODEL)
    db = _Db()
    encoded, released = [], []

    def encode_images(paths, batch_size=16):
        encoded.append(list(paths))
        if encoded_fail.get(len(encoded)):
            raise RuntimeError("encode failed")
        return np.ones((len(paths), 768), dtype=np.float32)

    encoded_fail = {}
    monkeypatch.setattr(visual_encoder, "encode_images", encode_images)
    monkeypatch.setattr(visual_encoder, "release_image_model", lambda: released.append(True))

    def build(segment_ids):
        segments = [
            {"id": sid, "start": float(i + 1), "end": float(i + 2), "speaker": "SPEAKER_00"}
            for i, sid in enumerate(segment_ids)
        ]
        keys = [f"screenshots/{USER}/{VIDEO}/{seg['start']:.2f}.jpg" for seg in segments]

        def materialize(key, *_args):
            path = tmp_path / key.rsplit("/", 1)[-1]
            Image.new("RGB", (4, 4)).save(path, format="JPEG")
            return str(path)

        storage = SimpleNamespace(
            list_screenshot_keys=lambda *_a, **_k: keys,
            parse_screenshot_key=lambda _reference: None,
            is_owned_screenshot_key=lambda *_a, **_k: True,
            materialize_screenshot=materialize,
            generate_download_url=lambda key: f"signed:{key}",
        )
        monkeypatch.setattr(image_module, "supabase", lambda: db)
        monkeypatch.setattr(image_module, "get_media_storage", lambda: storage)
        monkeypatch.setattr(image_module.time, "sleep", lambda _seconds: None)
        service = image_module.ImageEmbeddingService()
        service._clip_model = _Clip()
        service.faces = []
        service._index_face_presence_from_segments = lambda *_a, **_k: service.faces.append(True)
        return service, segments

    return SimpleNamespace(db=db, encoded=encoded, released=released, fail=encoded_fail, build=build)


def test_vectors_go_to_the_owners_frames_including_dense_ones(setup):
    service, segments = setup.build([0, 1, "dense_12.50"])
    # Another user's frame of the same video and segment ids, written after the owner's would be.
    for sid in ("0", "1", "dense_12.50"):
        setup.db.tables.setdefault("image_embeddings", []).append(
            {"id": f"{OTHER}/{sid}", "user_id": OTHER, "video_hash": VIDEO, "segment_id": sid}
        )

    assert service.index_video_images(VIDEO, segments, USER) == 3

    stored = setup.db.visual()
    assert set(stored) == {f"{USER}/0", f"{USER}/1", f"{USER}/dense_12.50"}
    assert {r["embedding_model"] for r in stored.values()} == {MODEL}
    assert setup.db.visual(OTHER) == {}
    assert setup.released and service.faces


def test_each_chunk_is_stored_and_an_encoder_failure_keeps_clip_indexing(setup):
    service, segments = setup.build(list(range(5)))
    setup.fail[2] = True

    original = service._index_visual_embeddings
    service._index_visual_embeddings = lambda *args: original(*args, chunk_size=2)

    assert service.index_video_images(VIDEO, segments, USER) == 5

    assert len(setup.db.tables["image_embeddings"]) == 5
    assert set(setup.db.visual()) == {f"{USER}/0", f"{USER}/1"}
    assert len(setup.encoded) == 2
    assert setup.released == [True] and service.faces


def test_a_store_failure_is_not_fatal_and_still_releases(setup):
    service, segments = setup.build([0, 1])
    setup.db.fail_visual_store = True

    assert service.index_video_images(VIDEO, segments, USER) == 2
    assert setup.released == [True] and service.faces


def test_frames_that_already_have_a_vector_are_not_encoded_again(setup):
    service, segments = setup.build([0, 1, 2])
    assert service.index_video_images(VIDEO, segments, USER) == 3
    setup.encoded.clear()

    assert service.index_video_images(VIDEO, segments, USER, force_reindex=True) == 3
    assert setup.encoded == []
    assert len(setup.db.visual()) == 3


def test_indexing_switch_off_skips_siglip(setup, monkeypatch):
    monkeypatch.setattr(settings, "VISUAL_EMBEDDING_INDEXING", False)
    service, segments = setup.build([0, 1])

    assert service.index_video_images(VIDEO, segments, USER) == 2
    assert setup.encoded == [] and setup.released == [] and service.faces


def test_cancellation_propagates_releases_and_hands_over_the_files(setup):
    service, segments = setup.build(list(range(4)))
    original = service._index_visual_embeddings
    service._index_visual_embeddings = lambda *args: original(*args, chunk_size=2)
    calls = []

    def check_cancelled():
        calls.append(True)
        if len(calls) == 2:
            raise _Cancelled()

    collected = []
    with pytest.raises(_Cancelled):
        service.index_video_images(
            VIDEO, segments, USER, collect_segments=collected, check_cancelled=check_cancelled
        )

    assert set(setup.db.visual()) == {f"{USER}/0", f"{USER}/1"}
    assert setup.released == [True]
    assert len(collected) == 4 and not service.faces



def test_a_release_right_after_the_cache_check_does_not_return_none(monkeypatch):
    import sys

    model = (object(), object(), "cpu")
    monkeypatch.setattr(visual_encoder, "_image", model)
    code = visual_encoder._image_model.__code__
    return_line = code.co_firstlineno + next(
        i for i, line in enumerate(
            open(code.co_filename).read().splitlines()[code.co_firstlineno - 1:]
        ) if line.strip().startswith("return")
    )

    def tracer(frame, event, _arg):
        if frame.f_code is code:
            if event == "line" and frame.f_lineno == return_line:
                visual_encoder._image = None  # a concurrent release_image_model()
            return tracer
        return None

    sys.settrace(tracer)
    try:
        result = visual_encoder._image_model()
    finally:
        sys.settrace(None)

    assert result is model


def test_the_worker_cancel_check_stops_only_on_a_cancellation(monkeypatch):
    from services import background_worker as worker

    def failing(_job_id):
        raise RuntimeError("db unreachable")

    monkeypatch.setattr(worker, "_check_cancelled", failing)
    worker._check_cancelled_tolerating_db_errors("job-1")

    def cancelled(_job_id):
        raise worker.JobCancelled("cancelled")

    monkeypatch.setattr(worker, "_check_cancelled", cancelled)
    with pytest.raises(worker.JobCancelled):
        worker._check_cancelled_tolerating_db_errors("job-1")
