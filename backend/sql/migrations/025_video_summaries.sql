-- Per-video summary tree for chat (scene -> act -> episode), one row per
-- (user_id, video_hash). The API builds it in bounded steps: each step takes a
-- short lease (claim_token), saves the partial tree and releases the lease, so
-- a dropped request loses at most one step and a second tab never spends the
-- user's provider key twice.
--
-- Access:
--   * Reads run with the user's own JWT (anon key + access token), so RLS
--     enforces auth.uid() = user_id even if the backend passes the wrong id.
--     authenticated may SELECT only the non-internal columns (not the raw
--     provider error, the lease token or the key version); anon gets nothing.
--   * Writes go through the SECURITY DEFINER functions below (service_role
--     only), each fenced by the lease token and status = 'generating'.
--
-- Spend limits (claim_video_summary), so a broken video can't drain a key:
--   * at most 50 step leases in a row without a saved step (timeouts and
--     crashes count; a saved step resets the count), then the attempt fails
--     with error_code 'step_limit';
--   * at most 3 failed attempts per source fingerprint;
--   * a 1 hour cooldown after a failure, 24 hours after llm_provider_quota,
--     and no retry after llm_config until the provider, model or key changes;
--   * changing provider, model or key (p_key_version) lifts the cooldowns
--     and resets attempt_count; a changed fingerprint (re-transcription,
--     edited text, renamed speaker) starts over with an empty tree.
-- A free generating lease resumes the partial tree even when the model
-- changed: scenes from two models in one tree are acceptable.
--
-- A summary row requires a job of the same user for the video; the claim
-- takes the same per-user lock as delete_job_permanent_secure, so a claim
-- can't recreate a summary for a video being deleted.
--
-- delete_job_permanent_secure is replaced with 020's body plus one DELETE for
-- this table, so deleting the last job for a file removes its summary too.
--
-- Backward compatible: no code on main reads this table.
-- Rollback: 025_video_summaries_rollback.sql
BEGIN;

CREATE TABLE IF NOT EXISTS video_summaries (
  user_id UUID NOT NULL REFERENCES user_profiles(id) ON DELETE CASCADE,
  video_hash TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'generating'
    CHECK (status IN ('generating', 'ready', 'failed')),
  source_fingerprint TEXT NOT NULL,
  provider TEXT,
  model TEXT,
  key_version TEXT,
  claim_token UUID,
  claimed_at TIMESTAMPTZ,
  step_claims INTEGER NOT NULL DEFAULT 0,
  attempt_count INTEGER NOT NULL DEFAULT 0,
  error_code TEXT,
  error TEXT,
  summary JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (user_id, video_hash)
);

REVOKE ALL ON TABLE video_summaries FROM PUBLIC, anon, authenticated;
GRANT SELECT (
  user_id, video_hash, status, source_fingerprint, provider, model,
  attempt_count, error_code, summary, created_at, updated_at
) ON TABLE video_summaries TO authenticated;
GRANT ALL ON TABLE video_summaries TO service_role;

ALTER TABLE video_summaries ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS video_summaries_select_own ON video_summaries;
CREATE POLICY video_summaries_select_own ON video_summaries
  FOR SELECT TO authenticated
  USING ((SELECT auth.uid()) = user_id);

CREATE OR REPLACE FUNCTION claim_video_summary(
  p_user_id UUID,
  p_video_hash TEXT,
  p_fingerprint TEXT,
  p_provider TEXT,
  p_model TEXT,
  p_key_version TEXT
) RETURNS TABLE(
  claim_token UUID,
  status TEXT,
  summary JSONB
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
#variable_conflict use_column
DECLARE
  v_row video_summaries%ROWTYPE;
  v_lease_free BOOLEAN;
  v_config_changed BOOLEAN;
  v_token UUID := gen_random_uuid();
BEGIN
  IF p_user_id IS NULL OR p_video_hash IS NULL OR p_video_hash = ''
     OR p_fingerprint IS NULL OR p_fingerprint = '' THEN
    RAISE EXCEPTION USING ERRCODE = '22023', MESSAGE = 'invalid video summary identity';
  END IF;

  -- Same lock as delete_job_permanent_secure: a delete and a claim serialize.
  PERFORM pg_advisory_xact_lock(hashtextextended(p_user_id::text, 0));
  IF NOT EXISTS (
    SELECT 1 FROM jobs j WHERE j.user_id = p_user_id AND j.video_hash = p_video_hash
  ) THEN
    RETURN QUERY SELECT NULL::UUID, NULL::TEXT, NULL::jsonb;
    RETURN;
  END IF;

  INSERT INTO video_summaries AS s (
    user_id, video_hash, status, source_fingerprint, provider, model,
    key_version, claim_token, claimed_at, step_claims
  ) VALUES (
    p_user_id, p_video_hash, 'generating', p_fingerprint, p_provider, p_model,
    p_key_version, v_token, now(), 1
  )
  ON CONFLICT (user_id, video_hash) DO NOTHING;
  IF FOUND THEN
    RETURN QUERY SELECT v_token, 'generating'::TEXT, '{}'::jsonb;
    RETURN;
  END IF;

  SELECT * INTO v_row FROM video_summaries AS s
  WHERE s.user_id = p_user_id AND s.video_hash = p_video_hash
  FOR UPDATE;
  IF NOT FOUND THEN
    RETURN QUERY SELECT NULL::UUID, NULL::TEXT, NULL::jsonb;
    RETURN;
  END IF;

  v_lease_free := v_row.claim_token IS NULL
    OR v_row.claimed_at IS NULL
    OR v_row.claimed_at < now() - interval '90 seconds';
  v_config_changed := v_row.provider IS DISTINCT FROM p_provider
    OR v_row.model IS DISTINCT FROM p_model
    OR v_row.key_version IS DISTINCT FROM p_key_version;

  IF NOT v_lease_free THEN
    RETURN QUERY SELECT NULL::UUID, v_row.status, v_row.summary;
    RETURN;
  END IF;

  IF v_row.source_fingerprint <> p_fingerprint THEN
    UPDATE video_summaries AS s
    SET status = 'generating', source_fingerprint = p_fingerprint,
        provider = p_provider, model = p_model, key_version = p_key_version,
        claim_token = v_token, claimed_at = now(), step_claims = 1,
        attempt_count = 0, error_code = NULL, error = NULL,
        summary = '{}'::jsonb, updated_at = now()
    WHERE s.user_id = p_user_id AND s.video_hash = p_video_hash;
    RETURN QUERY SELECT v_token, 'generating'::TEXT, '{}'::jsonb;
    RETURN;
  END IF;

  IF v_row.status = 'ready' THEN
    RETURN QUERY SELECT NULL::UUID, v_row.status, v_row.summary;
    RETURN;
  END IF;

  IF v_row.status = 'failed' AND NOT v_config_changed AND (
       v_row.attempt_count >= 3
       OR v_row.error_code = 'llm_config'
       OR (v_row.error_code = 'llm_provider_quota' AND v_row.updated_at > now() - interval '24 hours')
       OR v_row.updated_at > now() - interval '1 hour'
     ) THEN
    RETURN QUERY SELECT NULL::UUID, v_row.status, v_row.summary;
    RETURN;
  END IF;

  -- Timed-out and crashed steps release (or lose) their lease without failing
  -- or saving, so the count of leases since the last saved step bounds them.
  IF v_row.status = 'generating' AND v_row.step_claims >= 50 THEN
    UPDATE video_summaries AS s
    SET status = 'failed', error_code = 'step_limit',
        error = 'too many step leases without finishing',
        attempt_count = s.attempt_count + 1, step_claims = 0,
        claim_token = NULL, claimed_at = NULL, updated_at = now()
    WHERE s.user_id = p_user_id AND s.video_hash = p_video_hash;
    RETURN QUERY SELECT NULL::UUID, 'failed'::TEXT, v_row.summary;
    RETURN;
  END IF;

  -- A free generating lease, or a failed row allowed to retry: resume from the
  -- partial tree with a fresh token, so the previous holder's writes no-op.
  UPDATE video_summaries AS s
  SET status = 'generating', provider = p_provider, model = p_model,
      key_version = p_key_version,
      claim_token = v_token, claimed_at = now(),
      step_claims = CASE WHEN v_row.status = 'failed' THEN 1 ELSE s.step_claims + 1 END,
      attempt_count = CASE WHEN v_config_changed THEN 0 ELSE s.attempt_count END,
      error_code = NULL, error = NULL, updated_at = now()
  WHERE s.user_id = p_user_id AND s.video_hash = p_video_hash;
  RETURN QUERY SELECT v_token, 'generating'::TEXT, v_row.summary;
END;
$$;

-- Saves one step's partial tree and releases the lease; p_done marks it ready.
-- Returns FALSE when the lease was taken over (the write is dropped).
CREATE OR REPLACE FUNCTION save_video_summary_step(
  p_user_id UUID,
  p_video_hash TEXT,
  p_claim_token UUID,
  p_summary JSONB,
  p_done BOOLEAN
) RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
  IF p_claim_token IS NULL OR p_summary IS NULL THEN
    RETURN FALSE;
  END IF;
  UPDATE video_summaries AS s
  SET summary = p_summary,
      status = CASE WHEN p_done THEN 'ready' ELSE 'generating' END,
      claim_token = NULL, claimed_at = NULL, step_claims = 0, updated_at = now()
  WHERE s.user_id = p_user_id AND s.video_hash = p_video_hash
    AND s.claim_token = p_claim_token AND s.status = 'generating';
  RETURN FOUND;
END;
$$;

-- Releases the lease without progress (cancelled or timed-out request).
CREATE OR REPLACE FUNCTION release_video_summary(
  p_user_id UUID,
  p_video_hash TEXT,
  p_claim_token UUID
) RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
  IF p_claim_token IS NULL THEN
    RETURN FALSE;
  END IF;
  UPDATE video_summaries AS s
  SET claim_token = NULL, claimed_at = NULL, updated_at = now()
  WHERE s.user_id = p_user_id AND s.video_hash = p_video_hash
    AND s.claim_token = p_claim_token AND s.status = 'generating';
  RETURN FOUND;
END;
$$;

-- Records a failed step. The partial tree is kept so a retry resumes.
CREATE OR REPLACE FUNCTION fail_video_summary(
  p_user_id UUID,
  p_video_hash TEXT,
  p_claim_token UUID,
  p_error_code TEXT,
  p_error TEXT
) RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
  IF p_claim_token IS NULL THEN
    RETURN FALSE;
  END IF;
  UPDATE video_summaries AS s
  SET status = 'failed', attempt_count = s.attempt_count + 1,
      error_code = p_error_code, error = left(p_error, 500),
      claim_token = NULL, claimed_at = NULL, updated_at = now()
  WHERE s.user_id = p_user_id AND s.video_hash = p_video_hash
    AND s.claim_token = p_claim_token AND s.status = 'generating';
  RETURN FOUND;
END;
$$;

REVOKE ALL ON FUNCTION claim_video_summary(UUID, TEXT, TEXT, TEXT, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION claim_video_summary(UUID, TEXT, TEXT, TEXT, TEXT, TEXT) TO service_role;
REVOKE ALL ON FUNCTION save_video_summary_step(UUID, TEXT, UUID, JSONB, BOOLEAN) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION save_video_summary_step(UUID, TEXT, UUID, JSONB, BOOLEAN) TO service_role;
REVOKE ALL ON FUNCTION release_video_summary(UUID, TEXT, UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION release_video_summary(UUID, TEXT, UUID) TO service_role;
REVOKE ALL ON FUNCTION fail_video_summary(UUID, TEXT, UUID, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fail_video_summary(UUID, TEXT, UUID, TEXT, TEXT) TO service_role;

-- 020's delete_job_permanent_secure plus the video_summaries DELETE.
CREATE OR REPLACE FUNCTION delete_job_permanent_secure(
  p_job_id UUID,
  p_user_id UUID
) RETURNS TABLE(
  deleted BOOLEAN,
  outbox_id UUID,
  media_key TEXT,
  error_code TEXT,
  screenshots_outbox_id UUID
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_job jobs%ROWTYPE;
  v_reference_count INTEGER := 0;
  v_all_target BOOLEAN := FALSE;
  v_owner_scoped BOOLEAN := FALSE;
  v_outbox_id UUID;
  v_screenshots_outbox_id UUID;
BEGIN
  IF p_job_id IS NULL OR p_user_id IS NULL THEN
    RAISE EXCEPTION USING ERRCODE = '22023', MESSAGE = 'invalid deletion identity';
  END IF;

  PERFORM pg_advisory_xact_lock(hashtextextended(p_user_id::text, 0));
  SELECT * INTO v_job
  FROM jobs
  WHERE id = p_job_id AND user_id = p_user_id
  FOR UPDATE;
  IF NOT FOUND THEN
    RETURN QUERY SELECT FALSE, NULL::UUID, NULL::TEXT, 'job_not_found'::TEXT, NULL::UUID;
    RETURN;
  END IF;

  IF v_job.status NOT IN ('completed', 'failed', 'cancelled') THEN
    RETURN QUERY SELECT
      FALSE, NULL::UUID, v_job.gcs_path, 'job_not_terminal'::TEXT, NULL::UUID;
    RETURN;
  END IF;

  IF v_job.gcs_path IS NOT NULL THEN
    PERFORM pg_advisory_xact_lock(
      hashtextextended('media-key:' || v_job.gcs_path, 0)
    );
    SELECT count(*), bool_and(id = p_job_id AND user_id = p_user_id)
      INTO v_reference_count, v_all_target
    FROM jobs
    WHERE gcs_path = v_job.gcs_path;

    v_owner_scoped := (
      v_job.gcs_path LIKE ('uploads/' || p_user_id::text || '/%')
      OR v_job.gcs_path LIKE ('processed/' || p_user_id::text || '/%')
    ) AND v_job.gcs_path !~ '(^|/)\.\.(/|$)'
      AND position(E'\\' in v_job.gcs_path) = 0;

    IF v_reference_count = 1 AND v_all_target AND v_owner_scoped THEN
      INSERT INTO media_delete_outbox (source_job_id, user_id, media_key)
      VALUES (p_job_id, p_user_id, v_job.gcs_path)
      ON CONFLICT ON CONSTRAINT media_delete_outbox_media_key_key DO NOTHING
      RETURNING id INTO v_outbox_id;
    END IF;
  END IF;

  -- The hash check keeps the screenshot prefix a single path segment.
  IF v_job.video_hash ~ '^[A-Za-z0-9]+$' AND NOT EXISTS (
    SELECT 1 FROM jobs
    WHERE user_id = p_user_id
      AND video_hash = v_job.video_hash
      AND id <> p_job_id
  ) THEN
    DELETE FROM pipeline_cache
      WHERE user_id = p_user_id AND video_hash = v_job.video_hash;
    DELETE FROM transcript_embeddings
      WHERE user_id = p_user_id AND video_hash = v_job.video_hash;
    DELETE FROM transcript_embeddings_v2
      WHERE user_id = p_user_id AND video_hash = v_job.video_hash;
    DELETE FROM audio_event_embeddings
      WHERE user_id = p_user_id AND video_hash = v_job.video_hash;
    DELETE FROM audio_event_embeddings_v2
      WHERE user_id = p_user_id AND video_hash = v_job.video_hash;
    -- Cascades to image_caption_sentences and image_face_presence.
    DELETE FROM image_embeddings
      WHERE user_id = p_user_id AND video_hash = v_job.video_hash;
    DELETE FROM face_tags
      WHERE user_id = p_user_id AND video_hash = v_job.video_hash;
    DELETE FROM video_summaries
      WHERE user_id = p_user_id AND video_hash = v_job.video_hash;

    -- A completed row for this prefix is from an earlier delete of the same
    -- file; reopen it so the new screenshots are removed too.
    INSERT INTO media_delete_outbox (source_job_id, user_id, media_key)
    VALUES (
      p_job_id,
      p_user_id,
      'screenshots/' || p_user_id::text || '/' || v_job.video_hash || '/'
    )
    ON CONFLICT ON CONSTRAINT media_delete_outbox_media_key_key DO UPDATE
      SET status = 'pending',
          source_job_id = EXCLUDED.source_job_id,
          attempt_count = 0,
          last_error = NULL,
          claimed_at = NULL,
          completed_at = NULL,
          available_at = now(),
          updated_at = now()
      WHERE media_delete_outbox.status = 'completed'
    RETURNING id INTO v_screenshots_outbox_id;
  END IF;

  IF COALESCE(v_job.quota_reserved_seconds, 0) > 0 THEN
    IF v_job.quota_reservation_period IS NULL THEN
      RAISE EXCEPTION 'job quota reservation is missing its period';
    END IF;
    UPDATE user_usage_monthly
    SET reserved_transcription_seconds = GREATEST(
          reserved_transcription_seconds - v_job.quota_reserved_seconds, 0
        ),
        updated_at = now()
    WHERE user_id = p_user_id
      AND period_start = v_job.quota_reservation_period;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'job quota ledger row is missing';
    END IF;
  END IF;

  DELETE FROM jobs WHERE id = p_job_id AND user_id = p_user_id;
  RETURN QUERY SELECT TRUE, v_outbox_id, v_job.gcs_path, NULL::TEXT, v_screenshots_outbox_id;
END;
$$;

REVOKE ALL ON FUNCTION delete_job_permanent_secure(UUID, UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION delete_job_permanent_secure(UUID, UUID) TO service_role;

INSERT INTO public.schema_migrations (version) VALUES ('025') ON CONFLICT (version) DO NOTHING;

COMMIT;
