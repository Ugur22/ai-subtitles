-- Exact screenshot search within one owner's video.
--
-- search_images_by_embedding (009) filters image_embeddings by user_id and
-- video_hash and orders by distance with a LIMIT. The table also has a global
-- HNSW index on embedding (image_embeddings_schema.sql), and when the planner
-- uses it, HNSW picks its ef_search nearest frames across every video first
-- and the owner/video filter runs afterwards. A video that is a small share of
-- the table then gets fewer frames than asked for, skewed to the frames that
-- are near the query across the whole table. This migration adds:
--
--   * search_video_images_exact: every frame of the owner's video ranked by
--     CLIP cosine similarity, as in 027: the distances are computed in a
--     materialized CTE with no ORDER BY + LIMIT for HNSW to answer, then
--     sorted. exclude_ids (at most 200) skips frames the caller has already
--     inspected. Each row says whether the frame has a caption, so callers can
--     balance captioned and uncaptioned frames.
--   * image_clip_embeddings_by_ids: the CLIP vectors of at most 64 of the
--     owner's frames of that video, for diversity-aware selection. The search
--     itself never returns vectors, which would make every chat turn carry
--     megabytes of JSON.
--
-- Additive and backward compatible: no table changes, and the code on main
-- never calls these functions.

BEGIN;

CREATE OR REPLACE FUNCTION public.search_video_images_exact(
  p_user_id UUID,
  target_video_hash TEXT,
  query_embedding vector(512),
  match_count INTEGER DEFAULT 60,
  exclude_ids UUID[] DEFAULT '{}'
)
RETURNS TABLE (
  id UUID,
  video_hash TEXT,
  segment_id TEXT,
  start_time DOUBLE PRECISION,
  end_time DOUBLE PRECISION,
  speaker TEXT,
  screenshot_url TEXT,
  caption TEXT,
  similarity DOUBLE PRECISION
)
LANGUAGE sql STABLE
SET search_path = public
AS $$
  WITH excluded AS (
    SELECT e.id
    FROM unnest(COALESCE(exclude_ids, '{}'::UUID[])) WITH ORDINALITY AS e(id, position)
    WHERE e.position <= 200
  ),
  -- Narrow tuples only, and no ORDER BY + LIMIT here, so this is an exact scan.
  scored AS MATERIALIZED (
    SELECT ie.id, ie.embedding <=> query_embedding AS distance
    FROM image_embeddings AS ie
    WHERE p_user_id IS NOT NULL
      AND ie.user_id = p_user_id
      AND ie.video_hash = target_video_hash
      AND NOT EXISTS (SELECT 1 FROM excluded AS x WHERE x.id = ie.id)
  ),
  top_hits AS (
    SELECT s.id, s.distance
    FROM scored AS s
    ORDER BY s.distance, s.id
    LIMIT LEAST(GREATEST(COALESCE(match_count, 60), 0), 200)
  )
  SELECT ie.id, ie.video_hash, ie.segment_id, ie.start_time, ie.end_time,
         ie.speaker, ie.screenshot_url, ie.caption, 1 - th.distance AS similarity
  FROM top_hits AS th
  JOIN image_embeddings AS ie
    ON ie.id = th.id AND ie.user_id = p_user_id AND ie.video_hash = target_video_hash
  ORDER BY th.distance, th.id;
$$;

CREATE OR REPLACE FUNCTION public.image_clip_embeddings_by_ids(
  p_user_id UUID,
  target_video_hash TEXT,
  image_ids UUID[]
)
RETURNS TABLE (id UUID, embedding vector)
LANGUAGE sql STABLE
SET search_path = public
AS $$
  SELECT ie.id, ie.embedding
  FROM image_embeddings AS ie
  WHERE p_user_id IS NOT NULL
    AND ie.user_id = p_user_id
    AND ie.video_hash = target_video_hash
    AND ie.id = ANY ((COALESCE(image_ids, '{}'::UUID[]))[1:64]);
$$;

REVOKE ALL ON FUNCTION public.search_video_images_exact(UUID, TEXT, vector, INTEGER, UUID[]) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.search_video_images_exact(UUID, TEXT, vector, INTEGER, UUID[]) TO service_role;
REVOKE ALL ON FUNCTION public.image_clip_embeddings_by_ids(UUID, TEXT, UUID[]) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.image_clip_embeddings_by_ids(UUID, TEXT, UUID[]) TO service_role;

INSERT INTO public.schema_migrations (version) VALUES ('028') ON CONFLICT (version) DO NOTHING;
COMMIT;
