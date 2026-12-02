"""Offline checks on migration 027's workspace search functions.

The behaviour (owner scoping, completed-job join, per-video cap) is tested against
Postgres in test_workspace_search_postgres.py, which is skipped without
TEST_DATABASE_URL; these checks run in make check.
"""
import re
from pathlib import Path

from sql_migrations import live_function

MIGRATIONS = Path(__file__).resolve().parents[1] / "sql" / "migrations"
FORWARD = (MIGRATIONS / "027_workspace_transcript_search.sql").read_text(encoding="utf-8")
ROLLBACK = (MIGRATIONS / "027_workspace_transcript_search_rollback.sql").read_text(encoding="utf-8")

SIGNATURES = {
    "search_workspace_transcript_chunks": "UUID, vector, TEXT, INTEGER, INTEGER, TEXT",
    "workspace_transcript_index_coverage": "UUID, TEXT, TEXT",
}


def _code(sql: str) -> str:
    return "\n".join(line.split("--", 1)[0] for line in sql.splitlines())


def _declared_types(function_sql: str) -> str:
    params = function_sql[function_sql.index("(") + 1:function_sql.index(")\nRETURNS")]
    types = []
    for param in params.split(",\n"):
        type_name = param.strip().split()[1]
        types.append(re.sub(r"\(\d+\)$", "", type_name))
    return ", ".join(types)


def test_signatures_match_in_definition_grants_and_rollback():
    for name, signature in SIGNATURES.items():
        assert _declared_types(live_function(name)) == signature
        target = f"public.{name}({signature})"
        assert f"REVOKE ALL ON FUNCTION {target} FROM PUBLIC, anon, authenticated;" in FORWARD
        assert f"GRANT EXECUTE ON FUNCTION {target} TO service_role;" in FORWARD
        assert f"DROP FUNCTION IF EXISTS {target};" in ROLLBACK


def test_functions_are_not_security_definer_and_pin_the_search_path():
    for name in SIGNATURES:
        function = live_function(name)
        assert "SECURITY DEFINER" not in function.upper()
        assert "SET search_path = public" in function


def test_workspace_search_scopes_chunks_and_jobs_to_the_owner():
    body = _code(live_function("search_workspace_transcript_chunks"))
    owned_videos = body[body.index("owned_videos AS"):body.index("scored AS")]
    assert "j.user_id = p_user_id" in owned_videos
    assert "j.status = 'completed'" in owned_videos
    assert "p_user_id IS NOT NULL" in owned_videos
    assert "ORDER BY j.video_hash, j.created_at DESC NULLS LAST, j.id DESC" in owned_videos

    scored = body[body.index("scored AS"):body.index("ranked AS")]
    assert "te.user_id = p_user_id" in scored
    assert "p_user_id IS NOT NULL" in scored
    assert "JOIN owned_videos AS ov ON ov.video_hash = te.video_hash" in scored
    assert "te.embedding_model = p_embedding_model" in scored
    assert "te.index_config = target_index_config" in scored
    assert " OR " not in scored.upper()
    # Ranking runs on narrow tuples; the text is joined back after the LIMIT.
    assert "chunk_text" not in scored

    final = body[body.index("top_hits AS"):]
    assert "te.id = th.id AND te.user_id = p_user_id" in final


def test_workspace_search_caps_and_ranks_by_similarity():
    body = _code(live_function("search_workspace_transcript_chunks"))
    assert "row_number() OVER (PARTITION BY s.video_hash ORDER BY s.distance, s.id)" in body
    assert "LEAST(GREATEST(COALESCE(per_video_limit, 4), 1), 20)" in body
    assert "LIMIT LEAST(GREATEST(COALESCE(match_count, 12), 0), 50)" in body
    assert "1 - th.distance AS similarity" in body
    # An exact scan: no ORDER BY distance + LIMIT inside the scan for the planner to answer with HNSW.
    scored = body[body.index("scored AS"):body.index("ranked AS")]
    assert "ORDER BY" not in scored and "LIMIT" not in scored


def test_index_coverage_is_owner_scoped():
    body = _code(live_function("workspace_transcript_index_coverage"))
    assert "j.user_id = p_user_id" in body
    assert "p_user_id IS NOT NULL" in body
    assert "j.status = 'completed'" in body
    assert "te.user_id = p_user_id" in body
    assert "te.video_hash = ov.video_hash" in body


def test_migration_is_additive():
    code = _code(FORWARD).upper()
    for statement in ("ALTER TABLE", "DROP ", "DELETE ", "UPDATE ", "TRUNCATE", "CREATE TABLE"):
        assert statement not in code
