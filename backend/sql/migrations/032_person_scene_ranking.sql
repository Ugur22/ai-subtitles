-- Rank a given set of the owner's frames by the question, in the database (ADR 0009).
--
-- Person-scoped chat (visual_retrieval.py) ranks every frame of a tagged person's
-- scenes, about 1,500 on a long video, by CLIP and by caption similarity. Until now
-- it downloaded each frame's CLIP and caption vector as JSON and scored them in
-- Python: ~10 s on Cloud Run. These functions compute the same scores here and
-- return only the top rows per query, with the frame's metadata and no vectors:
--
--   * rank_image_ids_by_clip: the CLIP similarity (1 - cosine distance on
--     image_embeddings.embedding) of each given frame to each query vector.
--     query_embeddings is a JSON array of 512-float arrays, at most 8 (more are
--     ignored); each query gets its own top match_count rows, tagged with its
--     0-based query_index.
--   * rank_image_ids_by_caption: the same for one caption query vector against
--     caption_embedding, counting only frames whose caption_embedding_model is
--     target_embedding_model, each row with its caption.
--
-- A response holds at most 1,000 rows, the PostgREST cap, so match_count is
-- clamped to 1,000 divided by the number of queries.
--
-- Both take at most 5,000 image_ids (more are ignored) and consider only the ones
-- that are the caller's frames of that video. A frame without a vector, or with an
-- all-zero one (cosine distance NaN), is skipped, as the Python scoring skips it.
-- Ties are broken by id.
--
-- Exact by construction: no ORDER BY distance + LIMIT for the HNSW indexes to
-- answer (the ef_search truncation of 028 and ADR 0007). The table is read once,
-- into a materialized CTE, and its rows are ranked with row_number().
--
-- Additive and backward compatible: no table changes, and the code on main never
-- calls these functions.

BEGIN;

CREATE OR REPLACE FUNCTION public.rank_image_ids_by_clip(
  p_user_id UUID,
  target_video_hash TEXT,
  image_ids UUID[],
  query_embeddings JSONB,
  match_count INTEGER DEFAULT 60
)
RETURNS TABLE (
  query_index INTEGER,
  id UUID,
  video_hash TEXT,
  segment_id TEXT,
  start_time DOUBLE PRECISION,
  end_time DOUBLE PRECISION,
  speaker TEXT,
  screenshot_url TEXT,
  similarity DOUBLE PRECISION
)
LANGUAGE sql STABLE
SET search_path = public
AS $$
  WITH queries AS MATERIALIZED (
    SELECT (q.position - 1)::INTEGER AS query_index, (q.value::TEXT)::vector(512) AS embedding
    FROM jsonb_array_elements(
      CASE WHEN jsonb_typeof(query_embeddings) = 'array' THEN query_embeddings ELSE '[]'::JSONB END
    ) WITH ORDINALITY AS q(value, position)
    WHERE q.position <= 8
  ),
  candidates AS MATERIALIZED (
    SELECT ie.id, ie.video_hash, ie.segment_id, ie.start_time, ie.end_time, ie.speaker,
           ie.screenshot_url, ie.embedding
    FROM image_embeddings AS ie
    WHERE p_user_id IS NOT NULL
      AND ie.user_id = p_user_id
      AND ie.video_hash = target_video_hash
      AND ie.id = ANY ((COALESCE(image_ids, '{}'::UUID[]))[1:5000])
      AND ie.embedding IS NOT NULL
  ),
  -- <=> is NaN for a zero vector on either side; NULLIF turns it into NULL, which is dropped.
  scored AS (
    SELECT q.query_index, c.id,
           NULLIF(1 - (c.embedding <=> q.embedding), 'NaN'::FLOAT8) AS similarity
    FROM candidates AS c
    CROSS JOIN queries AS q
  ),
  ranked AS (
    SELECT s.query_index, s.id, s.similarity,
           row_number() OVER (PARTITION BY s.query_index ORDER BY s.similarity DESC, s.id) AS place
    FROM scored AS s
    WHERE s.similarity IS NOT NULL
  )
  SELECT r.query_index, c.id, c.video_hash, c.segment_id, c.start_time, c.end_time,
         c.speaker, c.screenshot_url, r.similarity
  FROM ranked AS r
  JOIN candidates AS c ON c.id = r.id
  WHERE r.place <= LEAST(GREATEST(COALESCE(match_count, 60), 0),
                         1000 / GREATEST((SELECT count(*) FROM queries), 1))
  ORDER BY r.query_index, r.similarity DESC, r.id;
$$;

CREATE OR REPLACE FUNCTION public.rank_image_ids_by_caption(
  p_user_id UUID,
  target_video_hash TEXT,
  image_ids UUID[],
  query_embedding vector(384),
  target_embedding_model TEXT,
  match_count INTEGER DEFAULT 24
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
  WITH candidates AS MATERIALIZED (
    SELECT ie.id, ie.video_hash, ie.segment_id, ie.start_time, ie.end_time, ie.speaker,
           ie.screenshot_url, ie.caption, ie.caption_embedding
    FROM image_embeddings AS ie
    WHERE p_user_id IS NOT NULL
      AND ie.user_id = p_user_id
      AND ie.video_hash = target_video_hash
      AND ie.id = ANY ((COALESCE(image_ids, '{}'::UUID[]))[1:5000])
      AND ie.caption_embedding_model = target_embedding_model
      AND ie.caption_embedding IS NOT NULL
  ),
  -- <=> is NaN for a zero vector on either side; NULLIF turns it into NULL, which is dropped.
  scored AS (
    SELECT c.id, NULLIF(1 - (c.caption_embedding <=> query_embedding), 'NaN'::FLOAT8) AS similarity
    FROM candidates AS c
  ),
  ranked AS (
    SELECT s.id, s.similarity,
           row_number() OVER (ORDER BY s.similarity DESC, s.id) AS place
    FROM scored AS s
    WHERE s.similarity IS NOT NULL
  )
  SELECT c.id, c.video_hash, c.segment_id, c.start_time, c.end_time,
         c.speaker, c.screenshot_url, c.caption, r.similarity
  FROM ranked AS r
  JOIN candidates AS c ON c.id = r.id
  WHERE r.place <= LEAST(GREATEST(COALESCE(match_count, 24), 0), 1000)
  ORDER BY r.similarity DESC, r.id;
$$;

REVOKE ALL ON FUNCTION public.rank_image_ids_by_clip(UUID, TEXT, UUID[], JSONB, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.rank_image_ids_by_clip(UUID, TEXT, UUID[], JSONB, INTEGER) TO service_role;
REVOKE ALL ON FUNCTION public.rank_image_ids_by_caption(UUID, TEXT, UUID[], vector, TEXT, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.rank_image_ids_by_caption(UUID, TEXT, UUID[], vector, TEXT, INTEGER) TO service_role;

INSERT INTO public.schema_migrations (version) VALUES ('032') ON CONFLICT (version) DO NOTHING;
COMMIT;
