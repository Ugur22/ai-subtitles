import threading
import time
import types

import numpy as np
import pytest
import torch

from config import settings
from services import image_embedding_service as image_module
from services import visual_encoder


class _Batch(dict):
    def to(self, _device):
        return self


class _Processor:
    calls = []

    @classmethod
    def from_pretrained(cls, name):
        return cls()

    def __call__(self, text=None, images=None, **kwargs):
        _Processor.calls.append({"text": text, "images": images, **kwargs})
        n = len(text) if text is not None else len(images)
        return _Batch(n=torch.tensor(n))


class _Model:
    loads = 0
    dims = 768

    @classmethod
    def from_pretrained(cls, name):
        _Model.loads += 1
        time.sleep(0.05)
        model = cls()
        model.vision_model = object()
        return model

    def eval(self):
        return self

    def to(self, _device):
        return self

    def _features(self, n):
        rows = torch.zeros((int(n), _Model.dims))
        rows[:, 0] = 3.0
        rows[:, 1] = 4.0
        return rows

    def get_text_features(self, n):
        return self._features(n)

    def get_image_features(self, n):
        return self._features(n)


@pytest.fixture
def fake_siglip(monkeypatch):
    _Model.loads = 0
    _Model.dims = 768
    _Processor.calls = []
    monkeypatch.setattr(visual_encoder, "_siglip_classes", lambda: (_Model, _Processor))
    monkeypatch.setattr(visual_encoder, "_text", None)
    monkeypatch.setattr(visual_encoder, "_image", None)
    return _Model


def test_search_uses_siglip_only_when_the_setting_names_the_embedding_model(monkeypatch):
    monkeypatch.setattr(settings, "VISUAL_EMBEDDING_MODEL", "google/siglip-base-patch16-224")
    for value, enabled in (
        ("google/siglip-base-patch16-224", True),
        ("clip", False),
        ("siglip", False),
        ("", False),
    ):
        monkeypatch.setattr(settings, "VISUAL_SEARCH_MODEL", value)
        assert visual_encoder.siglip_search_enabled() is enabled


def test_search_defaults_to_clip_and_siglip_indexing_is_off():
    fields = type(settings).model_fields
    assert fields["VISUAL_SEARCH_MODEL"].default == "clip"
    assert fields["VISUAL_EMBEDDING_INDEXING"].default is False


def test_text_encoding_truncates_drops_the_vision_half_and_returns_unit_vectors(fake_siglip):
    vectors = visual_encoder.encode_texts(["a question " * 200, "short"])

    assert vectors.shape == (2, 768)
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1.0)
    call = _Processor.calls[-1]
    assert call["padding"] == "max_length" and call["truncation"] is True and call["max_length"] == 64
    model, _processor = visual_encoder._text
    assert isinstance(model.vision_model, torch.nn.Identity)


def test_the_text_model_loads_once_under_concurrent_first_requests(fake_siglip):
    threads = [threading.Thread(target=visual_encoder.encode_texts, args=(["q"],)) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert fake_siglip.loads == 1


def test_a_model_of_another_dimension_is_rejected(fake_siglip):
    fake_siglip.dims = 512
    with pytest.raises(ValueError, match="768"):
        visual_encoder.encode_texts(["q"])


def test_image_encoding_batches_and_releases(fake_siglip, tmp_path):
    from PIL import Image

    paths = []
    for i in range(5):
        path = tmp_path / f"{i}.jpg"
        Image.new("RGB", (8, 8)).save(path)
        paths.append(str(path))

    vectors = visual_encoder.encode_images(paths, batch_size=2)

    assert vectors.shape == (5, 768)
    assert [len(c["images"]) for c in _Processor.calls] == [2, 2, 1]
    visual_encoder.release_image_model()
    assert visual_encoder._image is None
    assert visual_encoder.encode_images([]).shape == (0, 768)


class _FakeDb:
    """image_embeddings rows of two owners, and the upserts made into image_visual_embeddings."""

    def __init__(self, frames):
        self.frames = frames
        self.upserts = []

    def table(self, name):
        db = self

        class Query:
            def __init__(self):
                self.filters = {}
                self.ids = None

            def select(self, *_args, **_kwargs):
                return self

            def eq(self, column, value):
                self.filters[column] = value
                return self

            def in_(self, column, values):
                self.ids = set(values)
                return self

            def upsert(self, records, on_conflict=None):
                db.upserts.append((name, list(records), on_conflict))
                return self

            def execute(self):
                rows = [
                    {"id": f["id"]} for f in db.frames
                    if all(f[k] == v for k, v in self.filters.items()) and (self.ids is None or f["id"] in self.ids)
                ]
                return types.SimpleNamespace(data=rows)

        return Query()


def test_vectors_are_stored_only_for_the_owners_frames_of_that_video(monkeypatch):
    frames = [
        {"id": "a1", "user_id": "alice", "video_hash": "v1"},
        {"id": "a2", "user_id": "alice", "video_hash": "v1"},
        {"id": "a3", "user_id": "alice", "video_hash": "v2"},
        {"id": "b1", "user_id": "bob", "video_hash": "v1"},
    ]
    db = _FakeDb(frames)
    monkeypatch.setattr(image_module, "supabase", lambda: db)
    vector = [0.1] * 768

    stored = image_module.image_embedding_service.store_visual_embeddings(
        "alice", "v1", {"a1": vector, "a2": vector, "a3": vector, "b1": vector}, "siglip"
    )

    assert stored == 2
    (table, records, on_conflict), = db.upserts
    assert table == "image_visual_embeddings" and on_conflict == "image_embedding_id,embedding_model"
    assert [(r["image_embedding_id"], r["user_id"], r["video_hash"], r["embedding_model"]) for r in records] == [
        ("a1", "alice", "v1", "siglip"), ("a2", "alice", "v1", "siglip"),
    ]


def test_storing_needs_an_owner_and_writes_in_batches_of_50(monkeypatch):
    frames = [{"id": f"f{i}", "user_id": "alice", "video_hash": "v1"} for i in range(120)]
    db = _FakeDb(frames)
    monkeypatch.setattr(image_module, "supabase", lambda: db)
    service = image_module.image_embedding_service

    with pytest.raises(ValueError):
        service.store_visual_embeddings("", "v1", {"f0": [0.1] * 768}, "siglip")
    with pytest.raises(ValueError):
        service.store_visual_embeddings(None, "v1", {"f0": [0.1] * 768}, "siglip")
    with pytest.raises(ValueError):
        service.store_visual_embeddings("alice", "", {"f0": [0.1] * 768}, "siglip")
    assert db.upserts == []

    assert service.store_visual_embeddings("alice", "v1", {f"f{i}": [0.1] * 768 for i in range(120)}, "siglip") == 120
    assert [len(records) for _table, records, _conflict in db.upserts] == [50, 50, 20]


def test_coverage_is_owner_scoped_and_unknown_on_errors(monkeypatch):
    calls = []

    class Client:
        def rpc(self, name, params):
            calls.append((name, params))
            if params["target_video_hash"] == "broken":
                raise RuntimeError("function missing")
            return types.SimpleNamespace(execute=lambda: types.SimpleNamespace(data=[{"frames": 10, "embedded": 9}]))

    monkeypatch.setattr(image_module, "supabase", lambda: Client())
    service = image_module.image_embedding_service

    assert service.visual_embedding_coverage("v1", "alice", "siglip") == (10, 9)
    assert calls[-1] == ("visual_embedding_coverage", {
        "p_user_id": "alice", "target_video_hash": "v1", "target_model": "siglip",
    })
    assert service.visual_embedding_coverage("broken", "alice", "siglip") is None
    assert service.visual_embedding_coverage("v1", "", "siglip") is None


def test_combined_scores_average_clip_with_siglip_on_the_clip_scale():
    clip = np.array([[0.30, 0.20], [0.24, 0.26]])
    siglip = np.array([[0.0, 0.1], [0.1, -0.02]])
    on_clip = visual_encoder.on_clip_scale(siglip)

    assert np.allclose(on_clip, visual_encoder.CLIP_SCALE_OFFSET + visual_encoder.CLIP_SCALE_SLOPE * siglip)
    assert np.allclose(visual_encoder.combined_scores(clip, siglip, 0.5), (clip + on_clip) / 2)
    assert np.allclose(visual_encoder.combined_scores(clip, siglip, 0.0), clip)
    assert np.allclose(visual_encoder.combined_scores(clip, siglip, 1.0), on_clip)
