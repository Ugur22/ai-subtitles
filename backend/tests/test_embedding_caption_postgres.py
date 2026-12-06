import datetime
import os
import re
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from sql_migrations import live_function


BACKEND = Path(__file__).resolve().parents[1]
BGE = "BAAI/bge-small-en-v1.5"
MINILM = "all-MiniLM-L6-v2"


def _vector(size=384, axis=0):
    return [float(i == axis) for i in range(size)]


@pytest.fixture
def database():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    psycopg = pytest.importorskip("psycopg")
    from psycopg import sql
    from psycopg.types.json import Jsonb

    connection = psycopg.connect(url, autocommit=True)
    connection.execute("CREATE EXTENSION IF NOT EXISTS vector")
    connection.autocommit = False
    schema = f"embedding_caption_{uuid.uuid4().hex}"
    roles = {name: f"{name}_{uuid.uuid4().hex}" for name in ("anon", "authenticated", "service_role")}
    try:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        connection.execute(sql.SQL("SET LOCAL search_path = {}, public").format(sql.Identifier(schema)))
        for role in roles.values():
            connection.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
            connection.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sql.Identifier(schema), sql.Identifier(role)))
        connection.execute("""
            CREATE FUNCTION current_uid() RETURNS uuid LANGUAGE sql AS $$
              SELECT NULLIF(current_setting('request.jwt.claim.sub', true), '')::uuid
            $$;
            CREATE TABLE user_profiles (id uuid PRIMARY KEY);
            CREATE TABLE jobs (id uuid PRIMARY KEY, user_id uuid REFERENCES user_profiles(id), video_hash text);
        """)
        owners = (uuid.uuid4(), uuid.uuid4())
        for owner in owners:
            connection.execute("INSERT INTO user_profiles VALUES (%s)", (owner,))

        def migration(relative):
            source = (BACKEND / relative).read_text()
            source = source.replace("auth.uid()", f"{schema}.current_uid()")
            source = re.sub(r"\bpublic\b", schema, source)
            source = source.replace(f"SET search_path = {schema}", f"SET search_path = {schema}, public")
            source = re.sub(r"(?m)^BEGIN;\s*$|^COMMIT;\s*$", "", source)
            for original, role in roles.items():
                source = re.sub(rf"\b{original}\b", role, source)
            connection.execute(source)

        yield SimpleNamespace(connection=connection, migrate=migration, owners=owners,
                              schema=schema, roles=roles, json=Jsonb, sql=sql)
    finally:
        connection.rollback()
        connection.close()


@pytest.fixture
def indexes(database):
    db = database
    db.migrate("sql/migrations/010_owner_scoped_transcript_audio_embeddings.sql")
    db.migrate("sql/migrations/013_transcript_embeddings_index_config.sql")
    db.migrate("sql/migrations/013_transcript_embeddings_index_config.sql")
    return db


def _transcript_rows(count, label="line"):
    return [dict(chunk_index=i, start_time=i, end_time=i + 1, start_timestamp="00:00:00",
                 end_timestamp="00:00:01", speaker="Person", segment_count=3,
                 chunk_text=f"{label}-{i}", embedding=_vector()) for i in range(count)]


def _replace(db, owner, count, model=BGE, config="chunk_size_3", label="line"):
    return db.connection.execute(
        "SELECT replace_transcript_embedding_index(%s, 'same-hash', %s, %s, %s)",
        (owner, model, db.json(_transcript_rows(count, label)), config),
    ).fetchone()[0]


def _search(db, owner, model=BGE, config="chunk_size_3"):
    return db.connection.execute(
        "SELECT chunk_text FROM search_transcript_chunks_by_embedding_v2(%s, %s::vector, %s, 'same-hash', 20, %s)",
        (owner, str(_vector()), model, config),
    ).fetchall()


def test_embedding_migration_preserves_legacy_upserts_and_search(indexes):
    db = indexes
    owner = db.owners[0]
    db.connection.execute("""
        INSERT INTO transcript_embeddings
          (user_id, video_hash, chunk_index, start_time, end_time, start_timestamp,
           end_timestamp, segment_count, chunk_text, embedding)
        VALUES (%s, 'same-hash', 0, 0, 1, '00:00:00', '00:00:01', 3, 'legacy', %s::vector)
        ON CONFLICT(user_id, video_hash, chunk_index) DO UPDATE SET chunk_text = EXCLUDED.chunk_text
    """, (owner, str(_vector())))
    assert db.connection.execute(
        "SELECT chunk_text FROM search_transcript_chunks_by_embedding(%s, %s::vector, 'same-hash', 5)",
        (owner, str(_vector())),
    ).fetchall() == [("legacy",)]


def test_atomic_replacement_is_owner_model_config_scoped_and_rolls_back(indexes):
    db = indexes
    alice, bob = db.owners
    assert _replace(db, alice, 3) == 3
    _replace(db, alice, 2, model=MINILM, label="minilm")
    _replace(db, alice, 1, config="chunk_size_5", label="config5")
    _replace(db, bob, 2, label="bob")
    assert set(_search(db, alice)) == {("line-0",), ("line-1",), ("line-2",)}
    assert _search(db, alice, config="chunk_size_5") == [("config5-0",)]
    assert len(_search(db, alice, model=MINILM)) == 2
    invalid = _transcript_rows(1)
    invalid[0]["embedding"] = [1.0, 0.0]
    with pytest.raises(Exception, match="dimensions"):
        with db.connection.transaction():
            db.connection.execute(
                "SELECT replace_transcript_embedding_index(%s, 'same-hash', %s, %s, 'chunk_size_3')",
                (alice, BGE, db.json(invalid)),
            )
    assert len(_search(db, alice)) == 3
    _replace(db, alice, 1)
    assert _search(db, alice) == [("line-0",)]
    assert len(_search(db, bob)) == 2
    assert len(_search(db, alice, model=MINILM)) == 2


def test_audio_replacement_and_last_job_cleanup_preserve_other_owners(indexes):
    db = indexes
    alice, bob = db.owners
    job_ids = [uuid.uuid4() for _ in range(3)]
    for job_id, owner in zip(job_ids, (alice, alice, bob)):
        db.connection.execute("INSERT INTO jobs VALUES (%s, %s, 'same-hash')", (job_id, owner))
    rows = [dict(segment_id=str(i), start_time=i, end_time=i + 1, speaker="Person",
                 description=f"laughter-{i}", embedding=_vector()) for i in range(3)]
    for owner in (alice, bob):
        _replace(db, owner, 2)
        db.connection.execute("SELECT replace_audio_embedding_index(%s, 'same-hash', %s, %s)",
                              (owner, BGE, db.json(rows)))
    db.connection.execute("SELECT replace_audio_embedding_index(%s, 'same-hash', %s, %s)",
                          (alice, BGE, db.json(rows[:1])))
    assert db.connection.execute("SELECT count(*) FROM audio_event_embeddings_v2 WHERE user_id=%s", (alice,)).fetchone()[0] == 1
    db.connection.execute("DELETE FROM jobs WHERE id=%s", (job_ids[0],))
    assert len(_search(db, alice)) == 2
    db.connection.execute("DELETE FROM jobs WHERE id=%s", (job_ids[1],))
    assert _search(db, alice) == []
    assert db.connection.execute("SELECT count(*) FROM audio_event_embeddings_v2 WHERE user_id=%s", (alice,)).fetchone()[0] == 0
    assert len(_search(db, bob)) == 2
    assert db.connection.execute("SELECT count(*) FROM audio_event_embeddings_v2 WHERE user_id=%s", (bob,)).fetchone()[0] == 3


@pytest.fixture
def captions(database):
    db = database
    db.connection.execute("""
        CREATE TABLE image_embeddings (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid REFERENCES user_profiles(id),
          video_hash text NOT NULL, segment_id text NOT NULL, start_time double precision NOT NULL,
          end_time double precision NOT NULL, speaker text, screenshot_url text NOT NULL,
          embedding vector(512) NOT NULL
        )
    """)
    db.migrate("sql/migrations/017_owner_scoped_vision_captions.sql")
    db.migrate("sql/migrations/017_owner_scoped_vision_captions.sql")
    return db


def _image(db, owner, name):
    return db.connection.execute("""
        INSERT INTO image_embeddings(user_id, video_hash, segment_id, start_time, end_time,
                                     screenshot_url, embedding)
        VALUES (%s, 'same-hash', %s, 1, 2, %s, %s::vector) RETURNING id
    """, (owner, name, f"{owner}/{name}.jpg", str(_vector(512)))).fetchone()[0]


def _store_caption(db, owner, image_id, text="swimming", model=BGE, sentences=None):
    if sentences is None:
        sentences = [dict(sentence=text, embedding=_vector())]
    return db.connection.execute(
        "SELECT store_image_caption(%s, 'same-hash', %s, %s, %s::vector, %s, %s)",
        (owner, image_id, text, str(_vector()), model, db.json(sentences)),
    ).fetchone()[0]


def test_caption_store_search_and_resume_are_owner_model_scoped(captions):
    db = captions
    alice, bob = db.owners
    alice_id, bob_id, old_id = _image(db, alice, "alice"), _image(db, bob, "bob"), _image(db, alice, "old")
    assert _store_caption(db, alice, alice_id)
    assert _store_caption(db, bob, bob_id)
    assert _store_caption(db, alice, old_id, model=MINILM)
    assert not _store_caption(db, alice, bob_id, text="stolen")
    assert db.connection.execute(
        "SELECT id FROM search_images_by_caption_sentences(%s, %s::vector, 'same-hash', %s, 6)",
        (alice, str(_vector()), BGE),
    ).fetchall() == [(alice_id,)]
    assert db.connection.execute(
        "SELECT id FROM caption_frames_to_process(%s, 'same-hash', %s, 1, false)", (alice, BGE),
    ).fetchall() == [(old_id,)]
    assert db.connection.execute(
        "SELECT count(*) FROM caption_frames_to_process(%s, 'same-hash', %s, 1, true)", (alice, BGE),
    ).fetchone()[0] == 1
    with pytest.raises(Exception, match="dimensions"):
        with db.connection.transaction():
            _store_caption(db, alice, alice_id, text="invalid", sentences=[dict(sentence="bad", embedding=[1.0])])
    assert db.connection.execute("SELECT caption FROM image_embeddings WHERE id=%s", (alice_id,)).fetchone()[0] == "swimming"
    assert db.connection.execute("SELECT sentence FROM image_caption_sentences WHERE image_embedding_id=%s", (alice_id,)).fetchall() == [("swimming",)]


def test_caption_rls_and_rpc_permissions_block_client_roles(captions):
    db = captions
    alice, bob = db.owners
    for owner, name in ((alice, "alice"), (bob, "bob")):
        _store_caption(db, owner, _image(db, owner, name))
    for name in ("caption_frames_to_process", "search_images_by_caption_sentences", "store_image_caption", "videos_missing_captions"):
        rows = db.connection.execute("""
            SELECT has_function_privilege(%s, p.oid, 'EXECUTE'), has_function_privilege(%s, p.oid, 'EXECUTE'),
                   has_function_privilege(%s, p.oid, 'EXECUTE')
            FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
            WHERE n.nspname=%s AND p.proname=%s
        """, (db.roles["anon"], db.roles["authenticated"], db.roles["service_role"], db.schema, name)).fetchall()
        assert rows == [(False, False, True)]
    db.connection.execute(db.sql.SQL("SET LOCAL ROLE {}").format(db.sql.Identifier(db.roles["authenticated"])))
    db.connection.execute("SELECT set_config('request.jwt.claim.sub', %s, true)", (str(alice),))
    assert db.connection.execute("SELECT DISTINCT user_id FROM image_caption_sentences").fetchall() == [(alice,)]
    with pytest.raises(Exception, match="permission denied"):
        with db.connection.transaction():
            db.connection.execute("DELETE FROM image_caption_sentences")


def test_clean_image_schema_bootstrap_supports_caption_and_clip_search(database):
    db = database
    db.migrate("sql/image_embeddings_schema.sql")
    alice = db.owners[0]
    image_id = _image(db, alice, "fresh")
    assert _store_caption(db, alice, image_id)
    assert db.connection.execute(
        "SELECT id FROM search_images_by_embedding(%s, %s::vector, 'same-hash', 5, NULL)",
        (alice, str(_vector(512))),
    ).fetchall() == [(image_id,)]
    assert db.connection.execute(
        "SELECT id FROM search_images_by_caption_sentences(%s, %s::vector, 'same-hash', %s, 6)",
        (alice, str(_vector()), BGE),
    ).fetchall() == [(image_id,)]


def _audio_events(db, owner, label, model=BGE):
    rows = [dict(segment_id=str(i), start_time=i, end_time=i + 1, speaker="Person",
                 description=f"{label}-{i}", embedding=_vector()) for i in range(2)]
    db.connection.execute("SELECT replace_audio_embedding_index(%s, 'same-hash', %s, %s)",
                          (owner, model, db.json(rows)))


def _search_audio(db, owner, model=BGE, video_hash="same-hash"):
    return {row[0] for row in db.connection.execute(
        "SELECT description FROM search_audio_events_by_embedding_v2(%s, %s::vector, %s, %s, 20)",
        (owner, str(_vector()), model, video_hash),
    ).fetchall()}


def test_audio_event_search_returns_only_the_callers_own_events(indexes):
    db = indexes
    alice, bob = db.owners
    _audio_events(db, alice, "alice")
    _audio_events(db, bob, "bob")

    assert _search_audio(db, alice) == {"alice-0", "alice-1"}
    assert _search_audio(db, bob) == {"bob-0", "bob-1"}
    assert _search_audio(db, alice, model=MINILM) == set()
    assert _search_audio(db, alice, video_hash="other-hash") == set()
    assert _search_audio(db, uuid.uuid4()) == set()


@pytest.fixture
def faces(database, tmp_path):
    """image_embeddings from the clean bootstrap, face presence in its owner-scoped shape (009),
    and match_faces_by_embedding as the newest migration defines it."""
    db = database
    db.migrate("sql/image_embeddings_schema.sql")
    db.connection.execute("""
        CREATE TABLE image_face_presence (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id uuid NOT NULL REFERENCES user_profiles(id),
          image_embedding_id uuid NOT NULL REFERENCES image_embeddings(id) ON DELETE CASCADE,
          video_hash text NOT NULL, start_time double precision NOT NULL,
          end_time double precision NOT NULL, face_embedding vector(512) NOT NULL
        )
    """)
    live = tmp_path / "match_faces_by_embedding.sql"
    live.write_text(live_function("match_faces_by_embedding"))
    db.migrate(str(live))
    return db


def _face(db, owner, image_id, axis=0):
    db.connection.execute("""
        INSERT INTO image_face_presence (user_id, image_embedding_id, video_hash, start_time, end_time,
                                         face_embedding)
        VALUES (%s, %s, 'same-hash', 1, 2, %s::vector)
    """, (owner, image_id, str(_vector(512, axis))))


def _match_faces(db, owner, axis=0, video_hash="same-hash"):
    return [row[0] for row in db.connection.execute(
        "SELECT image_embedding_id FROM match_faces_by_embedding(%s, %s, %s::vector, 0.5, 500)",
        (owner, video_hash, str(_vector(512, axis))),
    ).fetchall()]


def test_face_matching_returns_only_the_callers_own_frames(faces):
    db = faces
    alice, bob = db.owners
    alice_frame, bob_frame = _image(db, alice, "alice"), _image(db, bob, "bob")
    _face(db, alice, alice_frame)
    _face(db, bob, bob_frame)

    assert _match_faces(db, alice) == [alice_frame]
    assert _match_faces(db, bob) == [bob_frame]
    assert _match_faces(db, alice, axis=1) == []  # a different face, below the threshold
    assert _match_faces(db, alice, video_hash="other-hash") == []


def test_face_matching_with_the_largest_limit_returns_every_match_despite_the_hnsw_index(faces):
    """Person retrieval passes match_limit 2147483647 and pages the rows. With the production
    indexes in place, the function must not answer through HNSW, which stops at ef_search (200),
    under a custom or a generic plan. This shows the function can return every match on this
    table; what the planner picks with production statistics is checked in production (ADR 0007)."""
    db = faces
    alice, _ = db.owners
    db.connection.execute("""
        CREATE INDEX ON image_face_presence (user_id, video_hash);
        CREATE INDEX ON image_face_presence USING hnsw (face_embedding vector_cosine_ops)
    """)
    frame = _image(db, alice, "alice")
    rows = []
    for i in range(3100):
        vector = _vector(512, 0)
        vector[1 + i % 500] = 0.2 + (i % 7) * 0.01
        rows.append((alice, frame, "same-hash" if i < 1100 else "other-hash", float(i), float(i) + 1, str(vector)))
    with db.connection.cursor() as cursor:
        cursor.executemany("""
            INSERT INTO image_face_presence (user_id, image_embedding_id, video_hash, start_time, end_time,
                                             face_embedding)
            VALUES (%s, %s, %s, %s, %s, %s::vector)
        """, rows)
    db.connection.execute("ANALYZE image_face_presence")

    reference = str(_vector(512, 0))

    def matches():
        return [row[0] for row in db.connection.execute(
            "SELECT start_time FROM match_faces_by_embedding(%s, 'same-hash', %s::vector, 0.5, 2147483647)",
            (alice, reference),
        ).fetchall()]

    starts = matches()
    assert len(starts) == 1100
    assert max(starts) == 1099.0
    db.connection.execute("SET LOCAL plan_cache_mode = force_generic_plan")
    assert len(matches()) == 1100

    # Control: this data does expose the loss when the query is answered through HNSW.
    db.connection.execute("""
        SET LOCAL hnsw.ef_search = 200;
        SET LOCAL enable_seqscan = off;
        SET LOCAL enable_bitmapscan = off;
        SET LOCAL enable_sort = off
    """)
    through_hnsw = db.connection.execute("""
        SELECT count(*) FROM (
          SELECT 1 FROM image_face_presence
          WHERE user_id = %s AND video_hash = 'same-hash'
            AND 1 - (face_embedding <=> %s::vector) >= 0.5
          ORDER BY face_embedding <=> %s::vector
          LIMIT 2147483647
        ) AS hits
    """, (alice, reference, reference)).fetchone()[0]
    assert through_hnsw < 1100


@pytest.fixture
def coverage(captions):
    db = captions
    db.connection.execute("ALTER TABLE jobs ADD COLUMN status text, ADD COLUMN completed_at timestamptz")
    db.connection.execute("CREATE TABLE schema_migrations (version text PRIMARY KEY)")
    db.migrate("sql/migrations/026_caption_coverage.sql")
    db.migrate("sql/migrations/026_caption_coverage.sql")
    return db


def _frames(db, owner, times, video_hash="same-hash"):
    with db.connection.cursor() as cursor:
        cursor.executemany("""
            INSERT INTO image_embeddings(user_id, video_hash, segment_id, start_time, end_time,
                                         screenshot_url, embedding)
            VALUES (%s, %s, %s, %s, %s, %s, %s::vector)
        """, [(owner, video_hash, f"f{t}", t, t, f"{owner}/f{t}.jpg", str(_vector(512))) for t in times])


def _claim(db, owner, limit, video_hash="same-hash", include_existing=False):
    return [row[0] for row in db.connection.execute(
        "SELECT id FROM claim_caption_frames(%s, %s, %s, %s, %s, 3, 600)",
        (owner, video_hash, BGE, limit, include_existing),
    ).fetchall()]


def _times(db, ids):
    return sorted(row[0] for row in db.connection.execute(
        "SELECT start_time FROM image_embeddings WHERE id = ANY(%s)", (ids,)
    ).fetchall())


def test_claim_spreads_frames_over_the_whole_video_and_leases_them(coverage):
    db = coverage
    alice, bob = db.owners
    times = [round(i * 4709 / 1213, 2) for i in range(1214)]
    _frames(db, alice, times)
    _frames(db, bob, times[:10])

    first = _claim(db, alice, 300)
    assert len(first) == 300
    picked = _times(db, first)
    assert picked[0] <= 0.05 * 4709 and picked[-1] >= 0.95 * 4709
    assert max(b - a for a, b in zip(picked, picked[1:])) < 4 * 4709 / 300

    second = _claim(db, alice, 300)
    assert len(second) == 300 and not set(first) & set(second)
    assert db.connection.execute(
        "SELECT count(*) FROM image_embeddings WHERE user_id=%s AND caption_attempts = 1", (alice,)
    ).fetchone()[0] == 600
    assert db.connection.execute(
        "SELECT count(*) FROM image_embeddings WHERE user_id=%s AND caption_attempts > 0", (bob,)
    ).fetchone()[0] == 0


def test_claim_edge_limits_and_owner_scope(coverage):
    db = coverage
    alice, bob = db.owners
    _frames(db, alice, [1, 2, 3])
    assert _claim(db, alice, 0) == []
    assert _claim(db, bob, 10) == []
    assert len(_claim(db, alice, 10)) == 3
    assert _claim(db, alice, 10) == []


def test_claim_retries_after_the_lease_and_stops_after_max_attempts(coverage):
    db = coverage
    alice = db.owners[0]
    _frames(db, alice, [5])
    for _ in range(3):
        assert len(_claim(db, alice, 1)) == 1
        db.connection.execute("UPDATE image_embeddings SET caption_attempted_at = now() - interval '1 hour'")
    assert _claim(db, alice, 1) == []
    image_id = db.connection.execute("SELECT id FROM image_embeddings").fetchone()[0]
    assert _store_caption(db, alice, image_id)
    db.connection.execute("UPDATE image_embeddings SET caption_attempted_at = now() - interval '1 hour'")
    assert _claim(db, alice, 1, include_existing=True) == [image_id]


def _job(db, owner, video_hash, age, status="completed"):
    db.connection.execute(
        "INSERT INTO jobs (id, user_id, video_hash, status, completed_at) VALUES (%s, %s, %s, %s, now() - %s::interval)",
        (uuid.uuid4(), owner, video_hash, status, age),
    )


def _recent(db, hours=48):
    return db.connection.execute(
        "SELECT user_id, video_hash FROM videos_missing_captions_recent(%s, %s, 10, 3, 600)", (BGE, hours),
    ).fetchall()


def test_recent_discovery_is_owner_scoped_bounded_and_oldest_first(coverage):
    db = coverage
    alice, bob = db.owners
    for owner, video in ((alice, "shared"), (bob, "shared"), (alice, "new"), (alice, "old"), (bob, "failed")):
        _frames(db, owner, [1, 2], video_hash=video)
    _job(db, alice, "shared", "30 days")
    _job(db, bob, "shared", "1 hour")
    _job(db, alice, "new", "10 minutes")
    _job(db, alice, "old", "30 days")
    _job(db, bob, "failed", "1 hour", status="failed")

    assert _recent(db) == [(bob, "shared"), (alice, "new")]
    assert _recent(db, hours=100000) == _recent(db, hours=168)

    _claim(db, bob, 10, video_hash="shared")
    assert _recent(db) == [(alice, "new")]


def test_026_functions_are_service_role_only_and_rollback_removes_them(coverage):
    db = coverage
    for name in ("claim_caption_frames", "release_caption_frames", "videos_missing_captions_recent"):
        rows = db.connection.execute("""
            SELECT has_function_privilege(%s, p.oid, 'EXECUTE'), has_function_privilege(%s, p.oid, 'EXECUTE'),
                   has_function_privilege(%s, p.oid, 'EXECUTE')
            FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
            WHERE n.nspname=%s AND p.proname=%s
        """, (db.roles["anon"], db.roles["authenticated"], db.roles["service_role"], db.schema, name)).fetchall()
        assert rows == [(False, False, True)]
    assert db.connection.execute("SELECT version FROM schema_migrations").fetchall() == [("026",)]

    db.migrate("sql/migrations/026_caption_coverage_rollback.sql")
    assert db.connection.execute("""
        SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        WHERE n.nspname=%s AND p.proname IN ('claim_caption_frames', 'release_caption_frames', 'videos_missing_captions_recent')
    """, (db.schema,)).fetchone()[0] == 0
    assert db.connection.execute("""
        SELECT count(*) FROM information_schema.columns
        WHERE table_schema=%s AND table_name='image_embeddings'
          AND column_name IN ('caption_attempted_at', 'caption_attempts')
    """, (db.schema,)).fetchone()[0] == 0
    assert db.connection.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == 0


def test_release_hands_back_only_the_callers_untried_claims(coverage):
    db = coverage
    alice, bob = db.owners
    _frames(db, alice, [1, 2])
    claimed = _claim(db, alice, 10)
    assert len(claimed) == 2
    claimed_at = db.connection.execute(
        "SELECT DISTINCT caption_attempted_at FROM image_embeddings WHERE user_id=%s", (alice,)
    ).fetchall()
    assert len(claimed_at) == 1
    claimed_at = claimed_at[0][0]

    def release(owner, ids, at):
        return db.connection.execute(
            "SELECT release_caption_frames(%s, 'same-hash', %s, %s)", (owner, ids, at)
        ).fetchone()[0]

    assert release(bob, claimed, claimed_at) == 0
    assert release(alice, claimed[:1], claimed_at - datetime.timedelta(minutes=20)) == 0
    assert release(alice, claimed[:1], claimed_at) == 1
    assert _claim(db, alice, 10) == claimed[:1]
    assert db.connection.execute(
        "SELECT caption_attempts FROM image_embeddings WHERE id=%s", (claimed[0],)
    ).fetchone()[0] == 1
