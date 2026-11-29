"""Migration 025 (video_summaries) against a real PostgreSQL.

What this file checks:
- the claim, lease and retry rules of claim_video_summary;
- that save, release and fail write only while their lease is current;
- that RLS lets an authenticated user read only their own summary, and none of
  the internal columns;
- that delete_job_permanent_secure removes the summary only for the owner.

The rows are built the way the API will use them: two users share one
video_hash, as with a file uploaded by both.

Skipped unless TEST_DATABASE_URL points at a scratch database (with psycopg
installed). `make check` always runs without it; CI's backend job runs it.
"""
import json
import uuid
from contextlib import contextmanager

import pytest

from postgres_job_schema import JOB_MIGRATIONS, job_schema

MIGRATIONS = (*JOB_MIGRATIONS, "025_video_summaries.sql")
HASH = "a" * 64
OTHER_HASH = "b" * 64
# Derived tables 020's delete function touches; the summary test only needs them to exist.
DERIVED_STUBS = (
    "pipeline_cache", "transcript_embeddings", "transcript_embeddings_v2",
    "audio_event_embeddings", "audio_event_embeddings_v2", "image_embeddings", "face_tags",
)


@contextmanager
def summary_schema(real_grants: bool = False):
    with job_schema(MIGRATIONS, real_grants=real_grants, prefix="video_summaries") as (cursor, schema):
        for table in DERIVED_STUBS:
            cursor.execute(f"CREATE TABLE IF NOT EXISTS {table} (user_id UUID, video_hash TEXT)")
        user_a, user_b = uuid.uuid4(), uuid.uuid4()
        for user in (user_a, user_b):
            cursor.execute("INSERT INTO user_profiles (id) VALUES (%s)", (user,))
            cursor.execute(
                "INSERT INTO jobs (id, user_id, status, video_hash) VALUES (%s, %s, 'completed', %s)",
                (uuid.uuid4(), user, HASH),
            )
        yield cursor, schema, user_a, user_b


def claim(cursor, user, video_hash=HASH, fingerprint="fp1", provider="openai", model="m1", key="k1"):
    cursor.execute(
        "SELECT claim_token, status, summary FROM claim_video_summary(%s, %s, %s, %s, %s, %s)",
        (user, video_hash, fingerprint, provider, model, key),
    )
    return cursor.fetchone()


def save(cursor, user, token, summary, done=False):
    cursor.execute(
        "SELECT save_video_summary_step(%s, %s, %s, %s::jsonb, %s)",
        (user, HASH, token, json.dumps(summary), done),
    )
    return cursor.fetchone()[0]


def fail(cursor, user, token, code="llm_unknown"):
    cursor.execute("SELECT fail_video_summary(%s, %s, %s, %s, %s)", (user, HASH, token, code, "boom"))
    return cursor.fetchone()[0]


def row(cursor, user):
    cursor.execute(
        "SELECT status, attempt_count, step_claims, error_code, summary, claim_token "
        "FROM video_summaries WHERE user_id = %s AND video_hash = %s",
        (user, HASH),
    )
    return cursor.fetchone()


def age(cursor, user, column, interval):
    cursor.execute(
        f"UPDATE video_summaries SET {column} = now() - %s::interval WHERE user_id = %s AND video_hash = %s",
        (interval, user, HASH),
    )


def test_a_held_lease_is_exclusive_and_an_expired_one_fences_the_old_holder():
    with summary_schema() as (cursor, _schema, user_a, _user_b):
        first = claim(cursor, user_a)
        assert first[0] is not None and first[1] == "generating"
        assert claim(cursor, user_a)[0] is None

        age(cursor, user_a, "claimed_at", "91 seconds")
        second = claim(cursor, user_a)
        assert second[0] is not None and second[0] != first[0]

        assert save(cursor, user_a, first[0], {"scenes": ["stale"]}) is False
        cursor.execute("SELECT release_video_summary(%s, %s, %s)", (user_a, HASH, first[0]))
        assert cursor.fetchone()[0] is False
        assert fail(cursor, user_a, first[0]) is False
        assert row(cursor, user_a)[4] == {}
        assert row(cursor, user_a)[5] == second[0]


def test_steps_resume_from_the_saved_tree_and_ready_is_final():
    with summary_schema() as (cursor, _schema, user_a, _user_b):
        token = claim(cursor, user_a)[0]
        cursor.execute("UPDATE video_summaries SET step_claims = 49")
        assert save(cursor, user_a, token, {"scenes": [1]}) is True
        assert row(cursor, user_a)[2] == 0  # progress resets the step-lease count
        resumed = claim(cursor, user_a)
        assert resumed[0] is not None and resumed[2] == {"scenes": [1]}

        assert save(cursor, user_a, resumed[0], {"scenes": [1, 2], "episode": "e"}, done=True) is True
        token, status, summary = claim(cursor, user_a)
        assert token is None and status == "ready" and summary["episode"] == "e"


def test_failures_cool_down_cap_at_three_and_a_config_change_lifts_both():
    with summary_schema() as (cursor, _schema, user_a, _user_b):
        for attempt in range(1, 4):
            token = claim(cursor, user_a)[0]
            assert token is not None, f"attempt {attempt} should be claimable"
            assert fail(cursor, user_a, token) is True
            assert claim(cursor, user_a)[0] is None  # 1 hour cooldown
            age(cursor, user_a, "updated_at", "2 hours")

        assert row(cursor, user_a)[1] == 3
        assert claim(cursor, user_a)[0] is None  # capped, cooldown over

        assert claim(cursor, user_a, key="k2")[0] is not None
        assert row(cursor, user_a)[1] == 0


def test_config_errors_wait_for_a_new_key_and_quota_errors_for_a_day():
    with summary_schema() as (cursor, _schema, user_a, _user_b):
        fail(cursor, user_a, claim(cursor, user_a)[0], code="llm_config")
        age(cursor, user_a, "updated_at", "30 days")
        assert claim(cursor, user_a)[0] is None
        token = claim(cursor, user_a, key="k2")[0]
        assert token is not None

        fail(cursor, user_a, token, code="llm_provider_quota")
        age(cursor, user_a, "updated_at", "2 hours")
        assert claim(cursor, user_a, key="k2")[0] is None
        age(cursor, user_a, "updated_at", "25 hours")
        assert claim(cursor, user_a, key="k2")[0] is not None


def test_a_new_fingerprint_starts_over_with_an_empty_tree():
    with summary_schema() as (cursor, _schema, user_a, _user_b):
        token = claim(cursor, user_a)[0]
        save(cursor, user_a, token, {"episode": "old"}, done=True)

        token, status, summary = claim(cursor, user_a, fingerprint="fp2")
        assert token is not None and status == "generating" and summary == {}
        assert row(cursor, user_a)[:2] == ("generating", 0)


def test_too_many_step_leases_fail_the_attempt():
    with summary_schema() as (cursor, _schema, user_a, _user_b):
        claim(cursor, user_a)
        cursor.execute("UPDATE video_summaries SET step_claims = 50, claimed_at = NULL, claim_token = NULL")
        token, status, _summary = claim(cursor, user_a)
        assert token is None and status == "failed"
        status, attempts, steps, code, _summary, _token = row(cursor, user_a)
        assert (status, attempts, steps, code) == ("failed", 1, 0, "step_limit")


def test_no_summary_without_a_job_of_the_same_user():
    with summary_schema() as (cursor, _schema, user_a, user_b):
        assert claim(cursor, user_a, video_hash=OTHER_HASH) == (None, None, None)
        cursor.execute("SELECT count(*) FROM video_summaries")
        assert cursor.fetchone()[0] == 0
        # user B has a job for HASH, so B gets an own row, never A's.
        assert claim(cursor, user_b)[0] is not None
        assert row(cursor, user_a) is None


def test_delete_removes_only_the_owners_summary():
    with summary_schema() as (cursor, _schema, user_a, user_b):
        for user in (user_a, user_b):
            save(cursor, user, claim(cursor, user)[0], {"episode": str(user)}, done=True)
        cursor.execute("SELECT id FROM jobs WHERE user_id = %s", (user_a,))
        job_a = cursor.fetchone()[0]

        cursor.execute("SELECT deleted FROM delete_job_permanent_secure(%s, %s)", (job_a, user_a))
        assert cursor.fetchone()[0] is True
        assert row(cursor, user_a) is None
        assert row(cursor, user_b)[0] == "ready"


AUTH_UID_FROM_CLAIMS = """
CREATE OR REPLACE FUNCTION auth.uid() RETURNS UUID LANGUAGE sql STABLE AS
$$ SELECT nullif(current_setting('request.jwt.claims', true)::json->>'sub', '')::uuid $$;
"""


def test_rls_shows_a_user_only_their_own_public_columns():
    with summary_schema(real_grants=True) as (cursor, schema, user_a, user_b):
        for user in (user_a, user_b):
            save(cursor, user, claim(cursor, user)[0], {"episode": str(user)}, done=True)
        cursor.execute(AUTH_UID_FROM_CLAIMS)
        cursor.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO anon, authenticated')
        cursor.execute("GRANT USAGE ON SCHEMA auth TO anon, authenticated")

        cursor.execute("SET LOCAL ROLE authenticated")
        cursor.execute("SELECT set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": str(user_a)}),))
        cursor.execute("SELECT user_id, summary FROM video_summaries WHERE video_hash = %s", (HASH,))
        assert cursor.fetchall() == [(user_a, {"episode": str(user_a)})]

        for statement in (
            "SELECT error FROM video_summaries",
            "SELECT claim_token FROM video_summaries",
            f"UPDATE video_summaries SET status = 'ready' WHERE user_id = '{user_a}'",
            f"INSERT INTO video_summaries (user_id, video_hash, source_fingerprint) VALUES ('{user_a}', 'x', 'f')",
            f"SELECT * FROM claim_video_summary('{user_a}', '{HASH}', 'fp9', 'p', 'm', 'k')",
        ):
            with pytest.raises(Exception, match="permission denied"):
                with cursor.connection.transaction():
                    cursor.execute(statement)

        cursor.execute("RESET ROLE")
        cursor.execute("SET LOCAL ROLE anon")
        with pytest.raises(Exception, match="permission denied"):
            with cursor.connection.transaction():
                cursor.execute("SELECT summary FROM video_summaries")
