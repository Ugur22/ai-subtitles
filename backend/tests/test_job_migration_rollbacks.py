import re
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[1] / "sql" / "migrations"


def _read(name: str) -> str:
    return (MIGRATIONS / name).read_text(encoding="utf-8")


def _function(sql: str, name: str) -> str:
    start = sql.index(f"CREATE OR REPLACE FUNCTION {name}(")
    return sql[start:sql.index("$$;\n", start) + 4]


def _created_functions(sql: str) -> set:
    return set(re.findall(r"CREATE OR REPLACE FUNCTION (\w+)\(", sql))


def test_018_rollback_restores_the_replaced_functions_verbatim():
    rollback = _read("018_job_continuations_rollback.sql")

    assert _function(rollback, "claim_job") == _function(
        _read("005_job_upload_quota_security.sql"), "claim_job"
    )
    assert _function(rollback, "retry_job_secure") == _function(
        _read("008_atomic_finalization_recovery.sql"), "retry_job_secure"
    )
    assert "continuation_count" not in _function(rollback, "claim_job")
    assert "continuation_count" not in _function(rollback, "retry_job_secure")


def test_rollbacks_remove_everything_the_migrations_add():
    forward_018, rollback_018 = _read("018_job_continuations.sql"), _read("018_job_continuations_rollback.sql")
    forward_019, rollback_019 = _read("019_worker_timeout_retry.sql"), _read("019_worker_timeout_retry_rollback.sql")

    for forward, rollback in ((forward_018, rollback_018), (forward_019, rollback_019)):
        for column in re.findall(r"ADD COLUMN IF NOT EXISTS (\w+)", forward):
            assert f"DROP COLUMN IF EXISTS {column}" in rollback
        for index in re.findall(r"CREATE INDEX IF NOT EXISTS (\w+)", forward):
            assert f"DROP INDEX IF EXISTS {index}" in rollback
        # Every function is either restored to its earlier definition or dropped.
        for name in _created_functions(forward) - _created_functions(rollback):
            assert f"DROP FUNCTION IF EXISTS {name}(" in rollback
        assert rollback.count("BEGIN;") == 1 and rollback.rstrip().endswith("COMMIT;")

    assert _created_functions(rollback_018) == {"claim_job", "retry_job_secure"}
    assert _created_functions(rollback_019) == set()


DERIVED_TABLES = (
    "pipeline_cache", "transcript_embeddings", "transcript_embeddings_v2",
    "audio_event_embeddings", "audio_event_embeddings_v2", "image_embeddings", "face_tags",
)


def _delete_function(sql: str) -> str:
    start = sql.index("CREATE FUNCTION delete_job_permanent_secure(")
    return sql[start:sql.index("$$;\n", start) + 4]


def test_020_rollback_restores_the_live_delete_function():
    rollback = _delete_function(_read("020_delete_job_derived_data_rollback.sql"))
    # Live differs from 006 only in naming the unique constraint.
    live = _function(_read("006_media_deletion_outbox.sql"), "delete_job_permanent_secure").replace(
        "CREATE OR REPLACE FUNCTION", "CREATE FUNCTION"
    ).replace("ON CONFLICT (media_key)", "ON CONFLICT ON CONSTRAINT media_delete_outbox_media_key_key")

    assert rollback == live
    assert "screenshots_outbox_id" not in rollback


def test_020_deletes_derived_data_only_for_the_owner_and_only_for_the_last_job():
    sql = _read("020_delete_job_derived_data.sql")
    function = _delete_function(sql)

    for table in DERIVED_TABLES:
        assert (
            f"DELETE FROM {table}\n      WHERE user_id = p_user_id AND video_hash = v_job.video_hash;"
            in function
        )
    guard = function.index("AND id <> p_job_id")
    assert all(function.index(f"DELETE FROM {table}\n") > guard for table in DERIVED_TABLES)
    assert "'screenshots/' || p_user_id::text || '/' || v_job.video_hash || '/'" in function
    assert "WHERE media_delete_outbox.status = 'completed'" in function
    assert "REVOKE ALL ON FUNCTION delete_job_permanent_secure(UUID, UUID) FROM PUBLIC, anon, authenticated;" in sql
    assert "GRANT EXECUTE ON FUNCTION delete_job_permanent_secure(UUID, UUID) TO service_role;" in sql
    assert sql.count("BEGIN;") == 1 and sql.rstrip().endswith("COMMIT;")


def test_orphan_cleanup_covers_the_same_tables_as_020():
    cleanup = (MIGRATIONS.parent / "cleanup" / "2026-11_orphaned_derived_data.sql").read_text(encoding="utf-8")
    deleted = set(re.findall(r"DELETE FROM (\w+) d WHERE NOT EXISTS", cleanup))

    assert deleted == set(DERIVED_TABLES)


def test_021_rollback_restores_018_claim_and_drops_the_rest():
    forward, rollback = _read("021_gpu_slot_wait.sql"), _read("021_gpu_slot_wait_rollback.sql")

    assert _function(rollback, "claim_job") == _function(
        _read("018_job_continuations.sql"), "claim_job"
    )
    assert _created_functions(rollback) == {"claim_job"}
    for name in _created_functions(forward) - {"claim_job"}:
        assert f"DROP FUNCTION IF EXISTS {name}(" in rollback
    for index in re.findall(r"CREATE INDEX IF NOT EXISTS (\w+)", forward):
        assert f"DROP INDEX IF EXISTS {index}" in rollback
    assert "stage = 'waiting_for_gpu'" in rollback
    assert rollback.count("BEGIN;") == 1 and rollback.rstrip().endswith("COMMIT;")
    assert forward.count("BEGIN;") == 1 and forward.rstrip().endswith("COMMIT;")


def test_022_rollback_restores_the_previous_functions_and_drops_the_rest():
    forward, rollback = _read("022_gpu_slot_hold.sql"), _read("022_gpu_slot_hold_rollback.sql")

    assert _function(rollback, "requeue_job_for_continuation") == _function(
        _read("018_job_continuations.sql"), "requeue_job_for_continuation"
    )
    assert _function(rollback, "claim_job_with_outcome") == _function(
        _read("021_gpu_slot_wait.sql"), "claim_job_with_outcome"
    )
    assert _created_functions(rollback) == {"requeue_job_for_continuation", "claim_job_with_outcome"}
    for name in _created_functions(forward) - _created_functions(rollback):
        assert f"DROP FUNCTION IF EXISTS {name}(" in rollback
    for column in re.findall(r"ADD COLUMN IF NOT EXISTS (\w+)", forward):
        assert f"DROP COLUMN IF EXISTS {column}" in rollback
    assert "DROP TRIGGER IF EXISTS jobs_release_gpu_slot_hold ON jobs;" in rollback
    assert "holds_gpu_slot = true" in _function(forward, "requeue_job_for_continuation")
    for sql in (forward, rollback):
        assert sql.count("BEGIN;") == 1 and sql.rstrip().endswith("COMMIT;")


SUMMARY_TABLES = ("video_summaries",)
SUMMARY_FUNCTIONS = {
    "claim_video_summary": "UUID, TEXT, TEXT, TEXT, TEXT, TEXT",
    "save_video_summary_step": "UUID, TEXT, UUID, JSONB, BOOLEAN",
    "release_video_summary": "UUID, TEXT, UUID",
    "fail_video_summary": "UUID, TEXT, UUID, TEXT, TEXT",
}


def _replaced_delete_function(sql: str) -> str:
    # 025 and its rollback use CREATE OR REPLACE; compare bodies against 020's CREATE.
    return _function(sql, "delete_job_permanent_secure").replace(
        "CREATE OR REPLACE FUNCTION", "CREATE FUNCTION", 1
    )


def test_025_delete_function_is_020_plus_the_summary_delete():
    base = _delete_function(_read("020_delete_job_derived_data.sql"))
    forward = _replaced_delete_function(_read("025_video_summaries.sql"))
    summary_delete = (
        "    DELETE FROM video_summaries\n"
        "      WHERE user_id = p_user_id AND video_hash = v_job.video_hash;\n"
    )

    assert forward.count(summary_delete) == 1
    assert forward.replace(summary_delete, "", 1) == base
    guard = forward.index("AND id <> p_job_id")
    assert forward.index("DELETE FROM video_summaries\n") > guard


def test_025_rollback_restores_the_020_delete_function_before_dropping_the_table():
    rollback = _read("025_video_summaries_rollback.sql")

    assert _replaced_delete_function(rollback) == _delete_function(_read("020_delete_job_derived_data.sql"))
    assert rollback.index("delete_job_permanent_secure(") < rollback.index("DROP TABLE IF EXISTS video_summaries;")
    for name, args in SUMMARY_FUNCTIONS.items():
        assert f"DROP FUNCTION IF EXISTS {name}({args});" in rollback
    assert _created_functions(rollback) == {"delete_job_permanent_secure"}
    assert "DELETE FROM public.schema_migrations WHERE version = '025';" in rollback
    assert rollback.count("BEGIN;") == 1 and rollback.rstrip().endswith("COMMIT;")


def test_025_functions_are_service_role_only_and_write_only_under_the_lease():
    sql = _read("025_video_summaries.sql")

    assert _created_functions(sql) == set(SUMMARY_FUNCTIONS) | {"delete_job_permanent_secure"}
    for name, args in {**SUMMARY_FUNCTIONS, "delete_job_permanent_secure": "UUID, UUID"}.items():
        assert f"REVOKE ALL ON FUNCTION {name}({args}) FROM PUBLIC, anon, authenticated;" in sql
        assert f"GRANT EXECUTE ON FUNCTION {name}({args}) TO service_role;" in sql
        assert "SECURITY DEFINER" in _function(sql, name)
        assert "SET search_path = public" in _function(sql, name)
    for name in ("save_video_summary_step", "release_video_summary", "fail_video_summary"):
        assert "AND s.claim_token = p_claim_token AND s.status = 'generating';" in _function(sql, name)
    assert sql.count("BEGIN;") == 1 and sql.rstrip().endswith("COMMIT;")


def test_025_users_can_only_read_their_own_summaries():
    sql = _read("025_video_summaries.sql")

    assert "REVOKE ALL ON TABLE video_summaries FROM PUBLIC, anon, authenticated;" in sql
    grant = re.search(r"GRANT SELECT \(([^)]*)\) ON TABLE video_summaries TO authenticated;", sql)
    assert grant, "authenticated must get a column-level SELECT"
    readable = {c.strip() for c in grant.group(1).split(",")}
    # Internal columns (raw provider error, lease, key version) stay service-only.
    assert readable.isdisjoint({"error", "claim_token", "claimed_at", "key_version", "step_claims"})
    assert {"user_id", "video_hash", "status", "summary"} <= readable
    assert not re.search(r"GRANT (INSERT|UPDATE|DELETE|ALL|SELECT ON)[^;]*video_summaries TO (anon|authenticated)", sql)
    assert "ALTER TABLE video_summaries ENABLE ROW LEVEL SECURITY;" in sql
    assert re.search(
        r"CREATE POLICY video_summaries_select_own ON video_summaries\s+FOR SELECT TO authenticated\s+"
        r"USING \(\(SELECT auth\.uid\(\)\) = user_id\);",
        sql,
    )
    assert "DROP POLICY IF EXISTS video_summaries_select_own ON video_summaries;" in sql
    assert "PRIMARY KEY (user_id, video_hash)" in sql
    assert "CREATE TABLE IF NOT EXISTS video_summaries" in sql


def test_025_claim_requires_a_job_of_the_same_user_under_the_delete_lock():
    claim = _function(_read("025_video_summaries.sql"), "claim_video_summary")
    lock = claim.index("PERFORM pg_advisory_xact_lock(hashtextextended(p_user_id::text, 0));")
    guard = claim.index(
        "  IF NOT EXISTS (\n    SELECT 1 FROM jobs j WHERE j.user_id = p_user_id AND j.video_hash = p_video_hash\n  ) THEN"
    )
    assert lock < guard < claim.index("INSERT INTO video_summaries")


def test_025_a_saved_step_releases_the_lease_only_for_its_holder():
    save = _function(_read("025_video_summaries.sql"), "save_video_summary_step")
    assert (
        "      claim_token = NULL, claimed_at = NULL, step_claims = 0, updated_at = now()\n"
        "  WHERE s.user_id = p_user_id AND s.video_hash = p_video_hash\n"
        "    AND s.claim_token = p_claim_token AND s.status = 'generating';"
    ) in save
