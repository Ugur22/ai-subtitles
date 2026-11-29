"""Real-SQL tests for the terminal transitions and the quota and usage ledgers of migration 005.

fail_job_secure, cancel_job_secure, adjust_job_quota_reservation, release_job_quota_reservation,
increment_monthly_usage and consume_rate_limit were protected only by string checks in
test_job_security.py. These run them, as the live definitions (no later migration replaces
them), on a schema with every job migration applied.

Skipped unless TEST_DATABASE_URL points at a scratch database; `make check` always skips them.
"""
import threading
import time
import uuid

from postgres_job_schema import connect, job_schema

CURRENT = "date_trunc('month', now() AT TIME ZONE 'UTC')::date"
PREVIOUS = f"({CURRENT} - interval '1 month')::date"


def _user(cursor):
    user_id = uuid.uuid4()
    cursor.execute("INSERT INTO user_profiles (id) VALUES (%s)", (user_id,))
    return user_id


def _usage(cursor, user_id, period, reserved=0, used=0):
    cursor.execute(
        f"""
        INSERT INTO user_usage_monthly (user_id, period_start, reserved_transcription_seconds, transcription_seconds)
        VALUES (%s, {period}, %s, %s)
        ON CONFLICT (user_id, period_start) DO UPDATE
        SET reserved_transcription_seconds = EXCLUDED.reserved_transcription_seconds,
            transcription_seconds = EXCLUDED.transcription_seconds
        """,
        (user_id, reserved, used),
    )


def _job(cursor, user_id, status="processing", reserved=120, period=CURRENT):
    job_id = uuid.uuid4()
    cursor.execute(
        f"""
        INSERT INTO jobs (id, user_id, status, quota_reserved_seconds, quota_reservation_period)
        VALUES (%s, %s, %s, %s, CASE WHEN %s > 0 THEN {period} END)
        """,
        (job_id, user_id, status, reserved, reserved),
    )
    return job_id


def _job_row(cursor, job_id):
    cursor.execute(
        "SELECT status, quota_reserved_seconds, quota_reservation_period IS NULL, error_code "
        "FROM jobs WHERE id = %s",
        (job_id,),
    )
    return cursor.fetchone()


def _ledger(cursor, user_id, period):
    cursor.execute(
        f"SELECT reserved_transcription_seconds, transcription_seconds FROM user_usage_monthly "
        f"WHERE user_id = %s AND period_start = {period}",
        (user_id,),
    )
    return cursor.fetchone()


def _call(cursor, sql, params):
    cursor.execute(sql, params)
    return cursor.fetchone()[0]


# ---------------------------------------------------------------------------
# fail_job_secure and cancel_job_secure: terminal, compare-and-set, release the reservation
# ---------------------------------------------------------------------------

def test_failing_a_job_releases_its_reservation_once():
    with job_schema(prefix="quota_fail") as (cursor, _schema):
        user_id = _user(cursor)
        _usage(cursor, user_id, CURRENT, reserved=120)
        job_id = _job(cursor, user_id)

        assert _call(cursor, "SELECT fail_job_secure(%s, 'boom', 'worker_error')", (job_id,)) is True
        assert _job_row(cursor, job_id) == ("failed", 0, True, "worker_error")
        assert _ledger(cursor, user_id, CURRENT) == (0, 0)

        # A second failure is a no-op: no second release, no overwrite of the first error.
        assert _call(cursor, "SELECT fail_job_secure(%s, 'again', 'other')", (job_id,)) is False
        assert _job_row(cursor, job_id) == ("failed", 0, True, "worker_error")
        assert _ledger(cursor, user_id, CURRENT) == (0, 0)


def test_a_finished_or_ownerless_job_is_never_failed():
    with job_schema(prefix="quota_fail_terminal") as (cursor, _schema):
        user_id = _user(cursor)
        for status in ("completed", "cancelled"):
            job_id = _job(cursor, user_id, status=status, reserved=0)
            assert _call(cursor, "SELECT fail_job_secure(%s, 'boom', 'worker_error')", (job_id,)) is False
            assert _job_row(cursor, job_id) == (status, 0, True, None)

        ownerless = _job(cursor, None, reserved=0)
        assert _call(cursor, "SELECT fail_job_secure(%s, 'boom', 'worker_error')", (ownerless,)) is False
        assert _job_row(cursor, ownerless) == ("processing", 0, True, None)


def test_cancelling_releases_the_reservation_and_only_the_owner_can():
    with job_schema(prefix="quota_cancel") as (cursor, _schema):
        owner, other = _user(cursor), _user(cursor)
        _usage(cursor, owner, CURRENT, reserved=120)
        job_id = _job(cursor, owner, status="pending")

        assert _call(cursor, "SELECT cancel_job_secure(%s, %s)", (job_id, other)) is False
        assert _job_row(cursor, job_id) == ("pending", 120, False, None)
        assert _ledger(cursor, owner, CURRENT) == (120, 0)

        assert _call(cursor, "SELECT cancel_job_secure(%s, %s)", (job_id, owner)) is True
        assert _job_row(cursor, job_id) == ("cancelled", 0, True, None)
        assert _ledger(cursor, owner, CURRENT) == (0, 0)

        assert _call(cursor, "SELECT cancel_job_secure(%s, %s)", (job_id, owner)) is False
        assert _ledger(cursor, owner, CURRENT) == (0, 0)


def test_a_finished_job_is_never_cancelled():
    with job_schema(prefix="quota_cancel_terminal") as (cursor, _schema):
        owner = _user(cursor)
        for status in ("completed", "failed"):
            job_id = _job(cursor, owner, status=status, reserved=0)
            assert _call(cursor, "SELECT cancel_job_secure(%s, %s)", (job_id, owner)) is False
            assert _job_row(cursor, job_id)[0] == status


def test_releases_come_out_of_the_reservations_own_month():
    # A job reserved last month and ended this month gives back last month's reservation;
    # this month's ledger row, holding another job's reservation, is untouched.
    calls = {
        "fail": "SELECT fail_job_secure(%s, 'boom', 'worker_error')",
        "cancel": "SELECT cancel_job_secure(%s, %s)",
        "release": "SELECT release_job_quota_reservation(%s)",
    }
    for name, sql in calls.items():
        with job_schema(prefix=f"quota_period_{name}") as (cursor, _schema):
            user_id = _user(cursor)
            _usage(cursor, user_id, PREVIOUS, reserved=120)
            _usage(cursor, user_id, CURRENT, reserved=50)
            job_id = _job(cursor, user_id, period=PREVIOUS)
            params = (job_id, user_id) if name == "cancel" else (job_id,)

            assert _call(cursor, sql, params) is True, name
            assert _ledger(cursor, user_id, PREVIOUS) == (0, 0), name
            assert _ledger(cursor, user_id, CURRENT) == (50, 0), name
            assert _job_row(cursor, job_id)[1:3] == (0, True), name


# ---------------------------------------------------------------------------
# adjust_job_quota_reservation and release_job_quota_reservation
# ---------------------------------------------------------------------------

def test_adjusting_moves_the_reservation_within_its_own_month():
    with job_schema(prefix="quota_adjust") as (cursor, _schema):
        user_id = _user(cursor)
        _usage(cursor, user_id, PREVIOUS, reserved=120)
        job_id = _job(cursor, user_id, period=PREVIOUS)

        assert _call(cursor, "SELECT adjust_job_quota_reservation(%s, %s, 300, 3600)", (job_id, user_id)) is True

        assert _ledger(cursor, user_id, PREVIOUS) == (300, 0)
        assert _ledger(cursor, user_id, CURRENT) is None
        cursor.execute(f"SELECT quota_reserved_seconds, quota_reservation_period = {PREVIOUS} FROM jobs WHERE id = %s",
                       (job_id,))
        assert cursor.fetchone() == (300, True)


def test_adjusting_past_the_monthly_limit_changes_nothing():
    with job_schema(prefix="quota_adjust_limit") as (cursor, _schema):
        user_id = _user(cursor)
        _usage(cursor, user_id, CURRENT, reserved=120, used=3400)
        job_id = _job(cursor, user_id)

        # 3400 used + 120 reserved - 120 (this job's) + 300 = 3700 > 3600
        assert _call(cursor, "SELECT adjust_job_quota_reservation(%s, %s, 300, 3600)", (job_id, user_id)) is False
        assert _ledger(cursor, user_id, CURRENT) == (120, 3400)
        assert _job_row(cursor, job_id) == ("processing", 120, False, None)

        # Exactly at the limit is allowed: 3400 + 200 = 3600.
        assert _call(cursor, "SELECT adjust_job_quota_reservation(%s, %s, 200, 3600)", (job_id, user_id)) is True
        assert _ledger(cursor, user_id, CURRENT) == (200, 3400)


def test_only_the_owner_of_a_processing_job_can_adjust_it():
    with job_schema(prefix="quota_adjust_owner") as (cursor, _schema):
        owner, other = _user(cursor), _user(cursor)
        _usage(cursor, owner, CURRENT, reserved=120)
        job_id = _job(cursor, owner)
        pending = _job(cursor, owner, status="pending", reserved=0)

        assert _call(cursor, "SELECT adjust_job_quota_reservation(%s, %s, 300, NULL)", (job_id, other)) is False
        assert _call(cursor, "SELECT adjust_job_quota_reservation(%s, %s, 300, NULL)", (pending, owner)) is False
        assert _ledger(cursor, owner, CURRENT) == (120, 0)
        assert _job_row(cursor, job_id) == ("processing", 120, False, None)


def test_releasing_a_job_without_a_reservation_only_clears_its_period():
    with job_schema(prefix="quota_release_zero") as (cursor, _schema):
        user_id = _user(cursor)
        _usage(cursor, user_id, CURRENT, reserved=50)
        job_id = _job(cursor, user_id, reserved=0)
        # A period without seconds is allowed by the CHECK; release must clear it.
        cursor.execute(f"UPDATE jobs SET quota_reservation_period = {CURRENT} WHERE id = %s", (job_id,))

        assert _call(cursor, "SELECT release_job_quota_reservation(%s)", (job_id,)) is True
        assert _job_row(cursor, job_id)[1:3] == (0, True)
        assert _ledger(cursor, user_id, CURRENT) == (50, 0)
        assert _call(cursor, "SELECT release_job_quota_reservation(%s)", (_job(cursor, None, reserved=0),)) is False


# ---------------------------------------------------------------------------
# increment_monthly_usage
# ---------------------------------------------------------------------------

def _monthly(cursor, user_id):
    cursor.execute(
        f"SELECT transcription_seconds, llm_tokens, chat_messages FROM user_usage_monthly "
        f"WHERE user_id = %s AND period_start = {CURRENT}",
        (user_id,),
    )
    return cursor.fetchone()


def test_usage_adds_up_in_the_current_month_and_ignores_negative_amounts():
    with job_schema(prefix="usage_add") as (cursor, _schema):
        user_id = _user(cursor)

        cursor.execute("SELECT increment_monthly_usage(%s, 60, 1000, 1)", (user_id,))
        cursor.execute("SELECT increment_monthly_usage(%s, 30, 500, 2)", (user_id,))
        cursor.execute("SELECT increment_monthly_usage(%s, -100, -100, -100)", (user_id,))

        assert _monthly(cursor, user_id) == (90, 1500, 3)


def test_concurrent_usage_increments_are_never_lost():
    # The second caller must wait for the first one's row and then add to it; a read-modify-write
    # version would either not wait or overwrite the first increment.
    with job_schema(prefix="usage_concurrent", committed=True) as (cursor, schema):
        user_id = _user(cursor)
        cursor.connection.commit()
        cursor.execute("SELECT increment_monthly_usage(%s, 0, 1, 0)", (user_id,))
        cursor.connection.commit()

        first, second = connect(schema), connect(schema)
        try:
            first.execute("SELECT increment_monthly_usage(%s, 0, 10, 0)", (user_id,))
            second_pid = second.info.backend_pid
            errors = []

            def add_twenty():
                try:
                    second.execute("SELECT increment_monthly_usage(%s, 0, 20, 0)", (user_id,))
                    second.commit()
                except Exception as error:  # surfaced below; a thread can't fail the test itself
                    errors.append(error)

            thread = threading.Thread(target=add_twenty)
            thread.start()
            deadline, waiting = time.monotonic() + 10, False
            while time.monotonic() < deadline and not waiting:
                cursor.execute(
                    "SELECT wait_event_type = 'Lock' FROM pg_stat_activity WHERE pid = %s", (second_pid,)
                )
                waiting = bool((cursor.fetchone() or [False])[0])
                cursor.connection.commit()
                time.sleep(0.05)

            first.commit()
            thread.join(timeout=10)

            assert waiting, "the second increment did not wait for the first one's row"
            assert not thread.is_alive() and errors == []
            assert _monthly(cursor, user_id)[1] == 31
        finally:
            first.close()
            second.close()


# ---------------------------------------------------------------------------
# consume_rate_limit
# ---------------------------------------------------------------------------

def test_rate_limit_refuses_at_the_limit_and_resets_in_a_new_window():
    with job_schema(prefix="rate_limit") as (cursor, _schema):
        user_id, other = _user(cursor), _user(cursor)
        cursor.execute("SELECT now() - interval '1 hour', now(), now() - interval '2 hours'")
        window, next_window, old_window = cursor.fetchone()
        consume = "SELECT consume_rate_limit(%s, 'upload', 2, %s)"

        assert _call(cursor, consume, (user_id, window)) is True
        assert _call(cursor, consume, (user_id, window)) is True
        assert _call(cursor, consume, (user_id, window)) is False
        # An older window never reopens a full one.
        assert _call(cursor, consume, (user_id, old_window)) is False
        cursor.execute("SELECT count FROM rate_limits WHERE user_id = %s AND limit_type = 'upload'", (user_id,))
        assert cursor.fetchone() == (2,)

        # Limits are per user and per limit type.
        assert _call(cursor, consume, (other, window)) is True
        assert _call(cursor, "SELECT consume_rate_limit(%s, 'chat', 2, %s)", (user_id, window)) is True

        assert _call(cursor, consume, (user_id, next_window)) is True
        cursor.execute(
            "SELECT count, window_start = %s FROM rate_limits WHERE user_id = %s AND limit_type = 'upload'",
            (next_window, user_id),
        )
        assert cursor.fetchone() == (1, True)
