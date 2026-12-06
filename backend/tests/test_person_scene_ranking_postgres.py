"""Migration 032 against Postgres: ranking given frames by CLIP and caption similarity.

Skipped unless TEST_DATABASE_URL points at a scratch database with pgvector (and psycopg is
installed). Everything runs in one schema inside a transaction that is rolled back.

pgvector accumulates the cosine in float4 and Python here in float64, so scores are compared
within TOLERANCE, and frames whose reference score is within TOLERANCE of the cut-off may
swap places at it. Exact ties (identical vectors) break by id on both sides.
"""
import json
import math
import os
import random
import re
import struct
import uuid
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
VIDEO = "person-video"
OTHER_VIDEO = "other-video"
MODEL = "caption-model"
TOLERANCE = 1e-5
CLIP_SIGNATURE = "uuid, text, uuid[], jsonb, integer"
CAPTION_SIGNATURE = "uuid, text, uuid[], vector, text, integer"


def _f4(value):
    return struct.unpack("f", struct.pack("f", value))[0]


def _unit(values):
    norm = math.sqrt(sum(v * v for v in values))
    return [_f4(v / norm) for v in values]


def _axis(dims, index=0, tilt=0.0):
    values = [0.0] * dims
    values[index] = 1.0
    values[(index + 1) % dims] = tilt
    return values


def _noisy(rng, dims, toward, weight):
    return _unit([weight * t + rng.gauss(0.0, 1.0 / math.sqrt(dims)) for t in toward])


def _cosine(a, b):
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return None
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


@pytest.fixture
def db():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    psycopg = pytest.importorskip("psycopg")
    from psycopg import sql

    connection = psycopg.connect(url, autocommit=True)
    connection.execute("CREATE EXTENSION IF NOT EXISTS vector")
    connection.autocommit = False
    schema = f"person_ranking_{uuid.uuid4().hex}"
    roles = {name: f"{name}_{uuid.uuid4().hex}" for name in ("anon", "authenticated", "service_role")}
    try:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        connection.execute(sql.SQL("SET LOCAL search_path = {}, public").format(sql.Identifier(schema)))
        for role in roles.values():
            connection.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
        connection.execute("""
            CREATE TABLE schema_migrations (version text PRIMARY KEY);
            CREATE TABLE image_embeddings (
              id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL, video_hash text NOT NULL,
              segment_id text NOT NULL, start_time double precision, end_time double precision,
              speaker text, screenshot_url text, caption text, embedding vector(512),
              caption_embedding vector(384), caption_embedding_model text,
              UNIQUE (user_id, id));
            CREATE INDEX ON image_embeddings (user_id, video_hash);
            CREATE INDEX image_embeddings_clip_hnsw ON image_embeddings USING hnsw (embedding vector_cosine_ops);
            CREATE INDEX image_embeddings_caption_hnsw ON image_embeddings
              USING hnsw (caption_embedding vector_cosine_ops);
        """)

        def migrate(name):
            source = (BACKEND / "sql" / "migrations" / name).read_text()
            source = re.sub(r"\bpublic\b", schema, source)
            source = source.replace(f"SET search_path = {schema}", f"SET search_path = {schema}, public")
            source = re.sub(r"(?m)^BEGIN;\s*$|^COMMIT;\s*$", "", source)
            for original, role in roles.items():
                source = re.sub(rf"\b{original}\b", role, source)
            connection.execute(source)

        migrate("032_person_scene_ranking.sql")
        yield connection, migrate, schema, roles
    finally:
        connection.rollback()
        connection.close()


def _frame(conn, owner, start, clip=None, caption=None, model=MODEL, video=VIDEO):
    return conn.execute(
        "INSERT INTO image_embeddings (user_id, video_hash, segment_id, start_time, end_time, speaker, "
        "screenshot_url, caption, embedding, caption_embedding, caption_embedding_model) "
        "VALUES (%s, %s, %s, %s, %s, 'S', %s, %s, %s::vector, %s::vector, %s) RETURNING id",
        (owner, video, f"seg-{start}", start, start + 1.0, f"{owner}/{video}/{start}.jpg",
         f"caption {start}" if caption is not None else None,
         str(clip) if clip is not None else None, str(caption) if caption is not None else None,
         model if caption is not None else None),
    ).fetchone()[0]


def _frames(conn, rows):
    """Bulk insert of (owner, video, start, clip, caption); returns the ids in order."""
    with conn.cursor() as cursor:
        ids = []
        for owner, video, start, clip, caption in rows:
            cursor.execute(
                "INSERT INTO image_embeddings (user_id, video_hash, segment_id, start_time, end_time, "
                "screenshot_url, caption, embedding, caption_embedding, caption_embedding_model) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s::vector, %s::vector, %s) RETURNING id",
                (owner, video, f"seg-{start}", start, start + 1.0, f"{owner}/{video}/{start}.jpg",
                 "c" if caption else None, str(clip), str(caption) if caption else None,
                 MODEL if caption else None),
            )
            ids.append(cursor.fetchone()[0])
    return ids


def _clip(conn, owner, ids, queries, match_count=60, video=VIDEO):
    return conn.execute(
        "SELECT query_index, id, similarity FROM rank_image_ids_by_clip(%s, %s, %s::uuid[], %s::jsonb, %s)",
        (owner, video, ids, json.dumps(queries), match_count),
    ).fetchall()


def _caption(conn, owner, ids, query, match_count=24, model=MODEL, video=VIDEO):
    return conn.execute(
        "SELECT id, similarity, caption FROM rank_image_ids_by_caption(%s, %s, %s::uuid[], %s::vector, %s, %s)",
        (owner, video, ids, str(query), model, match_count),
    ).fetchall()


def _per_query(rows):
    grouped = {}
    for query_index, image_id, similarity in rows:
        grouped.setdefault(query_index, []).append((image_id, similarity))
    return grouped


def _assert_top(got, reference, n):
    """got: [(id, similarity)] in returned order. reference: {id: float64 cosine}."""
    ranked = sorted(reference.items(), key=lambda item: (-item[1], item[0]))
    assert len(got) == min(n, len(ranked))
    if not got:
        return
    returned = [similarity for _, similarity in got]
    assert returned == sorted(returned, reverse=True)
    for image_id, similarity in got:
        assert similarity == pytest.approx(reference[image_id], abs=TOLERANCE)
    cutoff = ranked[len(got) - 1][1]
    ids = {image_id for image_id, _ in got}
    assert {i for i, s in ranked if s > cutoff + TOLERANCE} <= ids
    assert ids <= {i for i, s in ranked if s >= cutoff - TOLERANCE}


def test_only_the_callers_frames_of_the_video_are_ranked(db):
    conn = db[0]
    alice, bob = uuid.uuid4(), uuid.uuid4()
    own = [_frame(conn, alice, float(i), _axis(512, 0, 0.5 + 0.1 * i), _axis(384, 0, 0.5 + 0.1 * i))
           for i in range(2)]
    bobs_nearer = [_frame(conn, bob, float(i), _axis(512), _axis(384)) for i in range(3)]
    other_video = _frame(conn, alice, 9.0, _axis(512), _axis(384), video=OTHER_VIDEO)
    query = _axis(512)

    assert _clip(conn, alice, bobs_nearer, [query]) == []
    assert _caption(conn, alice, bobs_nearer, _axis(384)) == []
    mixed = own + bobs_nearer + [other_video]
    assert [row[1] for row in _clip(conn, alice, mixed, [query])] == own
    assert [row[0] for row in _caption(conn, alice, mixed, _axis(384))] == own
    assert [row[1] for row in _clip(conn, bob, mixed, [query])] == sorted(bobs_nearer)
    assert _clip(conn, None, mixed, [query]) == []
    assert _caption(conn, None, mixed, _axis(384)) == []
    assert _clip(conn, alice, None, [query]) == []
    assert _clip(conn, alice, [], [query]) == []


def test_each_query_gets_its_own_ranking_tagged_with_its_index(db):
    conn = db[0]
    alice = uuid.uuid4()
    near_first = _frame(conn, alice, 1.0, _axis(512, 0))
    near_second = _frame(conn, alice, 2.0, _axis(512, 1))

    rows = _per_query(_clip(conn, alice, [near_first, near_second], [_axis(512, 0), _axis(512, 1)]))
    assert [i for i, _ in rows[0]] == [near_first, near_second]
    assert [i for i, _ in rows[1]] == [near_second, near_first]
    assert rows[0][0][1] == pytest.approx(1.0)


def test_zero_vectors_and_frames_without_vectors_are_skipped(db):
    conn = db[0]
    alice = uuid.uuid4()
    scored = _frame(conn, alice, 1.0, _axis(512), _axis(384))
    zero = _frame(conn, alice, 2.0, [0.0] * 512, [0.0] * 384)
    missing = _frame(conn, alice, 3.0, None, None)
    ids = [scored, zero, missing]

    rows = _per_query(_clip(conn, alice, ids, [_axis(512), [0.0] * 512, _axis(512, 3)]))
    assert [i for i, _ in rows[0]] == [scored]
    assert 1 not in rows
    assert [i for i, _ in rows[2]] == [scored]
    assert [row[0] for row in _caption(conn, alice, ids, _axis(384))] == [scored]
    assert _caption(conn, alice, ids, [0.0] * 384) == []


def test_caption_ranking_counts_only_the_given_model_and_returns_the_caption(db):
    conn = db[0]
    alice = uuid.uuid4()
    current = _frame(conn, alice, 1.0, _axis(512), _axis(384, 0, 0.3))
    stale = _frame(conn, alice, 2.0, _axis(512), _axis(384), model="old-model")

    rows = _caption(conn, alice, [current, stale], _axis(384))
    assert [(row[0], row[2]) for row in rows] == [(current, "caption 1.0")]
    assert _caption(conn, alice, [current, stale], _axis(384), model="old-model")[0][0] == stale


def test_caps_on_queries_rows_and_ids(db):
    conn = db[0]
    alice = uuid.uuid4()
    rng = random.Random(7)
    ids = _frames(conn, [(alice, VIDEO, float(i), _noisy(rng, 512, _axis(512), 0.0), _noisy(rng, 384, _axis(384), 0.0))
                         for i in range(250)])
    queries = [_axis(512, i) for i in range(9)]

    rows = _per_query(_clip(conn, alice, ids, queries, match_count=500))
    assert sorted(rows) == list(range(8))
    assert all(len(hits) == 120 for hits in rows.values())
    assert len(_caption(conn, alice, ids, _axis(384), match_count=500)) == 200
    assert len(_clip(conn, alice, ids, queries[:1], match_count=None)) == 60
    assert len(_caption(conn, alice, ids, _axis(384), match_count=None)) == 24
    assert _clip(conn, alice, ids, queries[:1], match_count=-1) == []
    assert _clip(conn, alice, ids, {"not": "an array"}) == []

    padding = [uuid.uuid4() for _ in range(5000)]
    assert _clip(conn, alice, padding + ids[:1], queries[:1]) == []
    assert _caption(conn, alice, padding + ids[:1], _axis(384)) == []
    duplicated = _clip(conn, alice, [ids[0]] * 3, queries[:1])
    assert [row[1] for row in duplicated] == [ids[0]]


def test_a_wrong_query_dimension_is_an_error(db):
    conn = db[0]
    alice = uuid.uuid4()
    frame = _frame(conn, alice, 1.0, _axis(512))
    psycopg = pytest.importorskip("psycopg")
    with pytest.raises(psycopg.Error):
        _clip(conn, alice, [frame], [[1.0, 0.0]])


@pytest.fixture
def large(db):
    """3,100 frames with the HNSW indexes: 1,600 of Alice's in the person's video, among them
    exact and near ties, and 1,500 in another video that sit nearer the queries, so an HNSW
    plan would fill its ef_search candidates with frames the filter then drops."""
    conn = db[0]
    alice = uuid.uuid4()
    rng = random.Random(32)
    clip_queries = [_unit(_axis(512, i, 0.2)) for i in range(3)]
    caption_query = _unit(_axis(384, 0, 0.2))
    rows = []
    for i in range(1600):
        toward = clip_queries[i % 3]
        rows.append((alice, VIDEO, float(i), _noisy(rng, 512, toward, 0.35),
                     _noisy(rng, 384, caption_query, 0.35) if i % 4 else None))
    for i in range(0, 60, 2):
        rows[i + 1] = (alice, VIDEO, float(i + 1), rows[i][3], rows[i][4])
    for i in range(60, 120, 2):
        nudged = list(rows[i][3])
        nudged[5] = _f4(nudged[5] + 1e-7)
        rows[i + 1] = (alice, VIDEO, float(i + 1), nudged, rows[i][4])
    for i in range(1500):
        rows.append((alice, OTHER_VIDEO, float(i), _noisy(rng, 512, clip_queries[i % 3], 3.0),
                     _noisy(rng, 384, caption_query, 3.0)))
    ids = _frames(conn, rows)
    conn.execute("ANALYZE image_embeddings")
    person_ids = ids[:1600]
    clip_reference = [
        {image_id: _cosine(row[3], query) for image_id, row in zip(person_ids, rows)} for query in clip_queries
    ]
    caption_reference = {
        image_id: _cosine(row[4], caption_query) for image_id, row in zip(person_ids, rows) if row[4]
    }
    return conn, alice, person_ids, clip_queries, caption_query, clip_reference, caption_reference


@pytest.mark.parametrize("plan", ["auto", "force_generic_plan"])
def test_rankings_equal_a_brute_force_reference_despite_the_hnsw_indexes(large, plan):
    conn, alice, person_ids, clip_queries, caption_query, clip_reference, caption_reference = large
    conn.execute(f"SET LOCAL plan_cache_mode = {plan}")
    conn.execute("SET LOCAL hnsw.ef_search = 40")
    ids = person_ids[::-1]

    rows = _per_query(_clip(conn, alice, ids, clip_queries, match_count=120))
    assert sorted(rows) == [0, 1, 2]
    for index, reference in enumerate(clip_reference):
        _assert_top(rows[index], reference, 120)
    _assert_top([(row[0], row[1]) for row in _caption(conn, alice, ids, caption_query, match_count=200)],
                caption_reference, 200)


def test_exact_ties_break_by_id(large):
    conn, alice, person_ids, clip_queries, *_ = large
    twins = person_ids[0:2]

    rows = _clip(conn, alice, twins, clip_queries[:1])
    assert [row[1] for row in rows] == sorted(twins)
    assert rows[0][2] == rows[1][2]


def test_an_hnsw_plan_would_lose_frames_on_this_data(large):
    conn, alice, person_ids, clip_queries, *_ = large
    conn.execute("""
        SET LOCAL hnsw.ef_search = 40;
        SET LOCAL enable_seqscan = off;
        SET LOCAL enable_bitmapscan = off;
        SET LOCAL enable_sort = off
    """)

    through_hnsw = conn.execute("""
        SELECT count(*) FROM (
          SELECT 1 FROM image_embeddings
          WHERE user_id = %s AND video_hash = %s AND id = ANY(%s::uuid[])
          ORDER BY embedding <=> %s::vector
          LIMIT 120
        ) AS hits
    """, (alice, VIDEO, person_ids, str(clip_queries[0]))).fetchone()[0]

    assert through_hnsw < 120


def test_only_service_role_can_execute_and_rollback_drops_both(db):
    conn, migrate, schema, roles = db
    targets = [f"{schema}.rank_image_ids_by_clip({CLIP_SIGNATURE})",
               f"{schema}.rank_image_ids_by_caption({CAPTION_SIGNATURE})"]
    for target in targets:
        for role in ("anon", "authenticated"):
            assert not conn.execute(
                "SELECT has_function_privilege(%s, %s, 'EXECUTE')", (roles[role], target)
            ).fetchone()[0]
        assert conn.execute(
            "SELECT has_function_privilege(%s, %s, 'EXECUTE')", (roles["service_role"], target)
        ).fetchone()[0]

    migrate("032_person_scene_ranking.sql")
    migrate("032_person_scene_ranking_rollback.sql")
    for target in targets:
        assert conn.execute("SELECT to_regprocedure(%s)", (target,)).fetchone()[0] is None
    assert conn.execute("SELECT count(*) FROM schema_migrations WHERE version = '032'").fetchone()[0] == 0


def test_an_hnsw_plan_would_lose_caption_frames_on_this_data(large):
    conn, alice, person_ids, _, caption_query, _, caption_reference = large
    conn.execute("""
        SET LOCAL hnsw.ef_search = 40;
        SET LOCAL enable_seqscan = off;
        SET LOCAL enable_bitmapscan = off;
        SET LOCAL enable_sort = off
    """)

    through_hnsw = conn.execute("""
        SELECT count(*) FROM (
          SELECT 1 FROM image_embeddings
          WHERE user_id = %s AND video_hash = %s AND id = ANY(%s::uuid[]) AND caption_embedding_model = %s
          ORDER BY caption_embedding <=> %s::vector
          LIMIT 200
        ) AS hits
    """, (alice, VIDEO, person_ids, MODEL, str(caption_query))).fetchone()[0]

    assert len(caption_reference) >= 200
    assert through_hnsw < 200
