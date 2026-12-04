-- Screenshot search ranked by CLIP and a second image model together (ADR 0005).
--
--   * search_video_images_combined: every frame of the owner's video, scored by
--     CLIP and by the stored vector of target_model (image_visual_embeddings,
--     migration 029). The model's similarity is mapped onto the CLIP scale
--     (model_offset + model_slope * similarity) and averaged with CLIP's, with
--     model_weight as its share, so callers keep their CLIP-scale thresholds.
--     A frame without a usable vector for the model (missing, of another
--     dimension, or all zeros) keeps its CLIP score. Exact scan as in 028. exclude_ids (at
--     most 200) skips frames; restrict_ids, when given, limits the search to
--     those frames (at most 2000; an empty array matches nothing).
--
-- Additive and backward compatible: no table changes, and the code on main
-- never calls this function.

BEGIN;

CREATE OR REPLACE FUNCTION public.search_video_images_combined(
  p_user_id UUID,
  target_video_hash TEXT,
  clip_query vector(512),
  target_model TEXT,
  model_query vector,
  model_weight FLOAT8,
  model_offset FLOAT8,
  model_slope FLOAT8,
  match_count INTEGER DEFAULT 60,
  exclude_ids UUID[] DEFAULT '{}',
  restrict_ids UUID[] DEFAULT NULL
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
  similarity DOUBLE PRECISION,
  clip_similarity DOUBLE PRECISION
)
LANGUAGE sql STABLE
SET search_path = public
AS $$
  WITH excluded AS (
    SELECT e.id
    FROM unnest(COALESCE(exclude_ids, '{}'::UUID[])) WITH ORDINALITY AS e(id, position)
    WHERE e.position <= 200
  ),
  restricted AS (
    SELECT r.id
    FROM unnest(COALESCE(restrict_ids, '{}'::UUID[])) WITH ORDINALITY AS r(id, position)
    WHERE r.position <= 2000
  ),
  -- Narrow tuples only, and no ORDER BY + LIMIT here, so this is an exact scan.
  scored AS MATERIALIZED (
    SELECT ie.id,
           -- <=> is NaN for a zero vector, which sorts above every number; NULL sorts last.
           NULLIF(1 - (ie.embedding <=> clip_query), 'NaN'::float8) AS clip_similarity,
           NULLIF(model_offset + model_slope * (1 - (ive.embedding <=> model_query)), 'NaN'::float8)
             AS model_on_clip_scale
    FROM image_embeddings AS ie
    LEFT JOIN image_visual_embeddings AS ive
      ON ive.image_embedding_id = ie.id
     AND ive.user_id = p_user_id
     AND ive.embedding_model = target_model
     AND vector_dims(ive.embedding) = vector_dims(model_query)
    WHERE p_user_id IS NOT NULL
      AND ie.user_id = p_user_id
      AND ie.video_hash = target_video_hash
      AND NOT EXISTS (SELECT 1 FROM excluded AS x WHERE x.id = ie.id)
      AND (restrict_ids IS NULL OR EXISTS (SELECT 1 FROM restricted AS r WHERE r.id = ie.id))
  ),
  weighted AS (
    SELECT s.id, s.clip_similarity,
           CASE WHEN s.model_on_clip_scale IS NULL THEN s.clip_similarity
                WHEN s.clip_similarity IS NULL THEN s.model_on_clip_scale
                ELSE (1 - w.share) * s.clip_similarity + w.share * s.model_on_clip_scale
           END AS similarity
    FROM scored AS s
    CROSS JOIN (SELECT LEAST(GREATEST(COALESCE(model_weight, 0), 0), 1) AS share) AS w
  ),
  top_hits AS (
    SELECT wt.id, wt.similarity, wt.clip_similarity
    FROM weighted AS wt
    ORDER BY wt.similarity DESC NULLS LAST, wt.id
    LIMIT LEAST(GREATEST(COALESCE(match_count, 60), 0), 200)
  )
  SELECT ie.id, ie.video_hash, ie.segment_id, ie.start_time, ie.end_time,
         ie.speaker, ie.screenshot_url, ie.caption, th.similarity, th.clip_similarity
  FROM top_hits AS th
  JOIN image_embeddings AS ie
    ON ie.id = th.id AND ie.user_id = p_user_id AND ie.video_hash = target_video_hash
  ORDER BY th.similarity DESC NULLS LAST, th.id;
$$;

REVOKE ALL ON FUNCTION public.search_video_images_combined(UUID, TEXT, vector, TEXT, vector, FLOAT8, FLOAT8, FLOAT8, INTEGER, UUID[], UUID[]) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.search_video_images_combined(UUID, TEXT, vector, TEXT, vector, FLOAT8, FLOAT8, FLOAT8, INTEGER, UUID[], UUID[]) TO service_role;

INSERT INTO public.schema_migrations (version) VALUES ('030') ON CONFLICT (version) DO NOTHING;
COMMIT;
