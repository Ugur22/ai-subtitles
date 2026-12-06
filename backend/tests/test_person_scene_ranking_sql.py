"""Offline checks of migration 032: person-scene ranking is owner-scoped, exact and capped."""
from pathlib import Path

import pytest
from sql_migrations import declared_types, live_function, sql_code

MIGRATIONS = Path(__file__).resolve().parents[1] / "sql" / "migrations"
FORWARD = (MIGRATIONS / "032_person_scene_ranking.sql").read_text(encoding="utf-8")
ROLLBACK = (MIGRATIONS / "032_person_scene_ranking_rollback.sql").read_text(encoding="utf-8")
SCHEMA = (MIGRATIONS.parent / "image_embeddings_schema.sql").read_text(encoding="utf-8")
CLIP = "rank_image_ids_by_clip"
CAPTION = "rank_image_ids_by_caption"
SIGNATURES = {
    CLIP: "UUID, TEXT, UUID[], JSONB, INTEGER",
    CAPTION: "UUID, TEXT, UUID[], vector, TEXT, INTEGER",
}
BOTH = pytest.mark.parametrize("name", [CLIP, CAPTION])


def _section(body, start, end):
    return body[body.index(start):body.index(end)]


def _candidates(name):
    return _section(sql_code(live_function(name)), "candidates AS MATERIALIZED", "scored AS")


@BOTH
def test_signature_matches_in_definition_grants_and_rollback(name):
    assert declared_types(live_function(name)) == SIGNATURES[name]
    target = f"public.{name}({SIGNATURES[name]})"
    assert f"REVOKE ALL ON FUNCTION {target} FROM PUBLIC, anon, authenticated;" in FORWARD
    assert f"GRANT EXECUTE ON FUNCTION {target} TO service_role;" in FORWARD
    assert f"DROP FUNCTION IF EXISTS {target};" in ROLLBACK


@BOTH
def test_function_is_stable_not_security_definer_and_pins_the_search_path(name):
    function = live_function(name)
    assert "SECURITY DEFINER" not in function.upper()
    assert "LANGUAGE sql STABLE" in function
    assert "SET search_path = public" in function


@BOTH
def test_the_schema_file_mirrors_the_migration(name):
    assert sql_code(live_function(name)) in sql_code(SCHEMA)


@BOTH
def test_candidates_are_the_owners_frames_of_the_video_among_the_given_ids(name):
    candidates = _candidates(name)
    assert "p_user_id IS NOT NULL" in candidates
    assert "ie.user_id = p_user_id" in candidates
    assert "ie.video_hash = target_video_hash" in candidates
    assert "ie.id = ANY ((COALESCE(image_ids, '{}'::UUID[]))[1:5000])" in candidates


@BOTH
def test_the_table_is_read_only_through_the_owner_scoped_candidates(name):
    body = sql_code(live_function(name))
    assert body.count("image_embeddings") == 1
    assert "FROM image_embeddings AS ie" in _candidates(name)
    assert "JOIN candidates AS c ON c.id = r.id" in body[body.index("FROM ranked AS r"):]


@BOTH
def test_the_scan_has_no_order_by_limit_for_an_hnsw_index_to_answer(name):
    body = sql_code(live_function(name))
    assert "LIMIT" not in body.upper()
    scored = _section(body, "scored AS", "ranked AS")
    assert "ORDER BY" not in scored
    assert "row_number() OVER (" in body


@BOTH
def test_zero_vectors_are_dropped_and_ties_break_by_id(name):
    body = sql_code(live_function(name))
    assert "'NaN'::FLOAT8)" in body and "NULLIF(1 - (" in body
    assert "WHERE s.similarity IS NOT NULL" in body
    assert "s.similarity DESC, s.id)" in body


def test_clip_caps_queries_and_shares_the_postgrest_row_cap_among_them():
    body = sql_code(live_function(CLIP))
    assert "WHERE q.position <= 8" in body
    assert "LEAST(GREATEST(COALESCE(match_count, 60), 0),\n                         1000 / GREATEST((SELECT count(*) FROM queries), 1))" in body
    assert "PARTITION BY s.query_index ORDER BY s.similarity DESC, s.id" in body
    assert "ORDER BY r.query_index, r.similarity DESC, r.id;" in body
    assert "::vector(512)" in body


def test_caption_counts_only_the_given_embedding_model_and_caps_rows():
    body = sql_code(live_function(CAPTION))
    assert "ie.caption_embedding_model = target_embedding_model" in _candidates(CAPTION)
    assert "LEAST(GREATEST(COALESCE(match_count, 24), 0), 1000)" in body
    assert "query_embedding vector(384)" in live_function(CAPTION)


def test_rollback_drops_both_functions_and_the_version_row():
    assert "DELETE FROM public.schema_migrations WHERE version = '032';" in ROLLBACK
    assert ROLLBACK.count("DROP FUNCTION IF EXISTS") == 2
