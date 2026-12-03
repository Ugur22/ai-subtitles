"""Offline checks on migration 029's per-model image vectors.

The behaviour (two owners sharing a video_hash, the model filter, coverage, discovery,
cascade, rollback) is tested against Postgres in test_visual_embeddings_postgres.py,
which is skipped without TEST_DATABASE_URL; these checks run in make check.
"""
import re
from pathlib import Path

from sql_migrations import live_function

MIGRATIONS = Path(__file__).resolve().parents[1] / "sql" / "migrations"
FORWARD = (MIGRATIONS / "029_visual_embeddings_per_model.sql").read_text(encoding="utf-8")
ROLLBACK = (MIGRATIONS / "029_visual_embeddings_per_model_rollback.sql").read_text(encoding="utf-8")

SIGNATURES = {
    "search_video_images_by_model": "UUID, TEXT, TEXT, vector, INTEGER, UUID[]",
    "visual_embedding_coverage": "UUID, TEXT, TEXT",
    "videos_missing_visual_embeddings": "TEXT, INTEGER",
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
    assert "DROP TABLE IF EXISTS public.image_visual_embeddings;" in ROLLBACK


def test_functions_are_not_security_definer_and_pin_the_search_path():
    for name in SIGNATURES:
        function = live_function(name)
        assert "SECURITY DEFINER" not in function.upper()
        assert "SET search_path = public" in function


def test_table_ties_each_vector_to_its_owners_frame():
    code = _code(FORWARD)
    assert "FOREIGN KEY (user_id, image_embedding_id)" in code
    assert "REFERENCES public.image_embeddings(user_id, id) ON DELETE CASCADE" in code
    assert "UNIQUE (image_embedding_id, embedding_model)" in code
    assert "CHECK (vector_dims(embedding) > 0)" in code
    assert "ENABLE ROW LEVEL SECURITY" in code
    assert "REVOKE ALL ON public.image_visual_embeddings FROM anon, authenticated;" in code


def test_search_scopes_vectors_and_frames_to_the_owner_and_video():
    body = _code(live_function("search_video_images_by_model"))
    scored = body[body.index("scored AS"):body.index("top_hits AS")]
    assert "p_user_id IS NOT NULL" in scored
    assert "ive.user_id = p_user_id" in scored
    assert "ive.video_hash = target_video_hash" in scored
    assert "ive.embedding_model = target_model" in scored
    assert "vector_dims(ive.embedding) = vector_dims(query_embedding)" in scored
    assert " OR " not in scored.upper()
    assert "ORDER BY" not in scored and "LIMIT" not in scored
    final = body[body.index("top_hits AS"):]
    assert "ie.id = th.image_embedding_id AND ie.user_id = p_user_id AND ie.video_hash = target_video_hash" in final
    assert "LIMIT LEAST(GREATEST(COALESCE(match_count, 60), 0), 200)" in body
    assert "WHERE e.position <= 200" in body


def test_coverage_counts_the_owners_frames_of_the_video():
    body = _code(live_function("visual_embedding_coverage"))
    assert "p_user_id IS NOT NULL" in body
    assert "ie.user_id = p_user_id" in body
    assert "ie.video_hash = target_video_hash" in body
    assert "ive.image_embedding_id = ie.id" in body
    assert "ive.user_id = ie.user_id" in body
    assert "ive.embedding_model = target_model" in body


def test_discovery_is_capped():
    body = _code(live_function("videos_missing_visual_embeddings"))
    assert "ive.image_embedding_id = ie.id" in body and "ive.user_id = ie.user_id" in body
    assert "LIMIT LEAST(GREATEST(COALESCE(batch_limit, 10), 0), 50)" in body


def test_migration_changes_no_existing_object():
    statements = re.findall(r"(?im)^\s*(ALTER TABLE \S+|DROP TABLE|DELETE FROM|UPDATE \S+|TRUNCATE)", _code(FORWARD))
    assert statements == ["ALTER TABLE public.image_visual_embeddings"]
