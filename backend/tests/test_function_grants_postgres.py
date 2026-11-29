"""The job, quota and media-deletion SECURITY DEFINER functions are callable by the service role only.

The service key is the only caller of these RPCs; a client holding the public anon key or a
user's session (roles anon and authenticated) must not be able to call them, since they run
with the owner's rights and skip row-level security. On Supabase every new function in public
gets EXECUTE for anon, authenticated and service_role through default privileges, so each
migration has to revoke it by name. These tests apply the job migrations (postgres_job_schema.
JOB_MIGRATIONS) with their grants as written, under the same default privileges, and check the
result in the catalog.

Not covered: functions from supabase_schema.sql, auth_schema.sql and the migrations outside
JOB_MIGRATIONS (for example 012's vault and invite-code lockdown, and the embedding functions,
whose grants test_embedding_caption_postgres.py checks).
"""
from postgres_job_schema import job_schema

CLIENT_ROLES = ("anon", "authenticated")

# Functions that must be among those checked, so a migration that failed to apply or a broken
# catalog query can't pass by checking nothing.
EXPECTED = {
    "create_job_secure", "claim_job", "claim_job_with_outcome", "claim_waiting_for_gpu_job",
    "park_job_if_no_gpu_slot", "requeue_job_for_continuation", "adjust_job_quota_reservation",
    "settle_completed_job", "release_job_quota_reservation", "fail_job_secure", "cancel_job_secure",
    "retry_job_secure", "timeout_job_secure", "auto_retry_timed_out_job", "increment_monthly_usage",
    "consume_rate_limit", "begin_job_finalization", "settle_finalizing_job",
    "claim_stale_finalizing_job", "delete_job_permanent_secure", "claim_media_deletes",
    "finish_media_delete", "guard_claimed_media_key",
}

DEFINER_FUNCTIONS = """
SELECT p.oid::regprocedure::text, p.proname, p.prorettype = 'trigger'::regtype,
       COALESCE(p.proconfig, '{}')
FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE n.nspname = %s AND p.prosecdef
ORDER BY 1
"""


def _definer_functions(cursor, schema):
    cursor.execute(DEFINER_FUNCTIONS, (schema,))
    return cursor.fetchall()


def _callable_by(cursor, signature, role):
    cursor.execute("SELECT has_function_privilege(%s, %s, 'EXECUTE')", (role, signature))
    return cursor.fetchone()[0]


def _grant_problems(cursor, schema):
    problems = []
    for signature, _name, is_trigger, config in _definer_functions(cursor, schema):
        for role in CLIENT_ROLES:
            if _callable_by(cursor, signature, role):
                problems.append(f"{signature}: {role} can execute it")
        # A trigger function is called by its trigger, never as an RPC, so nobody is granted it.
        if not is_trigger and not _callable_by(cursor, signature, "service_role"):
            problems.append(f"{signature}: service_role cannot execute it")
        if not any(setting.startswith("search_path=") for setting in config):
            problems.append(f"{signature}: no fixed search_path")
    return problems


def test_job_functions_are_callable_by_the_service_role_only():
    with job_schema(real_grants=True, prefix="function_grants") as (cursor, schema):
        names = {name for _sig, name, _trigger, _config in _definer_functions(cursor, schema)}
        assert EXPECTED <= names, f"not found among the SECURITY DEFINER functions: {EXPECTED - names}"

        assert _grant_problems(cursor, schema) == []


def test_control_a_definer_function_without_the_revoke_is_reported():
    # Proves the default privileges above are in force: without them a missing
    # "REVOKE ... FROM anon, authenticated" would go unnoticed, since fresh roles hold no grants.
    with job_schema(real_grants=True, prefix="function_grants_control") as (cursor, schema):
        cursor.execute(
            f"""
            CREATE FUNCTION "{schema}".forgot_the_revoke() RETURNS INTEGER
            LANGUAGE sql SECURITY DEFINER SET search_path = "{schema}" AS 'SELECT 1';
            REVOKE ALL ON FUNCTION "{schema}".forgot_the_revoke() FROM PUBLIC;
            GRANT EXECUTE ON FUNCTION "{schema}".forgot_the_revoke() TO service_role;
            """
        )

        problems = _grant_problems(cursor, schema)

        # regprocedure prints the name schema-qualified or not, depending on search_path.
        assert [p.split(schema + ".")[-1] for p in problems] == [
            "forgot_the_revoke(): anon can execute it",
            "forgot_the_revoke(): authenticated can execute it",
        ]
