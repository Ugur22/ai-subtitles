"""Migration 028's screenshot search against Postgres: two owners, one shared video_hash.

Skipped unless TEST_DATABASE_URL points at a scratch database with pgvector (and
psycopg is installed). Everything runs in one schema inside a transaction that is
rolled back.
"""
import os
import re
import uuid
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
SHARED = "shared-hash"


def _vector(tilt=0.0):
    values = [0.0] * 512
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
    schema = f"visual_search_{uuid.uuid4().hex}"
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
              speaker text, screenshot_url text, caption text, embedding vector(512) NOT NULL);
            CREATE INDEX ON image_embeddings USING hnsw (embedding vector_cosine_ops);
        """)

        def migrate(name):
            source = (BACKEND / "sql" / "migrations" / name).read_text()
            source = re.sub(r"\bpublic\b", schema, source)
            source = source.replace(f"SET search_path = {schema}", f"SET search_path = {schema}, public")
            source = re.sub(r"(?m)^BEGIN;\s*$|^COMMIT;\s*$", "", source)
            for original, role in roles.items():
                source = re.sub(rf"\b{original}\b", role, source)
            connection.execute(source)

        migrate("028_visual_search_exact_scan.sql")
        yield connection, migrate, schema, roles
    finally:
        connection.rollback()
        connection.close()


def _frame(conn, owner, start, tilt, video_hash=SHARED, caption=None):
    return conn.execute(
        "INSERT INTO image_embeddings (user_id, video_hash, segment_id, start_time, end_time, "
        "speaker, screenshot_url, caption, embedding) "
        "VALUES (%s, %s, %s, %s, %s, 'SPEAKER_00', %s, %s, %s::vector) RETURNING id",
        (owner, video_hash, f"seg-{start}", start, start + 1.0, f"{owner}/{video_hash}/{start}.jpg",
         caption, _vector(tilt)),
    ).fetchone()[0]


def _search(conn, owner, match_count=60, exclude=None, video_hash=SHARED):
    return conn.execute(
        "SELECT id, caption FROM search_video_images_exact(%s, %s, %s::vector, %s, %s::uuid[])",
        (owner, video_hash, _vector(), match_count, exclude or []),
    ).fetchall()


def test_owner_gets_all_their_frames_even_when_another_owner_is_closer(db):
    conn = db[0]
    alice, bob = uuid.uuid4(), uuid.uuid4()
    own = [_frame(conn, alice, 10.0 * i, tilt=0.3 + 0.2 * i, caption="a caption" if i == 1 else None)
           for i in range(3)]
    for i in range(5):
        _frame(conn, bob, 10.0 * i, tilt=0.0)  # same video_hash, nearer to the query than any of Alice's
    _frame(conn, alice, 0.0, tilt=0.0, video_hash="other-video")

    # match_count equals Alice's frame count: Bob's frames must not take LIMIT slots.
    assert _search(conn, alice, match_count=3) == [(own[0], None), (own[1], "a caption"), (own[2], None)]
    assert _search(conn, None) == []


def test_exclusions_skip_inspected_frames_and_are_capped(db):
    conn = db[0]
    alice = uuid.uuid4()
    own = [_frame(conn, alice, 10.0 * i, tilt=0.1 * i) for i in range(3)]

    assert [row[0] for row in _search(conn, alice, exclude=[own[0]])] == own[1:]
    padding = [uuid.uuid4() for _ in range(200)]
    assert [row[0] for row in _search(conn, alice, exclude=padding + [own[0]])] == own


def test_match_count_is_capped(db):
    conn = db[0]
    alice = uuid.uuid4()
    conn.execute(
        "INSERT INTO image_embeddings (user_id, video_hash, segment_id, start_time, end_time, embedding) "
        "SELECT %s, %s, 'seg-' || n, n, n + 1, %s::vector FROM generate_series(1, 205) AS n",
        (alice, SHARED, _vector(0.1)),
    )
    assert len(_search(conn, alice, match_count=500)) == 200
    assert _search(conn, alice, match_count=0) == []
    assert _search(conn, alice, match_count=-5) == []


def test_embedding_lookup_returns_only_the_owners_frames_and_caps_ids(db):
    conn = db[0]
    alice, bob = uuid.uuid4(), uuid.uuid4()
    alice_frame = _frame(conn, alice, 1.0, tilt=0.2)
    bob_frame = _frame(conn, bob, 1.0, tilt=0.2)
    other_video = _frame(conn, alice, 1.0, tilt=0.2, video_hash="other-video")

    def lookup(owner, ids):
        return conn.execute(
            "SELECT id FROM image_clip_embeddings_by_ids(%s, %s, %s::uuid[])", (owner, SHARED, ids)
        ).fetchall()

    assert lookup(alice, [alice_frame, bob_frame, other_video]) == [(alice_frame,)]
    assert lookup(bob, [alice_frame]) == []
    assert lookup(None, [alice_frame]) == []
    assert lookup(alice, [uuid.uuid4() for _ in range(64)] + [alice_frame]) == []


def test_only_service_role_can_execute_and_rollback_drops_everything(db):
    conn, migrate, schema, roles = db
    for name, signature in (
        ("search_video_images_exact", "uuid, text, vector, integer, uuid[]"),
        ("image_clip_embeddings_by_ids", "uuid, text, uuid[]"),
    ):
        target = f"{schema}.{name}({signature})"
        for role in ("anon", "authenticated"):
            assert not conn.execute(
                "SELECT has_function_privilege(%s, %s, 'EXECUTE')", (roles[role], target)
            ).fetchone()[0]
        assert conn.execute(
            "SELECT has_function_privilege(%s, %s, 'EXECUTE')", (roles["service_role"], target)
        ).fetchone()[0]

    migrate("028_visual_search_exact_scan.sql")  # applying twice is safe
    migrate("028_visual_search_exact_scan_rollback.sql")
    remaining = conn.execute(
        "SELECT proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = %s AND p.proname IN ('search_video_images_exact', 'image_clip_embeddings_by_ids')",
        (schema,),
    ).fetchall()
    assert remaining == []
    assert conn.execute("SELECT count(*) FROM schema_migrations WHERE version = '028'").fetchone()[0] == 0
