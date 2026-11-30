-- Vision captions for the whole video, filled in without double billing.
--
-- 017's caption_frames_to_process hands out frames ORDER BY start_time, so a
-- capped run captions only the start of a long video (300 of 1,214 frames
-- covered 0:00-17:41 of a 78-minute film). This migration adds:
--
--   * claim_caption_frames: picks frames spread evenly across the video's time
--     range and claims them in the same statement (FOR UPDATE SKIP LOCKED plus
--     a lease), so overlapping callers (the worker, a cron run, a manual
--     backfill) never pay for the same frame twice. release_caption_frames
--     hands back claimed frames a caller never sent to the API.
--   * caption_attempts / caption_attempted_at: a frame is tried at most
--     max_attempts times, so a frame the model refuses (or an API error) is not
--     re-billed on every background run.
--   * videos_missing_captions_recent: background fill-in discovery limited to
--     videos whose own owner's job completed recently, oldest first, so a cron
--     never walks the historical backlog and new uploads can't starve older ones.
--
-- Additive and backward compatible: caption_frames_to_process and
-- videos_missing_captions from 017 are unchanged, and the new columns have
-- defaults, so the code on main keeps working against this schema.

BEGIN;

ALTER TABLE public.image_embeddings
  ADD COLUMN IF NOT EXISTS caption_attempted_at TIMESTAMPTZ;
ALTER TABLE public.image_embeddings
  ADD COLUMN IF NOT EXISTS caption_attempts SMALLINT NOT NULL DEFAULT 0;

CREATE OR REPLACE FUNCTION public.claim_caption_frames(
  p_user_id UUID, target_video_hash TEXT, target_embedding_model TEXT,
  batch_limit INTEGER DEFAULT 120, include_existing BOOLEAN DEFAULT false,
  max_attempts INTEGER DEFAULT 3, lease_seconds INTEGER DEFAULT 600
)
RETURNS TABLE (id UUID, segment_id TEXT, screenshot_url TEXT, caption TEXT, claimed_at TIMESTAMPTZ)
LANGUAGE sql VOLATILE SET search_path = public AS $$
  WITH settings AS (
    SELECT LEAST(GREATEST(COALESCE(batch_limit, 0), 0), 1000) AS lim,
           LEAST(GREATEST(COALESCE(max_attempts, 3), 1), 10) AS attempts,
           make_interval(secs => LEAST(GREATEST(COALESCE(lease_seconds, 600), 60), 3600)) AS lease
  ),
  candidates AS (
    SELECT ie.id, ie.start_time
    FROM image_embeddings ie, settings s
    WHERE p_user_id IS NOT NULL AND s.lim > 0
      AND ie.user_id = p_user_id AND ie.video_hash = target_video_hash
      AND (include_existing OR ie.caption IS NULL OR ie.caption_embedding IS NULL
           OR ie.caption_embedding_model IS DISTINCT FROM target_embedding_model)
      AND (include_existing OR ie.caption_attempts < s.attempts)
      AND (ie.caption_attempted_at IS NULL OR ie.caption_attempted_at < now() - s.lease)
    FOR UPDATE OF ie SKIP LOCKED
  ),
  ranked AS (
    SELECT c.id, c.start_time,
           count(*) OVER () AS n,
           min(c.start_time) OVER () AS t0,
           max(c.start_time) OVER () AS t1
    FROM candidates c
  ),
  -- Buckets are equal slices of time, not of frame count, so dialogue-heavy
  -- stretches (more segment screenshots) don't take most of the budget.
  bucketed AS (
    SELECT r.id, r.start_time, r.n,
           CASE WHEN r.t1 > r.t0
             THEN LEAST(floor((r.start_time - r.t0) / (r.t1 - r.t0) * s.lim)::INTEGER, s.lim - 1)
             ELSE 0
           END AS bucket
    FROM ranked r, settings s
  ),
  picked AS (
    SELECT b.id FROM bucketed b, settings s WHERE b.n <= s.lim
    UNION ALL
    (SELECT DISTINCT ON (b.bucket) b.id
     FROM bucketed b, settings s WHERE b.n > s.lim
     ORDER BY b.bucket, b.start_time, b.id)
  )
  UPDATE image_embeddings AS ie
  SET caption_attempted_at = now(),
      caption_attempts = LEAST(ie.caption_attempts + 1, 32767)
  FROM picked
  WHERE ie.id = picked.id AND ie.user_id = p_user_id AND ie.video_hash = target_video_hash
  RETURNING ie.id, ie.segment_id, ie.screenshot_url, ie.caption, ie.caption_attempted_at;
$$;

-- Hands back frames a caller claimed but never sent to the vision API (it hit
-- its deadline or was cancelled first), so they keep their attempt and can be
-- claimed again right away. p_claimed_at is the claimed_at its claim returned:
-- a frame re-claimed by someone else after the lease ran out is left alone.
CREATE OR REPLACE FUNCTION public.release_caption_frames(
  p_user_id UUID, target_video_hash TEXT, image_ids UUID[], p_claimed_at TIMESTAMPTZ
)
RETURNS INTEGER
LANGUAGE sql VOLATILE SET search_path = public AS $$
  WITH released AS (
    UPDATE image_embeddings AS ie
    SET caption_attempts = GREATEST(ie.caption_attempts - 1, 0),
        caption_attempted_at = NULL
    WHERE ie.user_id = p_user_id AND ie.video_hash = target_video_hash
      AND ie.id = ANY(COALESCE(image_ids, '{}'::UUID[]))
      AND ie.caption_attempted_at = p_claimed_at
    RETURNING 1
  )
  SELECT count(*)::INTEGER FROM released;
$$;

CREATE OR REPLACE FUNCTION public.videos_missing_captions_recent(
  target_embedding_model TEXT, max_age_hours INTEGER DEFAULT 48,
  batch_limit INTEGER DEFAULT 3, max_attempts INTEGER DEFAULT 3,
  lease_seconds INTEGER DEFAULT 600
)
RETURNS TABLE (user_id UUID, video_hash TEXT)
LANGUAGE sql STABLE SET search_path = public AS $$
  SELECT j.user_id, j.video_hash
  FROM jobs j
  WHERE j.status = 'completed'
    AND j.user_id IS NOT NULL
    AND j.video_hash IS NOT NULL
    AND j.completed_at > now() - make_interval(hours => LEAST(GREATEST(COALESCE(max_age_hours, 48), 1), 168))
    AND EXISTS (
      SELECT 1 FROM image_embeddings ie
      WHERE ie.user_id = j.user_id AND ie.video_hash = j.video_hash
        AND (ie.caption IS NULL OR ie.caption_embedding IS NULL
             OR ie.caption_embedding_model IS DISTINCT FROM target_embedding_model)
        AND ie.caption_attempts < LEAST(GREATEST(COALESCE(max_attempts, 3), 1), 10)
        AND (ie.caption_attempted_at IS NULL OR ie.caption_attempted_at
             < now() - make_interval(secs => LEAST(GREATEST(COALESCE(lease_seconds, 600), 60), 3600)))
    )
  GROUP BY j.user_id, j.video_hash
  ORDER BY max(j.completed_at), j.user_id, j.video_hash
  LIMIT LEAST(GREATEST(COALESCE(batch_limit, 0), 0), 10);
$$;

REVOKE ALL ON FUNCTION public.claim_caption_frames(UUID, TEXT, TEXT, INTEGER, BOOLEAN, INTEGER, INTEGER) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.videos_missing_captions_recent(TEXT, INTEGER, INTEGER, INTEGER, INTEGER) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.release_caption_frames(UUID, TEXT, UUID[], TIMESTAMPTZ) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.claim_caption_frames(UUID, TEXT, TEXT, INTEGER, BOOLEAN, INTEGER, INTEGER) TO service_role;
GRANT EXECUTE ON FUNCTION public.videos_missing_captions_recent(TEXT, INTEGER, INTEGER, INTEGER, INTEGER) TO service_role;
GRANT EXECUTE ON FUNCTION public.release_caption_frames(UUID, TEXT, UUID[], TIMESTAMPTZ) TO service_role;

INSERT INTO public.schema_migrations (version) VALUES ('026') ON CONFLICT (version) DO NOTHING;
COMMIT;
