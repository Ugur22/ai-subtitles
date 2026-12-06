-- AI-Subs Image Embeddings Schema for Supabase
-- Version: 1.0
-- Run this in Supabase SQL Editor to set up pgvector for image search
-- IMPORTANT: Enable pgvector extension first in Supabase dashboard

-- Enable pgvector extension (must be done first)
CREATE EXTENSION IF NOT EXISTS vector;

-- Drop existing table if it exists
DROP TABLE IF EXISTS image_visual_embeddings;
DROP TABLE IF EXISTS image_caption_sentences;
DROP TABLE IF EXISTS image_embeddings CASCADE;

-- Image embeddings table using pgvector
-- CLIP embeddings are 512 dimensions
CREATE TABLE image_embeddings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES user_profiles(id) ON DELETE CASCADE,
    video_hash TEXT NOT NULL,
    segment_id TEXT NOT NULL,
    start_time FLOAT NOT NULL,
    end_time FLOAT NOT NULL,
    speaker TEXT,
    screenshot_url TEXT NOT NULL,
    embedding vector(512) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),

    -- Unique constraint to prevent duplicates
    CONSTRAINT unique_video_segment UNIQUE (user_id, video_hash, segment_id),
    CONSTRAINT unique_image_owner_id UNIQUE (user_id, id)
);

-- Indexes for common queries
CREATE INDEX idx_image_embeddings_video_hash ON image_embeddings(video_hash);
CREATE INDEX idx_image_embeddings_segment_id ON image_embeddings(segment_id);
CREATE INDEX idx_image_embeddings_speaker ON image_embeddings(speaker);

-- IVFFlat index for fast similarity search (requires some data to build)
-- Run this after inserting initial data:
-- CREATE INDEX idx_image_embeddings_vector ON image_embeddings
--     USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- HNSW index for very fast similarity search (can be created on empty table)
-- m=24 and ef_construction=200 improve recall for large sets of similar images
CREATE INDEX idx_image_embeddings_hnsw ON image_embeddings
    USING hnsw (embedding vector_cosine_ops)
    WITH (m = 24, ef_construction = 200);

-- Row Level Security (RLS)
ALTER TABLE image_embeddings ENABLE ROW LEVEL SECURITY;

CREATE POLICY image_embeddings_select_own ON image_embeddings
  FOR SELECT TO authenticated USING ((SELECT auth.uid()) = user_id);

-- 3. Only service role can write embeddings
CREATE POLICY "Service role write access" ON image_embeddings
  FOR INSERT
  TO service_role
  WITH CHECK (true);

-- 4. Only service role can update embeddings
CREATE POLICY "Service role update access" ON image_embeddings
  FOR UPDATE
  TO service_role
  USING (true);

-- 5. Only service role can delete embeddings
CREATE POLICY "Service role delete access" ON image_embeddings
  FOR DELETE
  TO service_role
  USING (true);

-- Function to search images by text embedding
CREATE OR REPLACE FUNCTION search_images_by_embedding(
    p_user_id UUID,
    query_embedding vector(512),
    target_video_hash TEXT,
    match_count INT DEFAULT 5,
    speaker_filter TEXT DEFAULT NULL
)
RETURNS TABLE (
    id UUID,
    video_hash TEXT,
    segment_id TEXT,
    start_time FLOAT,
    end_time FLOAT,
    speaker TEXT,
    screenshot_url TEXT,
    similarity FLOAT
)
LANGUAGE plpgsql
SET search_path = public
AS $$
BEGIN
    -- Increase HNSW search scope for better recall on large/similar image sets
    SET LOCAL hnsw.ef_search = 200;

    RETURN QUERY
    SELECT
        ie.id,
        ie.video_hash,
        ie.segment_id,
        ie.start_time,
        ie.end_time,
        ie.speaker,
        ie.screenshot_url,
        1 - (ie.embedding <=> query_embedding) AS similarity
    FROM image_embeddings ie
    WHERE ie.user_id = p_user_id AND ie.video_hash = target_video_hash
      AND (speaker_filter IS NULL OR ie.speaker = speaker_filter)
    ORDER BY ie.embedding <=> query_embedding
    LIMIT match_count;
END;
$$;

-- Comment on table
COMMENT ON TABLE image_embeddings IS 'CLIP embeddings for video screenshots, enabling text-to-image search';

REVOKE ALL ON FUNCTION search_images_by_embedding(UUID, vector, TEXT, INTEGER, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION search_images_by_embedding(UUID, vector, TEXT, INTEGER, TEXT) TO service_role;



ALTER TABLE public.image_embeddings ADD COLUMN IF NOT EXISTS caption TEXT;
ALTER TABLE public.image_embeddings ADD COLUMN IF NOT EXISTS caption_embedding vector(384);
ALTER TABLE public.image_embeddings ADD COLUMN IF NOT EXISTS caption_embedding_model TEXT;

CREATE INDEX IF NOT EXISTS idx_image_embeddings_caption_hnsw ON public.image_embeddings
  USING hnsw (caption_embedding vector_cosine_ops) WITH (m = 16, ef_construction = 100);
CREATE UNIQUE INDEX IF NOT EXISTS idx_image_embeddings_owner_id
  ON public.image_embeddings (user_id, id);

CREATE TABLE IF NOT EXISTS public.image_caption_sentences (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES public.user_profiles(id) ON DELETE CASCADE,
  video_hash TEXT NOT NULL,
  image_embedding_id UUID NOT NULL,
  embedding_model TEXT NOT NULL,
  sentence TEXT NOT NULL,
  embedding vector(384) NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT caption_sentence_owner_image_fkey FOREIGN KEY (user_id, image_embedding_id)
    REFERENCES public.image_embeddings(user_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_caption_sentences_owner_video_model
  ON public.image_caption_sentences (user_id, video_hash, embedding_model);
CREATE INDEX IF NOT EXISTS idx_caption_sentences_image ON public.image_caption_sentences (image_embedding_id);

ALTER TABLE public.image_caption_sentences ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS caption_sentences_select_own ON public.image_caption_sentences;
CREATE POLICY caption_sentences_select_own ON public.image_caption_sentences
  FOR SELECT TO authenticated USING ((SELECT auth.uid()) = user_id);
DROP POLICY IF EXISTS caption_sentences_service_all ON public.image_caption_sentences;
CREATE POLICY caption_sentences_service_all ON public.image_caption_sentences
  FOR ALL TO service_role USING (true) WITH CHECK (true);
REVOKE ALL ON public.image_caption_sentences FROM anon, authenticated;
GRANT SELECT ON public.image_caption_sentences TO authenticated;
GRANT ALL ON public.image_caption_sentences TO service_role;

CREATE OR REPLACE FUNCTION public.caption_frames_to_process(
  p_user_id UUID, target_video_hash TEXT, target_embedding_model TEXT,
  batch_limit INTEGER DEFAULT 120, include_existing BOOLEAN DEFAULT false
)
RETURNS TABLE (id UUID, segment_id TEXT, screenshot_url TEXT, caption TEXT)
LANGUAGE sql SET search_path = public AS $$
  SELECT ie.id, ie.segment_id, ie.screenshot_url, ie.caption
  FROM image_embeddings ie
  WHERE ie.user_id = p_user_id AND ie.video_hash = target_video_hash
    AND (include_existing OR ie.caption IS NULL OR ie.caption_embedding IS NULL
         OR ie.caption_embedding_model IS DISTINCT FROM target_embedding_model)
  ORDER BY ie.start_time, ie.id
  LIMIT LEAST(GREATEST(batch_limit, 0), 1000);
$$;

CREATE OR REPLACE FUNCTION public.search_images_by_caption_sentences(
  p_user_id UUID, query_embedding vector(384), target_video_hash TEXT,
  target_embedding_model TEXT, match_count INTEGER DEFAULT 6
)
RETURNS TABLE (
  id UUID, video_hash TEXT, segment_id TEXT, start_time DOUBLE PRECISION,
  end_time DOUBLE PRECISION, speaker TEXT, screenshot_url TEXT, caption TEXT,
  similarity DOUBLE PRECISION
)
LANGUAGE sql SET search_path = public AS $$
  SELECT ie.id, ie.video_hash, ie.segment_id, ie.start_time, ie.end_time,
         ie.speaker, ie.screenshot_url, ie.caption,
         GREATEST(1 - (ie.caption_embedding <=> query_embedding), sentence_score.similarity) AS similarity
  FROM image_embeddings ie
  LEFT JOIN LATERAL (
    SELECT MAX(1 - (ics.embedding <=> query_embedding)) AS similarity
    FROM image_caption_sentences ics
    WHERE ics.user_id = p_user_id AND ics.video_hash = target_video_hash
      AND ics.image_embedding_id = ie.id AND ics.embedding_model = target_embedding_model
  ) sentence_score ON true
  WHERE ie.user_id = p_user_id AND ie.video_hash = target_video_hash
    AND ie.caption_embedding_model = target_embedding_model AND ie.caption_embedding IS NOT NULL
  ORDER BY similarity DESC
  LIMIT LEAST(GREATEST(match_count, 0), 100);
$$;

CREATE OR REPLACE FUNCTION public.store_image_caption(
  p_user_id UUID, target_video_hash TEXT, image_id UUID, caption_text TEXT,
  caption_vector vector(384), target_embedding_model TEXT, sentence_rows JSONB
)
RETURNS BOOLEAN LANGUAGE plpgsql SET search_path = public AS $$
DECLARE sentence_row JSONB;
BEGIN
  PERFORM 1 FROM image_embeddings ie
  WHERE ie.user_id = p_user_id AND ie.video_hash = target_video_hash AND ie.id = image_id
  FOR UPDATE;
  IF NOT FOUND THEN RETURN false; END IF;

  DELETE FROM image_caption_sentences ics
  WHERE ics.user_id = p_user_id AND ics.video_hash = target_video_hash
    AND ics.image_embedding_id = image_id AND ics.embedding_model = target_embedding_model;
  FOR sentence_row IN SELECT value FROM jsonb_array_elements(COALESCE(sentence_rows, '[]'::jsonb))
  LOOP
    INSERT INTO image_caption_sentences
      (user_id, video_hash, image_embedding_id, embedding_model, sentence, embedding)
    VALUES (p_user_id, target_video_hash, image_id, target_embedding_model,
      sentence_row->>'sentence', (sentence_row->'embedding')::text::vector(384));
  END LOOP;
  UPDATE image_embeddings ie SET caption = caption_text, caption_embedding = caption_vector,
    caption_embedding_model = target_embedding_model
  WHERE ie.user_id = p_user_id AND ie.video_hash = target_video_hash AND ie.id = image_id;
  RETURN true;
END;
$$;

CREATE OR REPLACE FUNCTION public.videos_missing_captions(
  target_embedding_model TEXT, batch_limit INTEGER DEFAULT 3
)
RETURNS TABLE (user_id UUID, video_hash TEXT)
LANGUAGE sql SET search_path = public AS $$
  SELECT DISTINCT ie.user_id, ie.video_hash
  FROM image_embeddings ie
  WHERE ie.caption IS NULL OR ie.caption_embedding IS NULL
    OR ie.caption_embedding_model IS DISTINCT FROM target_embedding_model
  ORDER BY ie.user_id, ie.video_hash
  LIMIT LEAST(GREATEST(batch_limit, 0), 10);
$$;

REVOKE ALL ON FUNCTION public.caption_frames_to_process(UUID, TEXT, TEXT, INTEGER, BOOLEAN) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.search_images_by_caption_sentences(UUID, vector, TEXT, TEXT, INTEGER) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.videos_missing_captions(TEXT, INTEGER) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.store_image_caption(UUID, TEXT, UUID, TEXT, vector, TEXT, JSONB) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.caption_frames_to_process(UUID, TEXT, TEXT, INTEGER, BOOLEAN) TO service_role;
GRANT EXECUTE ON FUNCTION public.search_images_by_caption_sentences(UUID, vector, TEXT, TEXT, INTEGER) TO service_role;
GRANT EXECUTE ON FUNCTION public.videos_missing_captions(TEXT, INTEGER) TO service_role;
GRANT EXECUTE ON FUNCTION public.store_image_caption(UUID, TEXT, UUID, TEXT, vector, TEXT, JSONB) TO service_role;

-- Caption claims spread across the video (migration 026). videos_missing_captions_recent
-- lives only in the migration: it reads jobs, which this file doesn't create.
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

REVOKE ALL ON FUNCTION public.claim_caption_frames(UUID, TEXT, TEXT, INTEGER, BOOLEAN, INTEGER, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.claim_caption_frames(UUID, TEXT, TEXT, INTEGER, BOOLEAN, INTEGER, INTEGER) TO service_role;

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

REVOKE ALL ON FUNCTION public.release_caption_frames(UUID, TEXT, UUID[], TIMESTAMPTZ) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.release_caption_frames(UUID, TEXT, UUID[], TIMESTAMPTZ) TO service_role;

-- Exact per-video screenshot search and the by-ids CLIP vector lookup (migration 028).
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

-- Screenshot search ranked by CLIP and a second image model together (migration 030).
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
     AND ive.video_hash = target_video_hash
     AND ive.embedding_model = target_model
     AND vector_dims(ive.embedding) = vector_dims(model_query)
    WHERE p_user_id IS NOT NULL
      AND ie.user_id = p_user_id
      AND ie.video_hash = target_video_hash
      AND NOT EXISTS (SELECT 1 FROM excluded AS x WHERE x.id = ie.id)
      AND (restrict_ids IS NULL OR ie.id = ANY(restrict_ids[1:2000]))
  ),
  top_hits AS (
    SELECT s.id, s.clip_similarity,
           COALESCE((1 - w.share) * s.clip_similarity + w.share * s.model_on_clip_scale,
                    s.clip_similarity, s.model_on_clip_scale) AS similarity
    FROM scored AS s
    CROSS JOIN (SELECT LEAST(GREATEST(COALESCE(model_weight, 0), 0), 1) AS share) AS w
    ORDER BY similarity DESC NULLS LAST, s.id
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

-- Chat vision calls on the owner's key and their budgets (migration 031).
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

-- Ranks given frames of the owner's video by CLIP or caption similarity, in the
-- database (migration 032, ADR 0009).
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
