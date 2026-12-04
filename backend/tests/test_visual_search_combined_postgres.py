import os
import re
import uuid
from pathlib import Path

import pytest
from test_visual_embeddings_postgres import SHARED, SIGLIP, _owner, _vector
from test_visual_search_combined_sql import NAME, SIGNATURE

BACKEND = Path(__file__).resolve().parents[1]


def _zero(dims=768):
    return str([0.0] * dims)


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
    schema = f"visual_combined_{uuid.uuid4().hex}"
    roles = {name: f"{name}_{uuid.uuid4().hex}" for name in ("anon", "authenticated", "service_role")}
    try:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        connection.execute(sql.SQL("SET LOCAL search_path = {}, public").format(sql.Identifier(schema)))
        for role in roles.values():
            connection.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
        connection.execute("""
            CREATE FUNCTION current_uid() RETURNS uuid LANGUAGE sql AS $$
              SELECT NULLIF(current_setting('request.jwt.claim.sub', true), '')::uuid
            $$;
            CREATE TABLE schema_migrations (version text PRIMARY KEY);
            CREATE TABLE user_profiles (id uuid PRIMARY KEY);
            CREATE TABLE image_embeddings (
              id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL, video_hash text NOT NULL,
              segment_id text NOT NULL, start_time double precision, end_time double precision,
              speaker text, screenshot_url text, caption text, embedding vector(512),
              UNIQUE (user_id, id));
        """)

        def migrate(name):
            source = (BACKEND / "sql" / "migrations" / name).read_text()
            source = source.replace("auth.uid()", f"{schema}.current_uid()")
            source = re.sub(r"\bpublic\b", schema, source)
            source = source.replace(f"SET search_path = {schema}", f"SET search_path = {schema}, public")
            source = re.sub(r"(?m)^BEGIN;\s*$|^COMMIT;\s*$", "", source)
            for original, role in roles.items():
                source = re.sub(rf"\b{original}\b", role, source)
            connection.execute(source)

        migrate("029_visual_embeddings_per_model.sql")
        migrate("030_visual_search_combined.sql")
        yield connection, migrate, schema, roles
    finally:
        connection.rollback()
        connection.close()


def _frame(conn, owner, start, clip):
    return conn.execute(
        "INSERT INTO image_embeddings (user_id, video_hash, segment_id, start_time, end_time, speaker, "
        "screenshot_url, embedding) VALUES (%s, %s, %s, %s, %s, 'S', %s, %s::vector) RETURNING id",
        (owner, SHARED, f"seg-{start}", start, start + 1.0, f"{owner}/{SHARED}/{start}.jpg", clip),
    ).fetchone()[0]


def _model_vector(conn, owner, frame_id, vector, model=SIGLIP):
    conn.execute(
        "INSERT INTO image_visual_embeddings (user_id, video_hash, image_embedding_id, embedding_model, embedding) "
        "VALUES (%s, %s, %s, %s, %s::vector)",
        (owner, SHARED, frame_id, model, vector),
    )


def _search(conn, owner, weight=0.5, restrict=None, exclude=None, model_query=_vector(0.0), offset=0.0,
            slope=1.0, match_count=60):
    return conn.execute(
        f"SELECT id, similarity, clip_similarity FROM {NAME}(%s, %s, %s::vector, %s, %s::vector, %s, %s, %s, "
        "%s, %s::uuid[], %s::uuid[])",
        (owner, SHARED, _vector(0.0, 512), SIGLIP, model_query, weight, offset, slope,
         match_count, exclude or [], restrict),
    ).fetchall()


def _ids(rows):
    return [row[0] for row in rows]


def test_only_the_owners_frames_are_searched(db):
    conn = db[0]
    alice, bob = _owner(conn), _owner(conn)
    own = [_frame(conn, alice, float(i), _vector(0.5 + 0.1 * i, 512)) for i in range(2)]
    for frame in own:
        _model_vector(conn, alice, frame, _vector(0.5))
    bob_frames_nearer_to_query = [_frame(conn, bob, float(i), _vector(0.0, 512)) for i in range(3)]
    for frame in bob_frames_nearer_to_query:
        _model_vector(conn, bob, frame, _vector(0.0))

    assert _ids(_search(conn, alice, match_count=2)) == own
    assert _ids(_search(conn, alice, restrict=bob_frames_nearer_to_query)) == []
    assert _ids(_search(conn, alice, restrict=own + bob_frames_nearer_to_query, match_count=2)) == own
    assert _search(conn, None) == []


def test_weight_moves_the_ranking_from_clip_to_the_model(db):
    conn = db[0]
    alice = _owner(conn)
    clip_first = _frame(conn, alice, 1.0, _vector(0.0, 512))
    model_first = _frame(conn, alice, 2.0, _vector(0.8, 512))
    _model_vector(conn, alice, clip_first, _vector(0.8))
    _model_vector(conn, alice, model_first, _vector(0.0))

    assert _ids(_search(conn, alice, weight=0.0)) == [clip_first, model_first]
    assert _ids(_search(conn, alice, weight=1.0)) == [model_first, clip_first]
    for similarity, clip in [(row[1], row[2]) for row in _search(conn, alice, weight=0.0)]:
        assert similarity == pytest.approx(clip)


def test_the_model_score_is_mapped_onto_the_clip_scale(db):
    conn = db[0]
    alice = _owner(conn)
    frame = _frame(conn, alice, 1.0, _vector(0.0, 512))
    _model_vector(conn, alice, frame, _vector(0.0))

    (_id, similarity, clip), = _search(conn, alice, weight=0.5, offset=0.2, slope=0.5)
    assert clip == pytest.approx(1.0)
    assert similarity == pytest.approx(0.5 * 1.0 + 0.5 * (0.2 + 0.5 * 1.0))


def test_frames_without_a_usable_model_vector_keep_their_clip_score(db):
    conn = db[0]
    alice = _owner(conn)
    usable = _frame(conn, alice, 0.0, _vector(0.2, 512))
    _model_vector(conn, alice, usable, _vector(0.0))
    missing = _frame(conn, alice, 1.0, _vector(0.3, 512))
    other_dims = _frame(conn, alice, 2.0, _vector(0.4, 512))
    _model_vector(conn, alice, other_dims, _vector(0.0, 4))
    other_model = _frame(conn, alice, 3.0, _vector(0.5, 512))
    _model_vector(conn, alice, other_model, _vector(0.0), model="other-model")
    zero = _frame(conn, alice, 4.0, _vector(0.6, 512))
    _model_vector(conn, alice, zero, _zero())

    rows = {row[0]: row for row in _search(conn, alice, weight=1.0, offset=0.0, slope=1.0)}
    assert set(rows) == {usable, missing, other_dims, other_model, zero}
    assert rows[usable][1] != pytest.approx(rows[usable][2])
    for frame in (missing, other_dims, other_model, zero):
        assert rows[frame][1] == pytest.approx(rows[frame][2])
    assert _ids(_search(conn, alice, weight=0.9, model_query=None)) == [usable, missing, other_dims, other_model, zero]


def test_a_zero_model_query_keeps_the_clip_order(db):
    conn = db[0]
    alice = _owner(conn)
    frames = [_frame(conn, alice, float(i), _vector(0.1 * i, 512)) for i in range(3)]
    for frame in frames:
        _model_vector(conn, alice, frame, _vector(0.5))

    assert _ids(_search(conn, alice, weight=0.9, model_query=_zero())) == frames


def test_weights_outside_zero_to_one_are_clamped(db):
    conn = db[0]
    alice = _owner(conn)
    clip_first = _frame(conn, alice, 1.0, _vector(0.0, 512))
    model_first = _frame(conn, alice, 2.0, _vector(0.8, 512))
    _model_vector(conn, alice, clip_first, _vector(0.8))
    _model_vector(conn, alice, model_first, _vector(0.0))

    assert _search(conn, alice, weight=-3.0) == _search(conn, alice, weight=0.0)
    assert _search(conn, alice, weight=7.0) == _search(conn, alice, weight=1.0)
    assert _search(conn, alice, weight=None) == _search(conn, alice, weight=0.0)


def test_a_frame_without_a_clip_score_ranks_by_the_model(db):
    conn = db[0]
    alice = _owner(conn)
    scored = _frame(conn, alice, 1.0, _vector(0.5, 512))
    _model_vector(conn, alice, scored, _vector(0.5))
    no_clip = _frame(conn, alice, 2.0, _zero(512))
    _model_vector(conn, alice, no_clip, _vector(0.0))

    rows = {row[0]: row for row in _search(conn, alice, weight=0.5, offset=0.0, slope=1.0)}
    assert rows[no_clip][2] is None
    assert rows[no_clip][1] == pytest.approx(1.0)
    assert _ids(_search(conn, alice, weight=0.5, offset=0.0, slope=1.0)) == [no_clip, scored]


def test_restrictions_exclusions_and_limits(db):
    conn = db[0]
    alice = _owner(conn)
    frames = [_frame(conn, alice, float(i), _vector(0.1 * i, 512)) for i in range(4)]

    assert _ids(_search(conn, alice, restrict=[])) == []
    assert _ids(_search(conn, alice, restrict=frames[2:])) == frames[2:]
    assert _ids(_search(conn, alice, exclude=frames[:1])) == frames[1:]
    assert _ids(_search(conn, alice, match_count=2)) == frames[:2]
    assert _ids(_search(conn, alice, match_count=0)) == []


def test_only_service_role_can_execute_and_rollback_drops_it(db):
    conn, migrate, schema, roles = db
    target = f"{schema}.{NAME}({SIGNATURE.lower()})"
    for role in ("anon", "authenticated"):
        assert not conn.execute("SELECT has_function_privilege(%s, %s, 'EXECUTE')", (roles[role], target)).fetchone()[0]
    assert conn.execute(
        "SELECT has_function_privilege(%s, %s, 'EXECUTE')", (roles["service_role"], target)
    ).fetchone()[0]

    migrate("030_visual_search_combined.sql")
    migrate("030_visual_search_combined_rollback.sql")
    assert conn.execute("SELECT to_regprocedure(%s)", (target,)).fetchone()[0] is None
    assert conn.execute("SELECT count(*) FROM schema_migrations WHERE version = '030'").fetchone()[0] == 0
