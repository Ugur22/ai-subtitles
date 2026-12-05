"""Offline checks of migration 031: chat vision claims are owner-scoped, capped and append-only.

The behaviour is tested against Postgres in test_chat_vision_budget_postgres.py (skipped
without TEST_DATABASE_URL); these string checks run in make check and back the mutation
controls.
"""
import re
from pathlib import Path

from sql_migrations import declared_types, live_function, sql_code

MIGRATIONS = Path(__file__).resolve().parents[1] / "sql" / "migrations"
FORWARD = (MIGRATIONS / "031_chat_vision_budget.sql").read_text(encoding="utf-8")
ROLLBACK = (MIGRATIONS / "031_chat_vision_budget_rollback.sql").read_text(encoding="utf-8")
SCHEMA = (MIGRATIONS.parent / "image_embeddings_schema.sql").read_text(encoding="utf-8")
CLAIM = "claim_chat_vision_calls"
CLAIM_SIGNATURE = "UUID, TEXT, TEXT, UUID[], UUID[], INTEGER, INTEGER, INTEGER, INTEGER, INTEGER"
RELEASE = "release_chat_caption_frames"
RELEASE_SIGNATURE = "UUID, TEXT, UUID[], TIMESTAMPTZ"


def _section(body, start, end):
    return body[body.index(start):body.index(end, body.index(start))]


def test_signatures_match_definitions_grants_and_rollback():
    for name, signature in ((CLAIM, CLAIM_SIGNATURE), (RELEASE, RELEASE_SIGNATURE)):
        assert declared_types(live_function(name)) == signature
        target = f"public.{name}({signature})"
        assert f"REVOKE ALL ON FUNCTION {target} FROM PUBLIC, anon, authenticated;" in FORWARD
        assert f"GRANT EXECUTE ON FUNCTION {target} TO service_role;" in FORWARD
        assert f"DROP FUNCTION IF EXISTS {target};" in ROLLBACK


def test_functions_are_not_security_definer_and_pin_the_search_path():
    for name in (CLAIM, RELEASE):
        function = live_function(name)
        assert "SECURITY DEFINER" not in function.upper()
        assert "SET search_path = public" in function


def test_the_schema_file_mirrors_the_migration():
    for name in (CLAIM, RELEASE):
        assert sql_code(live_function(name)) in sql_code(SCHEMA)
    assert "CREATE TABLE IF NOT EXISTS public.chat_vision_usage" in SCHEMA


def test_limits_are_clamped_to_the_adr_maxima():
    body = sql_code(live_function(CLAIM))
    assert "turn_cap INTEGER := LEAST(GREATEST(COALESCE(turn_limit, 0), 0), 4);" in body
    assert "video_cap INTEGER := LEAST(GREATEST(COALESCE(video_caption_limit, 0), 0), 200);" in body
    assert "daily_cap INTEGER := LEAST(GREATEST(COALESCE(user_daily_limit, 0), 0), 300);" in body


def test_checks_and_captions_share_one_turn_and_day_budget():
    body = sql_code(live_function(CLAIM))
    assert "GET DIAGNOSTICS checks_granted = ROW_COUNT;" in body
    assert (
        "caption_slots := LEAST(turn_cap - checks_granted, daily_cap - used_today - checks_granted, "
        "video_cap - used_video);"
    ) in body
    assert "u.created_at > now() - INTERVAL '24 hours'" in body
    assert "pg_advisory_xact_lock(" in body


def test_a_null_owner_returns_before_anything_is_read_or_written():
    body = sql_code(live_function(CLAIM))
    guard = body.index("IF p_user_id IS NULL OR target_video_hash IS NULL OR turn_cap = 0 THEN")
    assert guard < body.index("pg_advisory_xact_lock(") < body.index("INSERT INTO chat_vision_usage")


def test_every_frame_lookup_and_update_is_scoped_to_the_owner_and_video():
    body = sql_code(live_function(CLAIM))
    owner = "ie.user_id = p_user_id AND ie.video_hash = target_video_hash"
    assert owner in _section(body, "granted AS (", "logged AS (")
    assert owner in _section(body, "picked AS (", "claimed AS (")
    assert owner in _section(body, "claimed AS (", "RETURNING")
    for usage_count in re.findall(r"SELECT count\(\*\) INTO used_\w+ FROM chat_vision_usage AS u\s+WHERE [^;]+;", body):
        assert "u.user_id = p_user_id" in usage_count
    release = sql_code(live_function(RELEASE))
    assert "p_user_id IS NOT NULL" in release
    assert owner in release


def test_caption_claims_take_the_ingest_lease_and_log_only_claimed_frames():
    body = sql_code(live_function(CLAIM))
    picked = _section(body, "picked AS (", "claimed AS (")
    assert "ie.caption_embedding_model IS DISTINCT FROM target_embedding_model" in picked
    assert "FOR UPDATE OF ie SKIP LOCKED" in picked
    claimed = _section(body, "claimed AS (", "logged AS (")
    assert "ie.caption_attempts < attempt_cap" in claimed
    assert "ie.caption_attempted_at IS NULL OR ie.caption_attempted_at < now() - lease" in claimed
    assert "caption_origin = CASE WHEN ie.caption IS NULL THEN 'chat' ELSE ie.caption_origin END" in claimed
    logged = body[body.rindex("logged AS ("):]
    assert "FROM claimed AS c" in logged


def test_usage_is_append_only_and_hidden_from_clients():
    assert "REVOKE ALL ON public.chat_vision_usage FROM PUBLIC, anon, authenticated, service_role;" in FORWARD
    assert "GRANT SELECT, INSERT ON public.chat_vision_usage TO service_role;" in FORWARD
    assert "ENABLE ROW LEVEL SECURITY" in FORWARD
    assert not re.search(r"GRANT [^;]*(UPDATE|DELETE|ALL)[^;]*chat_vision_usage", FORWARD)


def test_rollback_drops_the_table_and_column():
    assert "DROP TABLE IF EXISTS public.chat_vision_usage;" in ROLLBACK
    assert "ALTER TABLE public.image_embeddings DROP COLUMN IF EXISTS caption_origin;" in ROLLBACK
