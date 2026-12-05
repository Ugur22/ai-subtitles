-- Vision calls that chat makes on the owner's key, and the budgets that bound them
-- (ADR 0004, narrowed by ADR 0006).
--
-- Chat makes two kinds of vision call per turn:
--   * check:   a yes/no question about one frame ("does it show <the question>?").
--              The answer is used for that turn only and not stored.
--   * caption: a neutral caption of an uncaptioned frame, stored and reused like an
--              ingest caption.
-- Both are paid with the user's saved key, so both are counted here and claimed
-- through one function per turn:
--   * at most 4 calls per turn, checks first and captions from what is left;
--   * at most 300 calls per user in any rolling 24 hours, both kinds;
--   * at most 200 chat captions per video, separate from the ingest cap (026).
-- The function clamps every limit to those maxima, so a caller can lower them but
-- never raise them.
--
-- caption_origin marks the frames chat claimed for a caption, so the ingest and
-- backfill count of captioned frames (CAPTION_MAX_FRAMES) can leave them out.
--
-- Additive and backward compatible: a new table, a new column with a default and a
-- new function. The code on main never reads any of them.

BEGIN;

ALTER TABLE public.image_embeddings
  ADD COLUMN IF NOT EXISTS caption_origin TEXT NOT NULL DEFAULT 'ingest';
-- Added only when missing, so applying twice doesn't rescan the table under a lock.
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'image_embeddings_caption_origin_check'
      AND conrelid = 'public.image_embeddings'::regclass
  ) THEN
    ALTER TABLE public.image_embeddings
      ADD CONSTRAINT image_embeddings_caption_origin_check CHECK (caption_origin IN ('ingest', 'chat'));
  END IF;
END;
$$;

-- Append-only: the claim function inserts, and no role may update or delete (rows go
-- only when the user's profile is deleted, by cascade). No foreign key to the frame, so
-- deleting a video does not hand its spent calls back.
CREATE TABLE IF NOT EXISTS public.chat_vision_usage (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES public.user_profiles(id) ON DELETE CASCADE,
  video_hash TEXT NOT NULL,
  image_embedding_id UUID NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('check', 'caption')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_chat_vision_usage_user_time
  ON public.chat_vision_usage (user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_chat_vision_usage_user_video_kind
  ON public.chat_vision_usage (user_id, video_hash, kind);

ALTER TABLE public.chat_vision_usage ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS chat_vision_usage_service_all ON public.chat_vision_usage;
CREATE POLICY chat_vision_usage_service_all ON public.chat_vision_usage
  FOR ALL TO service_role USING (true) WITH CHECK (true);
REVOKE ALL ON public.chat_vision_usage FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT ON public.chat_vision_usage TO service_role;

-- Claims one chat turn's vision calls. check_ids and caption_ids are the caller's
-- frames in priority order; the result keeps that order within each kind, checks
-- first. A caption claim also takes the frame's caption lease and spends one of its
-- attempts, as claim_caption_frames does, so ingest and backfill never caption the
-- same frame at the same time; release_chat_caption_frames hands back a frame that
-- was never sent. Frames of another owner or video, or without a screenshot, are ignored.
CREATE OR REPLACE FUNCTION public.claim_chat_vision_calls(
  p_user_id UUID,
  target_video_hash TEXT,
  target_embedding_model TEXT,
  check_ids UUID[],
  caption_ids UUID[],
  turn_limit INTEGER DEFAULT 4,
  video_caption_limit INTEGER DEFAULT 200,
  user_daily_limit INTEGER DEFAULT 300,
  max_attempts INTEGER DEFAULT 3,
  lease_seconds INTEGER DEFAULT 600
)
RETURNS TABLE (image_id UUID, call_kind TEXT, frame_url TEXT, frame_claimed_at TIMESTAMPTZ)
LANGUAGE plpgsql VOLATILE SET search_path = public AS $$
DECLARE
  turn_cap INTEGER := LEAST(GREATEST(COALESCE(turn_limit, 0), 0), 4);
  video_cap INTEGER := LEAST(GREATEST(COALESCE(video_caption_limit, 0), 0), 200);
  daily_cap INTEGER := LEAST(GREATEST(COALESCE(user_daily_limit, 0), 0), 300);
  attempt_cap INTEGER := LEAST(GREATEST(COALESCE(max_attempts, 3), 1), 10);
  lease INTERVAL := make_interval(secs => LEAST(GREATEST(COALESCE(lease_seconds, 600), 60), 3600));
  used_today INTEGER;
  used_video INTEGER;
  checks_granted INTEGER := 0;
  caption_slots INTEGER;
BEGIN
  IF p_user_id IS NULL OR target_video_hash IS NULL OR turn_cap = 0 THEN
    RETURN;
  END IF;
  -- One user's claims run one at a time, so two turns can't both see the same budget left.
  PERFORM pg_advisory_xact_lock(hashtextextended('chat_vision_usage:' || p_user_id::TEXT, 0));

  SELECT count(*) INTO used_today FROM chat_vision_usage AS u
  WHERE u.user_id = p_user_id AND u.created_at > now() - INTERVAL '24 hours';
  SELECT count(*) INTO used_video FROM chat_vision_usage AS u
  WHERE u.user_id = p_user_id AND u.video_hash = target_video_hash AND u.kind = 'caption';

  IF LEAST(turn_cap, daily_cap - used_today) > 0 THEN
    RETURN QUERY
    WITH requested AS (
      SELECT DISTINCT ON (r.rid) r.rid, r.ord
      FROM unnest(COALESCE(check_ids, '{}'::UUID[])) WITH ORDINALITY AS r(rid, ord)
      WHERE r.rid IS NOT NULL
      ORDER BY r.rid, r.ord
    ),
    granted AS (
      SELECT ie.id, ie.screenshot_url, q.ord
      FROM requested AS q
      JOIN image_embeddings AS ie ON ie.id = q.rid
      WHERE ie.user_id = p_user_id AND ie.video_hash = target_video_hash
        AND ie.screenshot_url IS NOT NULL
      ORDER BY q.ord
      LIMIT LEAST(turn_cap, daily_cap - used_today)
    ),
    logged AS (
      INSERT INTO chat_vision_usage (user_id, video_hash, image_embedding_id, kind)
      SELECT p_user_id, target_video_hash, g.id, 'check' FROM granted AS g
      RETURNING 1
    )
    SELECT g.id, 'check'::TEXT, g.screenshot_url, NULL::TIMESTAMPTZ FROM granted AS g ORDER BY g.ord;
    GET DIAGNOSTICS checks_granted = ROW_COUNT;
  END IF;

  caption_slots := LEAST(turn_cap - checks_granted, daily_cap - used_today - checks_granted, video_cap - used_video);
  IF caption_slots > 0 THEN
    RETURN QUERY
    WITH requested AS (
      SELECT DISTINCT ON (r.rid) r.rid, r.ord
      FROM unnest(COALESCE(caption_ids, '{}'::UUID[])) WITH ORDINALITY AS r(rid, ord)
      WHERE r.rid IS NOT NULL
      ORDER BY r.rid, r.ord
    ),
    picked AS (
      SELECT ie.id, q.ord
      FROM requested AS q
      JOIN image_embeddings AS ie ON ie.id = q.rid
      WHERE ie.user_id = p_user_id AND ie.video_hash = target_video_hash
        AND ie.screenshot_url IS NOT NULL
        AND (ie.caption IS NULL OR ie.caption_embedding IS NULL
             OR ie.caption_embedding_model IS DISTINCT FROM target_embedding_model)
        AND ie.caption_attempts < attempt_cap
        AND (ie.caption_attempted_at IS NULL OR ie.caption_attempted_at < now() - lease)
      ORDER BY q.ord
      LIMIT caption_slots
      FOR UPDATE OF ie SKIP LOCKED
    ),
    claimed AS (
      UPDATE image_embeddings AS ie
      SET caption_attempted_at = now(),
          caption_attempts = LEAST(ie.caption_attempts + 1, 32767),
          caption_origin = CASE WHEN ie.caption IS NULL THEN 'chat' ELSE ie.caption_origin END
      FROM picked AS p
      WHERE ie.id = p.id AND ie.user_id = p_user_id AND ie.video_hash = target_video_hash
        AND ie.caption_attempts < attempt_cap
        AND (ie.caption_attempted_at IS NULL OR ie.caption_attempted_at < now() - lease)
      RETURNING ie.id, ie.screenshot_url, ie.caption_attempted_at, p.ord
    ),
    logged AS (
      INSERT INTO chat_vision_usage (user_id, video_hash, image_embedding_id, kind)
      SELECT p_user_id, target_video_hash, c.id, 'caption' FROM claimed AS c
      RETURNING 1
    )
    SELECT c.id, 'caption'::TEXT, c.screenshot_url, c.caption_attempted_at FROM claimed AS c ORDER BY c.ord;
  END IF;
END;
$$;

-- Hands back caption frames chat claimed but never sent to the vision API, as
-- release_caption_frames (026) does, and marks them 'ingest' again while they still
-- have no caption, so ingest's cap counts them when it captions them later. The
-- usage row stays: the budget side stays cautious.
CREATE OR REPLACE FUNCTION public.release_chat_caption_frames(
  p_user_id UUID,
  target_video_hash TEXT,
  image_ids UUID[],
  p_claimed_at TIMESTAMPTZ
)
RETURNS INTEGER
LANGUAGE sql VOLATILE SET search_path = public AS $$
  WITH released AS (
    UPDATE image_embeddings AS ie
    SET caption_attempts = GREATEST(ie.caption_attempts - 1, 0),
        caption_attempted_at = NULL,
        caption_origin = CASE WHEN ie.caption IS NULL THEN 'ingest' ELSE ie.caption_origin END
    WHERE p_user_id IS NOT NULL
      AND ie.user_id = p_user_id AND ie.video_hash = target_video_hash
      AND ie.id = ANY(COALESCE(image_ids, '{}'::UUID[]))
      AND ie.caption_attempted_at = p_claimed_at
    RETURNING 1
  )
  SELECT count(*)::INTEGER FROM released;
$$;

REVOKE ALL ON FUNCTION public.claim_chat_vision_calls(UUID, TEXT, TEXT, UUID[], UUID[], INTEGER, INTEGER, INTEGER, INTEGER, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.claim_chat_vision_calls(UUID, TEXT, TEXT, UUID[], UUID[], INTEGER, INTEGER, INTEGER, INTEGER, INTEGER) TO service_role;
REVOKE ALL ON FUNCTION public.release_chat_caption_frames(UUID, TEXT, UUID[], TIMESTAMPTZ) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.release_chat_caption_frames(UUID, TEXT, UUID[], TIMESTAMPTZ) TO service_role;

INSERT INTO public.schema_migrations (version) VALUES ('031') ON CONFLICT (version) DO NOTHING;
COMMIT;
