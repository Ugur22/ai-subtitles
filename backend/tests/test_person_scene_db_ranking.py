from types import SimpleNamespace

import numpy as np
import pytest
from sql_migrations import live_function

from services import image_embedding_service as image_module

HASH = "video-hash"
MODEL = image_module.settings.TEXT_EMBEDDING_MODEL
QUERIES = {"first": [1.0, 0.0, 0.0], "second": [0.0, 1.0, 0.0], "third": [0.0, 0.0, 1.0], "zero": [0.0, 0.0, 0.0]}


def _frame(i, owner="alice", clip=None, caption=None, model=MODEL, key_owner=None):
    return {
        "id": f"{owner}-{i}", "user_id": owner, "video_hash": HASH, "segment_id": f"s{i}",
        "start_time": float(i), "end_time": float(i) + 1.0, "speaker": None,
        "screenshot_url": f"{key_owner or owner}/{HASH}/{i}.jpg",
        "caption": f"caption {i}" if caption is not None else None,
        "embedding": clip, "caption_embedding": caption,
        "caption_embedding_model": model if caption is not None else None,
    }


def _frames():
    rng = np.random.default_rng(9)
    frames = [_frame(i, clip=rng.normal(size=3).round(4).tolist(), caption=rng.normal(size=3).round(4).tolist())
              for i in range(40)]
    frames[3]["embedding"] = [0.0, 0.0, 0.0]
    frames[4]["caption_embedding_model"] = "old-model"
    frames.append(_frame(99, owner="bob", clip=[1.0, 0.0, 0.0], caption=[1.0, 0.0, 0.0]))
    return frames


def _cosine(a, b):
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    norms = np.linalg.norm(a) * np.linalg.norm(b)
    return None if norms == 0 else float(a @ b / norms)


def _public(row, *extra):
    keys = ("id", "video_hash", "segment_id", "start_time", "end_time", "speaker", "screenshot_url", *extra)
    return {k: row[k] for k in keys}


class FakeSupabase:
    def __init__(self, frames, rpc_error=None, rpc_rows=None):
        self.frames, self.rpc_error, self.rpc_rows = frames, rpc_error, rpc_rows
        self.rpc_calls, self.downloads = [], 0

    def _candidates(self, params, column, model=None):
        wanted = set(params["image_ids"][:image_module.DB_RANK_MAX_IDS])
        return [f for f in self.frames
                if f["user_id"] == params["p_user_id"] and f["video_hash"] == params["target_video_hash"]
                and f["id"] in wanted and f[column] is not None
                and (model is None or f["caption_embedding_model"] == model)]

    def rpc(self, name, params):
        self.rpc_calls.append((name, params))
        if self.rpc_error:
            raise self.rpc_error
        if self.rpc_rows is not None:
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=[dict(r) for r in self.rpc_rows]))
        rows = []
        if name == "rank_image_ids_by_clip":
            queries = params["query_embeddings"][:image_module.DB_RANK_MAX_QUERIES]
            per_query = min(params["match_count"], image_module.DB_RANK_MAX_ROWS // len(queries))
            for index, query in enumerate(queries):
                scored = [(s, f) for f in self._candidates(params, "embedding")
                          if (s := _cosine(f["embedding"], query)) is not None]
                scored.sort(key=lambda item: (-item[0], item[1]["id"]))
                rows += [{"query_index": index, **_public(f), "similarity": s}
                         for s, f in scored[:per_query]]
        else:
            assert name == "rank_image_ids_by_caption"
            scored = [(s, f) for f in self._candidates(params, "caption_embedding", params["target_embedding_model"])
                      if (s := _cosine(f["caption_embedding"], params["query_embedding"])) is not None]
            scored.sort(key=lambda item: (-item[0], item[1]["id"]))
            rows = [{**_public(f, "caption"), "similarity": s}
                    for s, f in scored[:min(params["match_count"], image_module.DB_RANK_MAX_ROWS)]]
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=rows))

    def table(self, _name):
        fake = self

        class Query:
            def __init__(self):
                self.eqs, self.ins = {}, {}

            def select(self, *_a, **_kw):
                return self

            def eq(self, col, val):
                self.eqs[col] = val
                return self

            def in_(self, col, vals):
                self.ins[col] = set(vals)
                return self

            def execute(self):
                fake.downloads += 1
                return SimpleNamespace(data=[
                    dict(f) for f in fake.frames
                    if all(f.get(k) == v for k, v in self.eqs.items())
                    and all(f.get(k) in v for k, v in self.ins.items())
                ])

        return Query()


class Encoder:
    def encode(self, texts, **_kw):
        return np.array([QUERIES[t.split(": ")[-1]] for t in texts], dtype=np.float32)


@pytest.fixture
def service(monkeypatch):
    storage = SimpleNamespace(
        parse_screenshot_key=lambda ref: ref,
        is_owned_screenshot_key=lambda key, owner, vh, **_kw: key.startswith(f"{owner}/{vh}/"),
        generate_download_url=lambda key: f"fresh:{key}",
    )
    monkeypatch.setattr(image_module.settings, "ENABLE_VISION_CAPTIONS", True)
    monkeypatch.setattr(image_module, "get_media_storage", lambda: storage)
    monkeypatch.setattr(image_module.ImageEmbeddingService, "caption_embedding_model", property(lambda _: Encoder()))
    monkeypatch.setattr("services.transcript_embedding_service.prepare_embedding_query", lambda q: q)
    svc = image_module.ImageEmbeddingService()
    svc._clip_model = Encoder()

    def use(client):
        monkeypatch.setattr(image_module, "supabase", lambda: client)
        return svc

    return use


def _ids(hits):
    return [h["metadata"]["image_embedding_id"] for h in hits]


def _scores(hits):
    return [h["similarity"] for h in hits]


ALL_IDS = [f"alice-{i}" for i in range(40)] + ["bob-99"]


def _clip(svc, queries=("first", "second", "third", "zero"), ids=ALL_IDS, n=5, user="alice"):
    steps = []
    hits = svc.search_images_within_many(
        HASH, list(queries), user, ids, n, timed=lambda step, _s: steps.append(step)
    )
    return hits, steps


def _caption(svc, n=6, ids=ALL_IDS):
    steps = []
    hits = svc.search_images_by_caption_within(
        HASH, "first", "alice", ids, n, timed=lambda step, _s: steps.append(step)
    )
    return hits, steps


def test_the_database_path_gives_the_same_top_n_as_the_download_path(service):
    db_client = FakeSupabase(_frames())
    db_hits, db_steps = _clip(service(db_client))
    python_client = FakeSupabase(_frames(), rpc_error=RuntimeError("no such function"))
    py_hits, py_steps = _clip(service(python_client))

    assert db_steps == ["encode", "rank"] and db_client.downloads == 0
    assert py_steps == ["encode", "rank_failed.error.RuntimeError", "download", "parse", "score"]
    assert python_client.downloads == 1
    assert [_ids(h) for h in db_hits] == [_ids(h) for h in py_hits]
    for db, py in zip(db_hits, py_hits):
        assert _scores(db) == pytest.approx(_scores(py), abs=1e-6)
    assert db_hits[3] == [] and all(len(h) == 5 for h in db_hits[:3])
    assert "alice-3" not in {i for h in db_hits for i in _ids(h)}
    assert db_hits[0][0]["screenshot_url"] == f"alice/{HASH}/{db_hits[0][0]['metadata']['start']:.0f}.jpg"

    name, params = db_client.rpc_calls[0]
    assert name == "rank_image_ids_by_clip"
    assert params["p_user_id"] == "alice" and params["target_video_hash"] == HASH and params["match_count"] == 5
    assert params["query_embeddings"] == [QUERIES[q] for q in ("first", "second", "third", "zero")]


def test_caption_database_path_matches_the_download_path_and_attaches_captions(service):
    db_client = FakeSupabase(_frames())
    db_hits, db_steps = _caption(service(db_client))
    py_hits, py_steps = _caption(service(FakeSupabase(_frames(), rpc_error=RuntimeError())))

    assert db_steps == ["encode", "rank"] and db_client.downloads == 0
    assert py_steps == ["encode", "rank_failed.error.RuntimeError", "download", "parse", "score"]
    assert _ids(db_hits) == _ids(py_hits)
    assert _scores(db_hits) == pytest.approx(_scores(py_hits), abs=1e-6)
    assert all(h["source"] == "caption" and h["caption"].startswith("caption ") for h in db_hits)
    assert "alice-4" not in _ids(db_hits)
    params = db_client.rpc_calls[0][1]
    assert params["p_user_id"] == "alice" and params["target_video_hash"] == HASH
    assert params["target_embedding_model"] == MODEL and params["match_count"] == 6


def test_rows_are_regrouped_by_query_index_without_shifting_variants(service):
    row = {"query_index": 2, **_public(_frame(7)), "similarity": 0.5}
    hits, _ = _clip(service(FakeSupabase([], rpc_rows=[row])), queries=("first", "second", "third"))

    assert [_ids(h) for h in hits] == [[], [], ["alice-7"]]


def test_a_row_with_another_owners_screenshot_key_is_dropped(service):
    foreign = {"query_index": 0, **_public(_frame(1, key_owner="bob")), "similarity": 0.9}
    own = {"query_index": 0, **_public(_frame(2)), "similarity": 0.8}
    hits, _ = _clip(service(FakeSupabase([], rpc_rows=[foreign, own])), queries=("first",))
    assert _ids(hits[0]) == ["alice-2"]

    caption_rows = [{k: v for k, v in r.items() if k != "query_index"} | {"caption": "c"} for r in (foreign, own)]
    hits, _ = _caption(service(FakeSupabase([], rpc_rows=caption_rows)))
    assert _ids(hits) == ["alice-2"]


def test_another_users_ids_return_nothing_on_the_database_path(service):
    hits, steps = _clip(service(FakeSupabase(_frames())), ids=["bob-99"], queries=("first",))
    assert steps == ["encode", "rank"] and hits == [[]]


def test_a_missing_function_falls_back_and_says_so(service):
    missing = Exception("Could not find the function")
    missing.code = "PGRST202"
    client = FakeSupabase(_frames(), rpc_error=missing)

    hits, steps = _clip(service(client), queries=("first",))
    caption_hits, caption_steps = _caption(service(client))

    assert steps == caption_steps == ["encode", "rank_failed.missing_function", "download", "parse", "score"]
    assert len(hits[0]) == 5 and len(caption_hits) == 6


def test_a_failed_call_logs_its_class_but_never_its_message(service, capsys):
    secret = RuntimeError("SECRET-MARKER [0.12, 0.34] alice-1")
    _clip(service(FakeSupabase(_frames(), rpc_error=secret)), queries=("first",))
    _caption(service(FakeSupabase(_frames(), rpc_error=secret)))

    out = capsys.readouterr().out
    assert "SECRET-MARKER" not in out
    assert out.count("error.RuntimeError") == 2


@pytest.mark.parametrize("queries, n, ids", [
    (("first",), -1, ALL_IDS),
    (("first",) * 9, 5, ALL_IDS),
    (("first",) * 3, 334, ALL_IDS),
    (("first",), 1001, ALL_IDS),
    (("first",), 5, [f"id-{i}" for i in range(5001)]),
])
def test_requests_beyond_the_sql_caps_use_the_download_path(service, queries, n, ids):
    client = FakeSupabase(_frames())
    _, steps = _clip(service(client), queries=queries, n=n, ids=ids)
    assert steps[:2] == ["encode", "rank_skipped.caps"]
    assert client.rpc_calls == []


def test_zero_results_ask_the_database_for_nothing(service):
    client = FakeSupabase(_frames())
    hits, steps = _clip(service(client), queries=("first", "second"), n=0)
    assert steps == ["encode", "rank"] and hits == [[], []]
    assert client.rpc_calls[0][1]["match_count"] == 0


def test_one_query_may_ask_for_the_whole_row_cap(service):
    client = FakeSupabase(_frames())
    _, steps = _clip(service(client), queries=("first",), n=1000)
    assert steps == ["encode", "rank"]


def test_duplicate_ids_are_sent_once_and_count_once_against_the_cap(service):
    client = FakeSupabase(_frames())
    _, steps = _clip(service(client), queries=("first",), ids=["alice-1"] * 6000)
    assert steps == ["encode", "rank"]
    assert client.rpc_calls[0][1]["image_ids"] == ["alice-1"]


def test_caption_requests_beyond_the_sql_caps_use_the_download_path(service):
    client = FakeSupabase(_frames())
    for kwargs in ({"n": 1001}, {"ids": [f"id-{i}" for i in range(5001)]}):
        _, steps = _caption(service(client), **kwargs)
        assert steps[:2] == ["encode", "rank_skipped.caps"]
    assert client.rpc_calls == []


def test_captions_off_or_no_owner_never_call_the_database(service, monkeypatch):
    client = FakeSupabase(_frames())
    svc = service(client)
    with pytest.raises(ValueError):
        svc.search_images_by_caption_within(HASH, "first", "", ["alice-1"])
    monkeypatch.setattr(image_module.settings, "ENABLE_VISION_CAPTIONS", False)
    assert svc.search_images_by_caption_within(HASH, "first", "alice", ["alice-1"]) == []
    assert client.rpc_calls == []


def test_the_python_caps_are_the_migrations_caps():
    clip, caption = live_function("rank_image_ids_by_clip"), live_function("rank_image_ids_by_caption")
    assert f"WHERE q.position <= {image_module.DB_RANK_MAX_QUERIES}" in clip
    assert f"{image_module.DB_RANK_MAX_ROWS} / GREATEST((SELECT count(*) FROM queries), 1)" in clip
    assert f"COALESCE(match_count, 24), 0), {image_module.DB_RANK_MAX_ROWS})" in caption
    for function in (clip, caption):
        assert f"[1:{image_module.DB_RANK_MAX_IDS}]" in function
