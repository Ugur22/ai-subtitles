"""Migration 027's workspace search against Postgres: two owners, one shared file.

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
BGE = "BAAI/bge-small-en-v1.5"
SHARED = "shared-hash"


def _vector(axis=0, tilt=0.0):
    values = [0.0] * 384
    values[axis] = 1.0
    values[1 if axis == 0 else 0] = tilt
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
    schema = f"workspace_search_{uuid.uuid4().hex}"
    roles = {name: f"{name}_{uuid.uuid4().hex}" for name in ("anon", "authenticated", "service_role")}
    try:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        connection.execute(sql.SQL("SET LOCAL search_path = {}, public").format(sql.Identifier(schema)))
        for role in roles.values():
            connection.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
        connection.execute("""
            CREATE TABLE schema_migrations (version text PRIMARY KEY);
            CREATE TABLE jobs (
              id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid, video_hash text,
              filename text NOT NULL, status text NOT NULL, created_at timestamptz NOT NULL);
            CREATE TABLE transcript_embeddings_v2 (
              id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL, video_hash text NOT NULL,
              embedding_model text NOT NULL, index_config text NOT NULL DEFAULT 'chunk_size_3',
              chunk_index integer NOT NULL, start_time double precision NOT NULL,
              end_time double precision NOT NULL, start_timestamp text NOT NULL, end_timestamp text NOT NULL,
              speaker text, segment_count integer NOT NULL DEFAULT 1, chunk_text text NOT NULL,
              embedding vector(384) NOT NULL);
        """)

        def migrate(name):
            source = (BACKEND / "sql" / "migrations" / name).read_text()
            source = re.sub(r"\bpublic\b", schema, source)
            source = source.replace(f"SET search_path = {schema}", f"SET search_path = {schema}, public")
            source = re.sub(r"(?m)^BEGIN;\s*$|^COMMIT;\s*$", "", source)
            for original, role in roles.items():
                source = re.sub(rf"\b{original}\b", role, source)
            connection.execute(source)

        migrate("027_workspace_transcript_search.sql")
        yield connection, migrate, schema, roles
    finally:
        connection.rollback()
        connection.close()


def _job(conn, owner, video_hash, filename, status="completed", age_days=0):
    return conn.execute(
        "INSERT INTO jobs (user_id, video_hash, filename, status, created_at) "
        "VALUES (%s, %s, %s, %s, now() - make_interval(days => %s)) RETURNING id",
        (owner, video_hash, filename, status, age_days),
    ).fetchone()[0]


def _chunk(conn, owner, video_hash, index, text, tilt, model=BGE):
    conn.execute(
        "INSERT INTO transcript_embeddings_v2 (user_id, video_hash, embedding_model, chunk_index, start_time, "
        "end_time, start_timestamp, end_timestamp, speaker, chunk_text, embedding) "
        "VALUES (%s, %s, %s, %s, %s, %s, '00:00:00', '00:00:05', 'Alex', %s, %s::vector)",
        (owner, video_hash, model, index, index * 5.0, index * 5.0 + 5, text, _vector(tilt=tilt)),
    )


def _search(conn, owner, match_count=12, per_video=4):
    return conn.execute(
        "SELECT video_hash, job_id, filename, chunk_text FROM search_workspace_transcript_chunks"
        "(%s, %s::vector, %s, %s, %s, 'chunk_size_3')",
        (owner, _vector(), BGE, match_count, per_video),
    ).fetchall()


def test_owner_sees_only_their_completed_videos(db):
    conn = db[0]
    alice, bob = uuid.uuid4(), uuid.uuid4()
    _job(conn, alice, SHARED, "old-a.mp4", age_days=3)
    alice_job = _job(conn, alice, SHARED, "a.mp4")
    bob_job = _job(conn, bob, SHARED, "b.mp4")
    _job(conn, alice, "failed-hash", "failed.mp4", status="failed")
    _chunk(conn, alice, SHARED, 0, "A-OWN", tilt=0.5)
    _chunk(conn, bob, SHARED, 0, "B-SECRET", tilt=0.0)          # closer to the query than any of A's
    _chunk(conn, alice, "failed-hash", 0, "A-FAILED", tilt=0.1)  # no completed job
    _chunk(conn, alice, "orphan-hash", 0, "A-ORPHAN", tilt=0.1)  # no job at all
    _chunk(conn, alice, SHARED, 1, "A-OTHER-MODEL", tilt=0.0, model="other")

    assert _search(conn, alice) == [(SHARED, alice_job, "a.mp4", "A-OWN")]
    assert _search(conn, bob) == [(SHARED, bob_job, "b.mp4", "B-SECRET")]
    assert _search(conn, None) == []


def test_per_video_cap_and_ranking(db):
    conn = db[0]
    alice = uuid.uuid4()
    _job(conn, alice, "v1", "one.mp4")
    _job(conn, alice, "v2", "two.mp4")
    for i in range(5):
        _chunk(conn, alice, "v1", i, f"v1-{i}", tilt=0.01 * i)
    _chunk(conn, alice, "v2", 0, "v2-0", tilt=0.5)

    rows = _search(conn, alice, match_count=10, per_video=2)
    assert [row[3] for row in rows] == ["v1-0", "v1-1", "v2-0"]
    assert [row[3] for row in _search(conn, alice, match_count=1, per_video=2)] == ["v1-0"]


def test_index_coverage_counts_only_the_owner(db):
    conn = db[0]
    alice, bob = uuid.uuid4(), uuid.uuid4()
    _job(conn, alice, "v1", "one.mp4")
    _job(conn, alice, "v2", "two.mp4")
    _job(conn, bob, "v3", "three.mp4")
    _chunk(conn, alice, "v1", 0, "x", tilt=0.0)
    _chunk(conn, bob, "v2", 0, "bob indexed alice's file", tilt=0.0)
    _chunk(conn, bob, "v3", 0, "y", tilt=0.0)

    coverage = conn.execute(
        "SELECT * FROM workspace_transcript_index_coverage(%s, %s, 'chunk_size_3')", (alice, BGE)
    ).fetchone()
    assert coverage == (2, 1)
    assert conn.execute(
        "SELECT * FROM workspace_transcript_index_coverage(NULL, %s, 'chunk_size_3')", (BGE,)
    ).fetchone() == (0, 0)


def test_only_service_role_can_execute_and_rollback_drops_everything(db):
    conn, migrate, schema, roles = db
    for name, signature in (
        ("search_workspace_transcript_chunks", "uuid, vector, text, integer, integer, text"),
        ("workspace_transcript_index_coverage", "uuid, text, text"),
    ):
        target = f"{schema}.{name}({signature})"
        for role in ("anon", "authenticated"):
            assert not conn.execute(
                "SELECT has_function_privilege(%s, %s, 'EXECUTE')", (roles[role], target)
            ).fetchone()[0]
        assert conn.execute(
            "SELECT has_function_privilege(%s, %s, 'EXECUTE')", (roles["service_role"], target)
        ).fetchone()[0]

    migrate("027_workspace_transcript_search.sql")  # applying twice is safe
    migrate("027_workspace_transcript_search_rollback.sql")
    remaining = conn.execute(
        "SELECT proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = %s AND p.proname IN "
        "('search_workspace_transcript_chunks', 'workspace_transcript_index_coverage')",
        (schema,),
    ).fetchall()
    assert remaining == []
    assert conn.execute("SELECT count(*) FROM schema_migrations WHERE version = '027'").fetchone()[0] == 0
