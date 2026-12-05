"""Migration 031 against a scratch Postgres: chat vision claims are owner-scoped and capped.

Skipped unless TEST_DATABASE_URL points at a scratch database (make check unsets it).
"""
import os
import re
import uuid
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
VIDEO = "video-031"
MODEL = "bge-small"
CLAIM = "claim_chat_vision_calls"
CLAIM_SIGNATURE = "uuid, text, text, uuid[], uuid[], integer, integer, integer, integer, integer"
RELEASE = "release_chat_caption_frames"
RELEASE_SIGNATURE = "uuid, text, uuid[], timestamp with time zone"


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
    schema = f"chat_vision_{uuid.uuid4().hex}"
    roles = {name: f"{name}_{uuid.uuid4().hex}" for name in ("anon", "authenticated", "service_role")}
    try:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        connection.execute(sql.SQL("SET LOCAL search_path = {}, public").format(sql.Identifier(schema)))
        for role in roles.values():
            connection.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
        connection.execute("""
            CREATE TABLE schema_migrations (version text PRIMARY KEY);
            CREATE TABLE user_profiles (id uuid PRIMARY KEY);
            CREATE TABLE image_embeddings (
              id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL, video_hash text NOT NULL,
              segment_id text NOT NULL, start_time double precision, screenshot_url text,
              caption text, caption_embedding vector(384), caption_embedding_model text,
              caption_attempted_at timestamptz, caption_attempts smallint NOT NULL DEFAULT 0,
              UNIQUE (user_id, id));
        """)

        def migrate(name):
            source = (BACKEND / "sql" / "migrations" / name).read_text()
            source = re.sub(r"\bpublic\b", schema, source)
            source = source.replace(f"SET search_path = {schema}", f"SET search_path = {schema}, public")
            source = re.sub(r"(?m)^BEGIN;\s*$|^COMMIT;\s*$", "", source)
            for original, role in roles.items():
                source = re.sub(rf"\b{original}\b", role, source)
            connection.execute(source)

        migrate("031_chat_vision_budget.sql")
        yield connection, migrate, schema, roles
    finally:
        connection.rollback()
        connection.close()


def _owner(conn):
    owner = uuid.uuid4()
    conn.execute("INSERT INTO user_profiles (id) VALUES (%s)", (owner,))
    return owner


def _frame(conn, owner, start, caption=None, video_hash=VIDEO, url=True):
    return conn.execute(
        "INSERT INTO image_embeddings (user_id, video_hash, segment_id, start_time, screenshot_url, caption, "
        "caption_embedding_model) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (owner, video_hash, f"seg-{start}", start, f"{owner}/{video_hash}/{start}.jpg" if url else None,
         caption, MODEL if caption else None),
    ).fetchone()[0]


def _claim(conn, owner, checks=(), captions=(), turn_limit=4, daily=300, video_limit=200, video_hash=VIDEO):
    return conn.execute(
        f"SELECT image_id, call_kind, frame_claimed_at FROM {CLAIM}(%s, %s, %s, %s::uuid[], %s::uuid[], %s, %s, %s)",
        (owner, video_hash, MODEL, list(checks), list(captions), turn_limit, video_limit, daily),
    ).fetchall()


def _usage(conn, owner=None):
    if owner is None:
        return conn.execute("SELECT count(*) FROM chat_vision_usage").fetchone()[0]
    return conn.execute("SELECT count(*) FROM chat_vision_usage WHERE user_id = %s", (owner,)).fetchone()[0]


def test_another_owners_frames_are_never_claimed_or_touched(db):
    conn = db[0]
    alice, bob = _owner(conn), _owner(conn)
    frames = [_frame(conn, alice, t) for t in (1, 2, 3, 4)]

    assert _claim(conn, bob, checks=frames[:2], captions=frames[2:]) == []
    assert _usage(conn) == 0
    rows = conn.execute(
        "SELECT caption_attempts, caption_attempted_at, caption_origin FROM image_embeddings WHERE id = ANY(%s)",
        (frames,),
    ).fetchall()
    assert rows == [(0, None, "ingest")] * 4


def test_a_null_owner_or_zero_turn_limit_claims_nothing(db):
    conn = db[0]
    alice = _owner(conn)
    frame = _frame(conn, alice, 1)
    assert _claim(conn, None, checks=[frame]) == []
    assert _claim(conn, alice, checks=[frame], turn_limit=0) == []
    assert _usage(conn) == 0


def test_checks_come_first_and_one_turn_never_exceeds_four_calls(db):
    conn = db[0]
    alice = _owner(conn)
    checks = [_frame(conn, alice, t) for t in (1, 2, 3)]
    captions = [_frame(conn, alice, t) for t in (10, 11, 12, 13)]

    rows = _claim(conn, alice, checks=checks, captions=captions, turn_limit=99)

    assert [(r[0], r[1]) for r in rows] == [(c, "check") for c in checks] + [(captions[0], "caption")]
    assert rows[3][2] is not None
    assert _usage(conn, alice) == 4
    origin = conn.execute("SELECT caption_origin, caption_attempts FROM image_embeddings WHERE id = %s",
                          (captions[0],)).fetchone()
    assert origin == ("chat", 1)


def test_results_keep_the_callers_order_and_skip_duplicates_and_frames_without_screenshots(db):
    conn = db[0]
    alice = _owner(conn)
    a, b, c = (_frame(conn, alice, t) for t in (5, 1, 3))
    no_url = _frame(conn, alice, 7, url=False)
    rows = _claim(conn, alice, checks=[c, no_url, a, c, b])
    assert [r[0] for r in rows] == [c, a, b]
    assert _usage(conn, alice) == 3


def test_the_rolling_day_cap_counts_both_kinds_and_leaves_frames_alone(db):
    conn = db[0]
    alice = _owner(conn)
    seed = _frame(conn, alice, 0)
    conn.execute(
        "INSERT INTO chat_vision_usage (user_id, video_hash, image_embedding_id, kind) "
        "SELECT %s, %s, %s, 'check' FROM generate_series(1, 298)",
        (alice, VIDEO, seed),
    )
    conn.execute(
        "INSERT INTO chat_vision_usage (user_id, video_hash, image_embedding_id, kind, created_at) "
        "SELECT %s, %s, %s, 'check', now() - interval '25 hours' FROM generate_series(1, 50)",
        (alice, VIDEO, seed),
    )
    checks = [_frame(conn, alice, t) for t in (1, 2)]
    captions = [_frame(conn, alice, t) for t in (10, 11)]

    rows = _claim(conn, alice, checks=checks, captions=captions, daily=10_000)

    assert [r[1] for r in rows] == ["check", "check"]
    assert conn.execute(
        "SELECT count(*) FROM image_embeddings WHERE id = ANY(%s) AND caption_attempts = 0", (captions,)
    ).fetchone()[0] == 2


def test_the_per_video_caption_cap_and_captioned_or_leased_frames(db):
    conn = db[0]
    alice = _owner(conn)
    seed = _frame(conn, alice, 0)
    conn.execute(
        "INSERT INTO chat_vision_usage (user_id, video_hash, image_embedding_id, kind, created_at) "
        "SELECT %s, %s, %s, 'caption', now() - interval '3 days' FROM generate_series(1, 199)",
        (alice, VIDEO, seed),
    )
    captioned = _frame(conn, alice, 1, caption="two people talk")
    conn.execute("UPDATE image_embeddings SET caption_embedding = %s::vector WHERE id = %s",
                 (str([0.1] * 384), captioned))
    leased = _frame(conn, alice, 2)
    conn.execute("UPDATE image_embeddings SET caption_attempted_at = now() WHERE id = %s", (leased,))
    free = [_frame(conn, alice, t) for t in (3, 4)]

    rows = _claim(conn, alice, captions=[captioned, leased, *free])

    assert [(r[0], r[1]) for r in rows] == [(free[0], "caption")]


def test_release_hands_back_the_attempt_and_the_ingest_origin(db):
    conn = db[0]
    alice, bob = _owner(conn), _owner(conn)
    frame = _frame(conn, alice, 1)
    (image_id, _, claimed_at), = _claim(conn, alice, captions=[frame])

    assert conn.execute(f"SELECT {RELEASE}(%s, %s, %s, %s)", (bob, VIDEO, [frame], claimed_at)).fetchone()[0] == 0
    assert conn.execute(f"SELECT {RELEASE}(%s, %s, %s, %s)", (alice, VIDEO, [frame], claimed_at)).fetchone()[0] == 1
    row = conn.execute(
        "SELECT caption_attempts, caption_attempted_at, caption_origin FROM image_embeddings WHERE id = %s", (frame,)
    ).fetchone()
    assert row == (0, None, "ingest")
    assert _usage(conn, alice) == 1


def test_only_service_role_can_execute_usage_is_append_only_and_rollback_drops_everything(db):
    conn, migrate, schema, roles = db
    for name, signature in ((CLAIM, CLAIM_SIGNATURE), (RELEASE, RELEASE_SIGNATURE)):
        target = f"{schema}.{name}({signature})"
        for role in ("anon", "authenticated"):
            assert not conn.execute(
                "SELECT has_function_privilege(%s, %s, 'EXECUTE')", (roles[role], target)
            ).fetchone()[0]
        assert conn.execute(
            "SELECT has_function_privilege(%s, %s, 'EXECUTE')", (roles["service_role"], target)
        ).fetchone()[0]
    table = f"{schema}.chat_vision_usage"
    for privilege, expected in (("SELECT", True), ("INSERT", True), ("UPDATE", False), ("DELETE", False)):
        assert conn.execute(
            "SELECT has_table_privilege(%s, %s, %s)", (roles["service_role"], table, privilege)
        ).fetchone()[0] is expected
    for role in ("anon", "authenticated"):
        assert not conn.execute("SELECT has_table_privilege(%s, %s, 'SELECT')", (roles[role], table)).fetchone()[0]

    migrate("031_chat_vision_budget.sql")
    migrate("031_chat_vision_budget_rollback.sql")
    assert conn.execute("SELECT to_regclass(%s)", (table,)).fetchone()[0] is None
    assert conn.execute(
        "SELECT count(*) FROM information_schema.columns WHERE table_schema = %s AND column_name = 'caption_origin'",
        (schema,),
    ).fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM schema_migrations WHERE version = '031'").fetchone()[0] == 0


def test_recaptioning_an_ingest_caption_for_a_new_model_keeps_its_ingest_origin(db):
    conn = db[0]
    alice = _owner(conn)
    old_model = _frame(conn, alice, 1, caption="a man at a desk")
    conn.execute("UPDATE image_embeddings SET caption_embedding_model = 'older-model' WHERE id = %s", (old_model,))

    rows = _claim(conn, alice, captions=[old_model])

    assert [r[0] for r in rows] == [old_model]
    assert conn.execute(
        "SELECT caption_origin FROM image_embeddings WHERE id = %s", (old_model,)
    ).fetchone()[0] == "ingest"
