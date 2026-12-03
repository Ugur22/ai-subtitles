"""Offline checks on migration 028's screenshot search functions.

The behaviour (two owners sharing a video_hash, exclusions, caps, rollback) is tested
against Postgres in test_visual_search_postgres.py, which is skipped without
TEST_DATABASE_URL; these checks run in make check.
"""
import re
from pathlib import Path

from sql_migrations import live_function

MIGRATIONS = Path(__file__).resolve().parents[1] / "sql" / "migrations"
FORWARD = (MIGRATIONS / "028_visual_search_exact_scan.sql").read_text(encoding="utf-8")
ROLLBACK = (MIGRATIONS / "028_visual_search_exact_scan_rollback.sql").read_text(encoding="utf-8")

SIGNATURES = {
    "search_video_images_exact": "UUID, TEXT, vector, INTEGER, UUID[]",
    "image_clip_embeddings_by_ids": "UUID, TEXT, UUID[]",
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


def test_exact_search_scopes_frames_to_the_owner_and_video():
    body = _code(live_function("search_video_images_exact"))
    scored = body[body.index("scored AS"):body.index("top_hits AS")]
    assert "p_user_id IS NOT NULL" in scored
    assert "ie.user_id = p_user_id" in scored
    assert "ie.video_hash = target_video_hash" in scored
    assert " OR " not in scored.upper()
    final = body[body.index("top_hits AS"):]
    assert "ie.id = th.id AND ie.user_id = p_user_id AND ie.video_hash = target_video_hash" in final


def test_exact_search_is_an_exact_scan_with_caps():
    body = _code(live_function("search_video_images_exact"))
    scored = body[body.index("scored AS"):body.index("top_hits AS")]
    # No ORDER BY distance + LIMIT inside the scan for the planner to answer with the global HNSW index.
    assert "MATERIALIZED" in body[body.index("scored AS"):body.index("(", body.index("scored AS"))]
    assert "ORDER BY" not in scored and "LIMIT" not in scored
    select_list = body[body.index("SELECT ie.id, ie.video_hash"):body.index("FROM top_hits")]
    assert "embedding" not in select_list and "ie.caption" in select_list
    assert "LIMIT LEAST(GREATEST(COALESCE(match_count, 60), 0), 200)" in body
    assert "WHERE e.position <= 200" in body
    assert "1 - th.distance AS similarity" in body


def test_embedding_lookup_is_owner_scoped_and_capped():
    body = _code(live_function("image_clip_embeddings_by_ids"))
    assert "p_user_id IS NOT NULL" in body
    assert "ie.user_id = p_user_id" in body
    assert "ie.video_hash = target_video_hash" in body
    assert "[1:64]" in body


def test_migration_is_additive():
    code = _code(FORWARD).upper()
    for statement in ("ALTER TABLE", "DROP ", "DELETE ", "UPDATE ", "TRUNCATE", "CREATE TABLE"):
        assert statement not in code
