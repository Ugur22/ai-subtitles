-- Image vectors per model, beside the CLIP vectors in image_embeddings.
--
-- Chat screenshot search moves from CLIP ViT-B/32 to SigLIP (ADR 0005); the CLIP
-- vectors stay. This migration adds:
--
--   * image_visual_embeddings: one vector per frame and model. It carries the
--     owner and is tied to the owner's frame by (user_id, image_embedding_id), so
--     deleting the frame deletes its vectors. The vector column is untyped (any
--     dimension); every query filters by model, and searches are exact scans, so
--     there is no index on the vectors.
--   * search_video_images_by_model: the owner's frames of one video ranked by
--     cosine similarity under one model, the same exact-scan shape and result
--     columns as 028's search_video_images_exact.
--   * visual_embedding_coverage: how many of the owner's frames of a video have a
--     vector for a model, so chat uses a model only once a video is covered.
--   * videos_missing_visual_embeddings: videos (of any owner) with frames lacking a
--     vector for a model, for the admin backfill, like videos_missing_face_presence.
--
-- Additive and backward compatible: no existing table or function changes, and the
-- code on main never touches these objects.

BEGIN;

CREATE TABLE IF NOT EXISTS public.image_visual_embeddings (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES public.user_profiles(id) ON DELETE CASCADE,
  video_hash TEXT NOT NULL,
  image_embedding_id UUID NOT NULL,
  embedding_model TEXT NOT NULL,
  embedding vector NOT NULL CHECK (vector_dims(embedding) > 0),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT image_visual_embeddings_owner_image_fkey FOREIGN KEY (user_id, image_embedding_id)
    REFERENCES public.image_embeddings(user_id, id) ON DELETE CASCADE,
  CONSTRAINT image_visual_embeddings_image_model_key UNIQUE (image_embedding_id, embedding_model)
);
CREATE INDEX IF NOT EXISTS idx_image_visual_embeddings_owner_video_model
  ON public.image_visual_embeddings (user_id, video_hash, embedding_model);

ALTER TABLE public.image_visual_embeddings ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS image_visual_embeddings_select_own ON public.image_visual_embeddings;
CREATE POLICY image_visual_embeddings_select_own ON public.image_visual_embeddings
  FOR SELECT TO authenticated USING ((SELECT auth.uid()) = user_id);
DROP POLICY IF EXISTS image_visual_embeddings_service_all ON public.image_visual_embeddings;
CREATE POLICY image_visual_embeddings_service_all ON public.image_visual_embeddings
  FOR ALL TO service_role USING (true) WITH CHECK (true);
REVOKE ALL ON public.image_visual_embeddings FROM anon, authenticated;
GRANT SELECT ON public.image_visual_embeddings TO authenticated;
GRANT ALL ON public.image_visual_embeddings TO service_role;

CREATE OR REPLACE FUNCTION public.search_video_images_by_model(
  p_user_id UUID,
  target_video_hash TEXT,
  target_model TEXT,
  query_embedding vector,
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
  scored AS MATERIALIZED (
    SELECT ive.image_embedding_id, ive.embedding <=> query_embedding AS distance
    FROM image_visual_embeddings AS ive
    WHERE p_user_id IS NOT NULL
      AND ive.user_id = p_user_id
      AND ive.video_hash = target_video_hash
      AND ive.embedding_model = target_model
      AND vector_dims(ive.embedding) = vector_dims(query_embedding)
      AND NOT EXISTS (SELECT 1 FROM excluded AS x WHERE x.id = ive.image_embedding_id)
  ),
  top_hits AS (
    SELECT s.image_embedding_id, s.distance
    FROM scored AS s
    ORDER BY s.distance, s.image_embedding_id
    LIMIT LEAST(GREATEST(COALESCE(match_count, 60), 0), 200)
  )
  SELECT ie.id, ie.video_hash, ie.segment_id, ie.start_time, ie.end_time,
         ie.speaker, ie.screenshot_url, ie.caption, 1 - th.distance AS similarity
  FROM top_hits AS th
  JOIN image_embeddings AS ie
    ON ie.id = th.image_embedding_id AND ie.user_id = p_user_id AND ie.video_hash = target_video_hash
  ORDER BY th.distance, th.image_embedding_id;
$$;

CREATE OR REPLACE FUNCTION public.visual_embedding_coverage(
  p_user_id UUID,
  target_video_hash TEXT,
  target_model TEXT
)
RETURNS TABLE (frames BIGINT, embedded BIGINT)
LANGUAGE sql STABLE
SET search_path = public
AS $$
  SELECT
    count(*) AS frames,
    count(*) FILTER (WHERE EXISTS (
      SELECT 1 FROM image_visual_embeddings AS ive
      WHERE ive.image_embedding_id = ie.id
        AND ive.user_id = ie.user_id
        AND ive.embedding_model = target_model
    )) AS embedded
  FROM image_embeddings AS ie
  WHERE p_user_id IS NOT NULL
    AND ie.user_id = p_user_id
    AND ie.video_hash = target_video_hash;
$$;

CREATE OR REPLACE FUNCTION public.videos_missing_visual_embeddings(
  target_model TEXT,
  batch_limit INTEGER DEFAULT 10
)
RETURNS TABLE (user_id UUID, video_hash TEXT)
LANGUAGE sql STABLE
SET search_path = public
AS $$
  SELECT DISTINCT ie.user_id, ie.video_hash
  FROM image_embeddings AS ie
  WHERE NOT EXISTS (
    SELECT 1 FROM image_visual_embeddings AS ive
    WHERE ive.image_embedding_id = ie.id
      AND ive.user_id = ie.user_id
      AND ive.embedding_model = target_model
  )
  ORDER BY ie.user_id, ie.video_hash
  LIMIT LEAST(GREATEST(COALESCE(batch_limit, 10), 0), 50);
$$;

REVOKE ALL ON FUNCTION public.search_video_images_by_model(UUID, TEXT, TEXT, vector, INTEGER, UUID[]) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.search_video_images_by_model(UUID, TEXT, TEXT, vector, INTEGER, UUID[]) TO service_role;
REVOKE ALL ON FUNCTION public.visual_embedding_coverage(UUID, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.visual_embedding_coverage(UUID, TEXT, TEXT) TO service_role;
REVOKE ALL ON FUNCTION public.videos_missing_visual_embeddings(TEXT, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.videos_missing_visual_embeddings(TEXT, INTEGER) TO service_role;

INSERT INTO public.schema_migrations (version) VALUES ('029') ON CONFLICT (version) DO NOTHING;
COMMIT;
