"""A scratch PostgreSQL schema with the job migrations applied, for the *_postgres.py tests.

Skipped unless TEST_DATABASE_URL points at a scratch database (and psycopg is installed);
`make check` always runs without it, CI runs it against a throwaway pgvector container.

Everything happens inside one transaction that is rolled back, including the Supabase roles
created for real_grants=True, so nothing survives the test.
"""
import os
import re
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]

# The base tables the job migrations alter, as in the production base schema (which no migration
# in the repo creates). Same shape as test_job_security_postgres.py's first test.
BASE_TABLES = """
CREATE TABLE user_profiles (
  id UUID PRIMARY KEY,
  is_admin BOOLEAN NOT NULL DEFAULT false,
  subscription_plan TEXT NOT NULL DEFAULT 'free'
);
CREATE TABLE jobs (
  id UUID PRIMARY KEY,
  access_token UUID NOT NULL DEFAULT gen_random_uuid(),
  status TEXT NOT NULL DEFAULT 'pending',
  filename TEXT NOT NULL DEFAULT 'video.mp4',
  gcs_path TEXT,
  file_size_bytes BIGINT,
  video_hash TEXT,
  progress INTEGER DEFAULT 0,
  stage TEXT,
  message TEXT,
  estimated_duration_seconds INTEGER,
  retry_count INTEGER DEFAULT 0,
  params JSONB,
  error_code TEXT,
  error_message TEXT,
  result_json JSONB,
  result_srt TEXT,
  result_vtt TEXT,
  created_at TIMESTAMPTZ DEFAULT now(),
  updated_at TIMESTAMPTZ DEFAULT now(),
  started_at TIMESTAMPTZ,
  completed_at TIMESTAMPTZ,
  failed_at TIMESTAMPTZ,
  cancelled_at TIMESTAMPTZ,
  last_seen TIMESTAMPTZ DEFAULT now(),
  video_duration_seconds INTEGER,
  gpu_seconds NUMERIC,
  user_id UUID REFERENCES user_profiles(id)
);
CREATE TABLE user_usage_monthly (
  user_id UUID NOT NULL REFERENCES user_profiles(id),
  period_start DATE NOT NULL,
  transcription_seconds INTEGER NOT NULL DEFAULT 0,
  llm_tokens INTEGER NOT NULL DEFAULT 0,
  chat_messages INTEGER NOT NULL DEFAULT 0,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, period_start)
);
CREATE TABLE rate_limits (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES user_profiles(id),
  limit_type TEXT NOT NULL,
  count INTEGER NOT NULL DEFAULT 0,
  window_start TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (user_id, limit_type)
);
"""

# Every migration that defines or replaces a job, quota or media-deletion function, in order.
JOB_MIGRATIONS = (
    "005_job_upload_quota_security.sql",
    "006_media_deletion_outbox.sql",
    "007_recoverable_job_finalization.sql",
    "008_atomic_finalization_recovery.sql",
    "018_job_continuations.sql",
    "019_worker_timeout_retry.sql",
    "020_delete_job_derived_data.sql",
    "021_gpu_slot_wait.sql",
    "022_gpu_slot_hold.sql",
    "023_schema_migrations.sql",
    "024_job_dedup_by_model.sql",
)

# Supabase's client roles. On Supabase, new functions in public get EXECUTE for all three through
# default privileges, which is why the migrations revoke from anon and authenticated by name.
SUPABASE_ROLES = """
DO $$
DECLARE r TEXT;
BEGIN
  FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
    BEGIN
      EXECUTE format('CREATE ROLE %I NOLOGIN NOSUPERUSER NOBYPASSRLS', r);
    EXCEPTION WHEN duplicate_object THEN NULL;
    END;
  END LOOP;
END $$;
CREATE SCHEMA IF NOT EXISTS auth;
CREATE OR REPLACE FUNCTION auth.uid() RETURNS UUID LANGUAGE sql STABLE AS 'SELECT NULL::uuid';
"""


def migration_sql(name: str, schema: str, real_grants: bool = False) -> str:
    """A migration file, prepared to run inside the test's transaction on its scratch schema.

    real_grants=False rewrites the grants for a database without the Supabase roles, as the
    other *_postgres.py tests do. real_grants=True keeps them as written.
    """
    sql = (BACKEND / "sql/migrations" / name).read_text(encoding="utf-8")
    sql = sql.removeprefix("BEGIN;\n")
    if sql.rstrip().endswith("COMMIT;"):
        sql = sql.rstrip()[:-len("COMMIT;")]
    sql = re.sub(r"\bpublic\b", schema, sql)
    if real_grants:
        return sql
    sql = sql.replace("auth.uid()", "NULL::uuid")
    sql = sql.replace("FROM PUBLIC, anon, authenticated", "FROM PUBLIC")
    sql = sql.replace("FROM anon, authenticated", "FROM PUBLIC")
    sql = re.sub(r"\bTO (authenticated|anon|service_role)\b", "TO PUBLIC", sql)
    return sql


def postgres():
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    psycopg = pytest.importorskip("psycopg", reason="psycopg is required for PostgreSQL integration tests")
    return database_url, psycopg


def connect(schema: str):
    """Another connection on `schema`, for concurrency tests on a committed job_schema."""
    database_url, psycopg = postgres()
    other = psycopg.connect(database_url)
    other.execute(f'SET search_path TO "{schema}"')
    other.commit()
    return other


@contextmanager
def job_schema(migrations=JOB_MIGRATIONS, real_grants: bool = False, prefix: str = "job_schema",
               committed: bool = False):
    """Yields (cursor, schema) on a fresh schema with the base tables and `migrations` applied.

    With real_grants=True the Supabase roles exist, and functions created in the schema get
    EXECUTE for all three of them by default, as on Supabase; the migrations' own REVOKEs and
    GRANTs then decide what each role may call.

    With committed=True the schema is committed, so connect(schema) sees it, and dropped
    afterwards. Not with real_grants, whose roles must never outlive the test.
    """
    assert not (committed and real_grants)
    database_url, psycopg = postgres()
    schema = f"{prefix}_{uuid.uuid4().hex}"
    connection = psycopg.connect(database_url)
    try:
        with connection.cursor() as cursor:
            if real_grants:
                cursor.execute(SUPABASE_ROLES)
            cursor.execute(f'CREATE SCHEMA "{schema}"')
            cursor.execute(f'SET {"" if committed else "LOCAL "}search_path TO "{schema}"')
            if real_grants:
                cursor.execute(
                    f'ALTER DEFAULT PRIVILEGES IN SCHEMA "{schema}" '
                    "GRANT EXECUTE ON FUNCTIONS TO anon, authenticated, service_role"
                )
            cursor.execute(BASE_TABLES)
            for name in migrations:
                cursor.execute(migration_sql(name, schema, real_grants))
            if committed:
                connection.commit()
            yield cursor, schema
    finally:
        connection.rollback()
        if committed:
            connection.autocommit = True
            connection.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        connection.close()
