import re
from pathlib import Path

from sql_migrations import declared_types as _declared_types, live_function, sql_code as _code

MIGRATIONS = Path(__file__).resolve().parents[1] / "sql" / "migrations"
FORWARD = (MIGRATIONS / "030_visual_search_combined.sql").read_text(encoding="utf-8")
ROLLBACK = (MIGRATIONS / "030_visual_search_combined_rollback.sql").read_text(encoding="utf-8")
SCHEMA = (MIGRATIONS.parent / "image_embeddings_schema.sql").read_text(encoding="utf-8")
NAME = "search_video_images_combined"
SIGNATURE = "UUID, TEXT, vector, TEXT, vector, FLOAT8, FLOAT8, FLOAT8, INTEGER, UUID[], UUID[]"


def _section(body, start, end):
    return body[body.index(start):body.index(end)]


def test_signature_matches_in_definition_grants_and_rollback():
    assert _declared_types(live_function(NAME)) == SIGNATURE
    target = f"public.{NAME}({SIGNATURE})"
    assert f"REVOKE ALL ON FUNCTION {target} FROM PUBLIC, anon, authenticated;" in FORWARD
    assert f"GRANT EXECUTE ON FUNCTION {target} TO service_role;" in FORWARD
    assert f"DROP FUNCTION IF EXISTS {target};" in ROLLBACK


def test_function_is_not_security_definer_and_pins_the_search_path():
    function = live_function(NAME)
    assert "SECURITY DEFINER" not in function.upper()
    assert "SET search_path = public" in function


def test_the_schema_file_mirrors_the_migration():
    assert _code(live_function(NAME)) in _code(SCHEMA)


def test_the_scan_is_scoped_to_the_owner_and_video_and_exact():
    body = _code(live_function(NAME))
    scored = _section(body, "scored AS", "top_hits AS")
    where = scored[scored.index("WHERE p_user_id"):]
    assert "p_user_id IS NOT NULL" in where
    assert "ie.user_id = p_user_id" in where
    assert "ie.video_hash = target_video_hash" in where
    assert "ORDER BY" not in scored and "LIMIT" not in scored
    final = body[body.index("FROM top_hits AS th"):]
    assert "ie.id = th.id AND ie.user_id = p_user_id AND ie.video_hash = target_video_hash" in final


def test_model_vectors_join_on_owner_model_and_dimensions():
    body = _code(live_function(NAME))
    join = _section(body, "LEFT JOIN image_visual_embeddings AS ive", "WHERE p_user_id")
    assert "ive.image_embedding_id = ie.id" in join
    assert "ive.user_id = p_user_id" in join
    assert "ive.video_hash = target_video_hash" in join
    assert "ive.embedding_model = target_model" in join
    assert "vector_dims(ive.embedding) = vector_dims(model_query)" in join


def test_results_are_ordered_with_missing_scores_last():
    body = _code(live_function(NAME))
    assert "ORDER BY similarity DESC NULLS LAST, s.id" in body
    assert "ORDER BY th.similarity DESC NULLS LAST, th.id" in body


def test_lists_and_results_are_capped():
    body = _code(live_function(NAME))
    assert "WHERE e.position <= 200" in body
    assert "LIMIT LEAST(GREATEST(COALESCE(match_count, 60), 0), 200)" in body
    assert "restrict_ids IS NULL OR ie.id = ANY(restrict_ids[1:2000])" in body


def test_migration_changes_no_existing_object():
    statements = re.findall(
        r"(?im)^\s*(ALTER TABLE|DROP TABLE|DROP FUNCTION|DELETE FROM|UPDATE \S+|TRUNCATE)", _code(FORWARD)
    )
    assert statements == []
