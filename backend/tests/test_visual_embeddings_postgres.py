"""Migration 029's per-model image vectors against Postgres: two owners, one shared video_hash.

Skipped unless TEST_DATABASE_URL points at a scratch database with pgvector (and psycopg
is installed). Everything runs in one schema inside a transaction that is rolled back.
"""
import os
import re
import uuid
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
SHARED = "shared-hash"
SIGLIP = "google/siglip-base-patch16-224"


def _vector(tilt=0.0, dims=768):
    values = [0.0] * dims
    values[0] = 1.0
    values[1] = tilt
    return str(values)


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
    schema = f"visual_embeddings_{uuid.uuid4().hex}"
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
        yield connection, migrate, schema, roles
    finally:
        connection.rollback()
        connection.close()


def _owner(conn):
    owner = uuid.uuid4()
    conn.execute("INSERT INTO user_profiles (id) VALUES (%s)", (owner,))
    return owner


def _frame(conn, owner, start, video_hash=SHARED, caption=None):
    return conn.execute(
        "INSERT INTO image_embeddings (user_id, video_hash, segment_id, start_time, end_time, speaker, "
        "screenshot_url, caption) VALUES (%s, %s, %s, %s, %s, 'S', %s, %s) RETURNING id",
        (owner, video_hash, f"seg-{start}", start, start + 1.0, f"{owner}/{video_hash}/{start}.jpg", caption),
    ).fetchone()[0]


def _vec(conn, owner, frame_id, tilt, video_hash=SHARED, model=SIGLIP, dims=768):
    conn.execute(
        "INSERT INTO image_visual_embeddings (user_id, video_hash, image_embedding_id, embedding_model, embedding) "
        "VALUES (%s, %s, %s, %s, %s::vector)",
        (owner, video_hash, frame_id, model, _vector(tilt, dims)),
    )


def _search(conn, owner, match_count=60, exclude=None, model=SIGLIP, dims=768):
    return [row[0] for row in conn.execute(
        "SELECT id FROM search_video_images_by_model(%s, %s, %s, %s::vector, %s, %s::uuid[])",
        (owner, SHARED, model, _vector(0.0, dims), match_count, exclude or []),
    ).fetchall()]


def test_owner_gets_all_their_frames_even_when_another_owner_is_closer(db):
    conn = db[0]
    alice, bob = _owner(conn), _owner(conn)
    own = []
    for i in range(3):
        frame = _frame(conn, alice, 10.0 * i)
        _vec(conn, alice, frame, tilt=0.3 + 0.2 * i)
        own.append(frame)
    for i in range(5):
        _vec(conn, bob, _frame(conn, bob, 10.0 * i), tilt=0.0)

    assert _search(conn, alice, match_count=3) == own
    assert _search(conn, None) == []


def test_model_dimension_and_exclusions_filter_the_search(db):
    conn = db[0]
    alice = _owner(conn)
    frames = [_frame(conn, alice, 10.0 * i) for i in range(3)]
    for i, frame in enumerate(frames):
        _vec(conn, alice, frame, tilt=0.1 * i)
    _vec(conn, alice, frames[0], tilt=0.0, model="other-model", dims=4)

    assert _search(conn, alice) == frames
    assert _search(conn, alice, exclude=[frames[0]]) == frames[1:]
    assert _search(conn, alice, model="other-model", dims=4) == [frames[0]]
    assert _search(conn, alice, dims=4) == []  # a query of another dimension matches nothing


def test_coverage_counts_only_the_owners_frames_of_the_video(db):
    conn = db[0]
    alice, bob = _owner(conn), _owner(conn)
    covered = _frame(conn, alice, 1.0)
    _frame(conn, alice, 2.0)
    _vec(conn, alice, covered, tilt=0.0)
    _vec(conn, bob, _frame(conn, bob, 1.0), tilt=0.0)

    def coverage(owner):
        return conn.execute(
            "SELECT * FROM visual_embedding_coverage(%s, %s, %s)", (owner, SHARED, SIGLIP)
        ).fetchone()

    assert coverage(alice) == (2, 1)
    assert coverage(bob) == (1, 1)
    assert coverage(None) == (0, 0)


def test_discovery_finds_videos_with_missing_vectors_and_deleting_a_frame_cascades(db):
    conn = db[0]
    alice, bob = _owner(conn), _owner(conn)
    done = _frame(conn, alice, 1.0, video_hash="done")
    _vec(conn, alice, done, tilt=0.0, video_hash="done")
    _frame(conn, bob, 1.0, video_hash="todo")

    missing = conn.execute("SELECT * FROM videos_missing_visual_embeddings(%s, 10)", (SIGLIP,)).fetchall()
    assert missing == [(bob, "todo")]

    conn.execute("DELETE FROM image_embeddings WHERE id = %s", (done,))
    assert conn.execute("SELECT count(*) FROM image_visual_embeddings").fetchone()[0] == 0


def test_a_vector_cannot_attach_to_another_owners_frame(db):
    psycopg = pytest.importorskip("psycopg")
    conn = db[0]
    alice, bob = _owner(conn), _owner(conn)
    alice_frame = _frame(conn, alice, 1.0)
    conn.execute("SAVEPOINT attach")
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _vec(conn, bob, alice_frame, tilt=0.0)
    conn.execute("ROLLBACK TO SAVEPOINT attach")


def test_only_service_role_can_execute_and_rollback_drops_everything(db):
    conn, migrate, schema, roles = db
    for name, signature in (
        ("search_video_images_by_model", "uuid, text, text, vector, integer, uuid[]"),
        ("visual_embedding_coverage", "uuid, text, text"),
        ("videos_missing_visual_embeddings", "text, integer"),
    ):
        target = f"{schema}.{name}({signature})"
        for role in ("anon", "authenticated"):
            assert not conn.execute(
                "SELECT has_function_privilege(%s, %s, 'EXECUTE')", (roles[role], target)
            ).fetchone()[0]
        assert conn.execute(
            "SELECT has_function_privilege(%s, %s, 'EXECUTE')", (roles["service_role"], target)
        ).fetchone()[0]

    migrate("029_visual_embeddings_per_model.sql")  # applying twice is safe
    migrate("029_visual_embeddings_per_model_rollback.sql")
    assert conn.execute("SELECT to_regclass(%s)", (f"{schema}.image_visual_embeddings",)).fetchone()[0] is None
    assert conn.execute("SELECT count(*) FROM schema_migrations WHERE version = '029'").fetchone()[0] == 0
