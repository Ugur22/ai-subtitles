"""Owner scoping inside the live SQL functions, against a real PostgreSQL.

The service key bypasses row-level security, so these SECURITY DEFINER functions
are the last line between user B and user A's job: retry_job_secure (018) and
delete_job_permanent_secure (020) must treat another user's job as missing, and a
permanent delete may only remove derived data (embeddings, cache, face tags) of
the caller. The route-level owner check runs first, so these guard the second
layer. Each owner-clause test has a control that applies the same migration with
that clause removed and shows the test would then see the leak; the control fails
loudly if the migration text it edits stops matching exactly once.

Skipped unless TEST_DATABASE_URL points at a scratch database and psycopg is
installed; `make check` always runs without it, CI's backend job runs it.
"""

import os
import re
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]

DERIVED_TABLES = (
    "pipeline_cache",
    "transcript_embeddings",
    "transcript_embeddings_v2",
    "audio_event_embeddings",
    "audio_event_embeddings_v2",
    "image_embeddings",
    "face_tags",
)

BASE_TABLES = """
CREATE TABLE user_profiles (id UUID PRIMARY KEY);
CREATE TABLE jobs (
  id UUID PRIMARY KEY,
  user_id UUID REFERENCES user_profiles(id),
  status TEXT NOT NULL DEFAULT 'pending',
  gcs_path TEXT,
  video_hash TEXT,
  progress INTEGER DEFAULT 0,
  stage TEXT,
  message TEXT,
  retry_count INTEGER DEFAULT 0,
  error_code TEXT,
  error_message TEXT,
  result_json JSONB,
  result_srt TEXT,
  result_vtt TEXT,
  final_media_key TEXT,
  finalization_started_at TIMESTAMPTZ,
  quota_reserved_seconds INTEGER NOT NULL DEFAULT 0,
  quota_reservation_period DATE,
  created_at TIMESTAMPTZ DEFAULT now(),
  updated_at TIMESTAMPTZ DEFAULT now(),
  started_at TIMESTAMPTZ,
  completed_at TIMESTAMPTZ,
  failed_at TIMESTAMPTZ,
  last_seen TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE user_usage_monthly (
  user_id UUID NOT NULL REFERENCES user_profiles(id),
  period_start DATE NOT NULL,
  transcription_seconds INTEGER NOT NULL DEFAULT 0,
  reserved_transcription_seconds INTEGER NOT NULL DEFAULT 0,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, period_start)
);
-- As 006 creates it, plus 008's available_at.
CREATE TABLE media_delete_outbox (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  source_job_id UUID NOT NULL,
  user_id UUID NOT NULL,
  media_key TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT 'pending',
  attempt_count INTEGER NOT NULL DEFAULT 0,
  last_error TEXT,
  claimed_at TIMESTAMPTZ,
  completed_at TIMESTAMPTZ,
  available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
""" + "".join(
    f"CREATE TABLE {table} (user_id UUID NOT NULL, video_hash TEXT NOT NULL, label TEXT NOT NULL);\n"
    for table in DERIVED_TABLES
)

RETRY = "018_job_continuations.sql"
DELETE = "020_delete_job_derived_data.sql"

# The owner clause each control removes, with enough context to occur exactly once.
RETRY_OWNER_CLAUSE = (
    "WHERE id = p_job_id AND user_id = p_user_id FOR UPDATE;\n"
    "  IF NOT FOUND THEN\n"
    "    RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'job_not_found';\n"
    "  END IF;\n"
    "  IF v_job.status <> 'failed' THEN"
)
DELETE_OWNER_CLAUSE = "  FROM jobs\n  WHERE id = p_job_id AND user_id = p_user_id\n  FOR UPDATE;"
WITHOUT_OWNER = ("AND user_id = p_user_id", "")

NOT_FOUND = (False, None, None, "job_not_found", None)


def _migration(name, schema, drop_from=None):
    """The migration text for a scratch schema; drop_from removes the owner clause inside that exact snippet."""
    sql = (BACKEND / "sql/migrations" / name).read_text(encoding="utf-8")
    if drop_from is not None:
        assert sql.count(drop_from) == 1, f"the control's snippet no longer occurs exactly once in {name}"
        sql = sql.replace(drop_from, drop_from.replace(*WITHOUT_OWNER), 1)
    sql = sql.removeprefix("BEGIN;\n")
    if sql.rstrip().endswith("COMMIT;"):
        sql = sql.rstrip()[:-len("COMMIT;")]
    sql = re.sub(r"\bpublic\b", schema, sql)
    sql = sql.replace("FROM PUBLIC, anon, authenticated", "FROM PUBLIC")
    return sql.replace("TO service_role", "TO PUBLIC")


@contextmanager
def scratch_schema(migration, drop_from=None):
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    psycopg = pytest.importorskip("psycopg", reason="psycopg is required for PostgreSQL integration tests")
    schema = f"job_ownership_{uuid.uuid4().hex}"
    connection = psycopg.connect(database_url)
    try:
        with connection.cursor() as cursor:
            cursor.execute(f'CREATE SCHEMA "{schema}"')
            cursor.execute(f'SET LOCAL search_path TO "{schema}"')
            cursor.execute(BASE_TABLES)
            cursor.execute(_migration(migration, schema, drop_from))
            yield cursor
    finally:
        connection.rollback()
        connection.close()


def _attempt(cursor, query, params):
    """("rows", rows) or ("error", message); a failed call doesn't abort the test's transaction."""
    import psycopg

    cursor.execute("SAVEPOINT attempt")
    try:
        cursor.execute(query, params)
        rows = cursor.fetchall()
    except psycopg.errors.RaiseException as error:
        cursor.execute("ROLLBACK TO SAVEPOINT attempt")
        return "error", error.diag.message_primary
    cursor.execute("RELEASE SAVEPOINT attempt")
    return "rows", rows


def _users(cursor):
    user_a, user_b = uuid.uuid4(), uuid.uuid4()
    cursor.execute("INSERT INTO user_profiles (id) VALUES (%s), (%s)", (user_a, user_b))
    return user_a, user_b


def _insert_job(cursor, user_id, status, video_hash=None):
    job_id = uuid.uuid4()
    cursor.execute(
        "INSERT INTO jobs (id, user_id, status, gcs_path, video_hash) VALUES (%s, %s, %s, %s, %s)",
        (job_id, user_id, status, f"processed/{user_id}/{job_id}/video.mp4", video_hash),
    )
    return job_id


def _row(cursor, job_id, columns="status, retry_count, user_id"):
    cursor.execute(f"SELECT {columns} FROM jobs WHERE id = %s", (job_id,))
    return cursor.fetchone()


def _retry(cursor, job_id, user_id):
    return _attempt(cursor, "SELECT id, status FROM retry_job_secure(%s, %s, 3, 1)", (job_id, user_id))


def _delete(cursor, job_id, user_id):
    return _attempt(cursor, "SELECT * FROM delete_job_permanent_secure(%s, %s)", (job_id, user_id))


# ---------------------------------------------------------------------------
# retry_job_secure (018)
# ---------------------------------------------------------------------------

def test_b_retrying_as_failed_job_is_job_not_found_and_a_still_can():
    with scratch_schema(RETRY) as cursor:
        user_a, user_b = _users(cursor)
        job = _insert_job(cursor, user_a, "failed")

        assert _retry(cursor, job, user_b) == ("error", "job_not_found")
        assert _row(cursor, job) == ("failed", 0, user_a)

        assert _retry(cursor, job, user_a) == ("rows", [(job, "pending")])


def test_control_without_the_retry_owner_clause_b_is_no_longer_told_job_not_found():
    with scratch_schema(RETRY, drop_from=RETRY_OWNER_CLAUSE) as cursor:
        user_a, user_b = _users(cursor)
        job = _insert_job(cursor, user_a, "failed")

        assert _retry(cursor, job, user_b) != ("error", "job_not_found")


# ---------------------------------------------------------------------------
# delete_job_permanent_secure (020)
# ---------------------------------------------------------------------------

def test_b_deleting_as_job_is_job_not_found_reveals_nothing_and_a_still_can():
    with scratch_schema(DELETE) as cursor:
        user_a, user_b = _users(cursor)
        completed = _insert_job(cursor, user_a, "completed")
        processing = _insert_job(cursor, user_a, "processing")

        # Not "job_not_terminal" with A's media key for the running job: B learns nothing.
        assert _delete(cursor, completed, user_b) == ("rows", [NOT_FOUND])
        assert _delete(cursor, processing, user_b) == ("rows", [NOT_FOUND])
        assert _row(cursor, completed, "status, user_id") == ("completed", user_a)
        assert _row(cursor, processing, "status, user_id") == ("processing", user_a)
        cursor.execute("SELECT count(*) FROM media_delete_outbox")
        assert cursor.fetchone() == (0,)

        outcome, rows = _delete(cursor, completed, user_a)
        assert outcome == "rows" and rows[0][0] is True
        assert _row(cursor, completed) is None


def test_control_without_the_delete_owner_clause_b_is_no_longer_told_job_not_found():
    with scratch_schema(DELETE, drop_from=DELETE_OWNER_CLAUSE) as cursor:
        user_a, user_b = _users(cursor)
        completed = _insert_job(cursor, user_a, "completed")

        assert _delete(cursor, completed, user_b) != ("rows", [NOT_FOUND])


def _derived(cursor, user_id, video_hash, label):
    for table in DERIVED_TABLES:
        cursor.execute(
            f"INSERT INTO {table} (user_id, video_hash, label) VALUES (%s, %s, %s)", (user_id, video_hash, label)
        )


def _derived_labels(cursor):
    """{table: sorted labels still present}."""
    labels = {}
    for table in DERIVED_TABLES:
        cursor.execute(f"SELECT label FROM {table} ORDER BY label")
        labels[table] = [label for (label,) in cursor.fetchall()]
    return labels


def test_a_permanent_delete_removes_only_the_callers_derived_data_of_that_file():
    with scratch_schema(DELETE) as cursor:
        user_a, user_b = _users(cursor)
        job = _insert_job(cursor, user_a, "completed", video_hash="hashshared")
        _insert_job(cursor, user_b, "completed", video_hash="hashshared")
        _derived(cursor, user_a, "hashshared", "a-shared")
        _derived(cursor, user_b, "hashshared", "b-shared")
        _derived(cursor, user_a, "hashother", "a-other")

        assert _delete(cursor, job, user_a)[1][0][0] is True

        assert _derived_labels(cursor) == {table: ["a-other", "b-shared"] for table in DERIVED_TABLES}
        cursor.execute("SELECT user_id, media_key FROM media_delete_outbox WHERE media_key LIKE 'screenshots/%'")
        assert cursor.fetchall() == [(user_a, f"screenshots/{user_a}/hashshared/")]


def test_derived_data_stays_while_the_owner_has_another_job_for_the_file():
    with scratch_schema(DELETE) as cursor:
        user_a, _user_b = _users(cursor)
        job = _insert_job(cursor, user_a, "completed", video_hash="hashkept")
        _insert_job(cursor, user_a, "failed", video_hash="hashkept")
        _derived(cursor, user_a, "hashkept", "a-kept")

        assert _delete(cursor, job, user_a)[1][0][0] is True

        assert _derived_labels(cursor) == {table: ["a-kept"] for table in DERIVED_TABLES}
        cursor.execute("SELECT count(*) FROM media_delete_outbox WHERE media_key LIKE 'screenshots/%'")
        assert cursor.fetchone() == (0,)
