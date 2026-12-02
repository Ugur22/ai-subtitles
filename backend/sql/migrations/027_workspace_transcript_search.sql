-- Workspace search: transcript retrieval across all of one owner's videos.
--
-- search_transcript_chunks_by_embedding_v2 (013) searches one video. Workspace
-- chat ("across all my interviews, where did X mention Y?") needs the same
-- owner-scoped search without the video filter, plus the job each hit belongs
-- to so the answer can open it. This migration adds:
--
--   * search_workspace_transcript_chunks: the owner's transcript chunks ranked
--     by cosine similarity, at most per_video_limit per video, each with the
--     job_id and filename of the owner's newest completed job for that video.
--     Chunks with no completed job of the same owner (an orphan, a failed
--     re-run) never return. It scans the owner's rows exactly instead of using
--     the global HNSW index: HNSW applies the user filter after picking its
--     ef_search candidates, so a user with a small share of the table would get
--     too few rows or none. Cost is linear in the owner's chunk count; ADR 0003
--     records when to revisit.
--   * workspace_transcript_index_coverage: how many of the owner's completed
--     videos have transcript chunks, so chat can say how many it could not
--     search instead of silently skipping them.
--
-- Additive and backward compatible: no table changes; the code on main never
-- calls these functions.

BEGIN;

CREATE OR REPLACE FUNCTION public.search_workspace_transcript_chunks(
  p_user_id UUID,
  query_embedding vector(384),
  p_embedding_model TEXT,
  match_count INTEGER DEFAULT 12,
  per_video_limit INTEGER DEFAULT 4,
  target_index_config TEXT DEFAULT 'chunk_size_3'
)
RETURNS TABLE (
  video_hash TEXT,
  job_id UUID,
  filename TEXT,
  chunk_index INTEGER,
  start_time DOUBLE PRECISION,
  end_time DOUBLE PRECISION,
  start_timestamp TEXT,
  end_timestamp TEXT,
  speaker TEXT,
  chunk_text TEXT,
  similarity DOUBLE PRECISION
)
LANGUAGE sql STABLE
SET search_path = public
AS $$
  -- One row per video: the owner's newest completed job, as transcription_repository.get_job picks it.
  WITH owned_videos AS (
    SELECT DISTINCT ON (j.video_hash) j.video_hash, j.id AS job_id, j.filename
    FROM jobs AS j
    WHERE p_user_id IS NOT NULL
      AND j.user_id = p_user_id
      AND j.status = 'completed'
      AND j.video_hash IS NOT NULL
    ORDER BY j.video_hash, j.created_at DESC NULLS LAST, j.id DESC
  ),
  -- Narrow tuples only, so the sort and the window never carry chunk text.
  scored AS MATERIALIZED (
    SELECT te.id, te.video_hash, te.embedding <=> query_embedding AS distance
    FROM transcript_embeddings_v2 AS te
    JOIN owned_videos AS ov ON ov.video_hash = te.video_hash
    WHERE p_user_id IS NOT NULL
      AND te.user_id = p_user_id
      AND te.embedding_model = p_embedding_model
      AND te.index_config = target_index_config
  ),
  ranked AS (
    SELECT s.id, s.video_hash, s.distance,
           row_number() OVER (PARTITION BY s.video_hash ORDER BY s.distance, s.id) AS video_rank
    FROM scored AS s
  ),
  top_hits AS (
    SELECT r.id, r.video_hash, r.distance
    FROM ranked AS r
    WHERE r.video_rank <= LEAST(GREATEST(COALESCE(per_video_limit, 4), 1), 20)
    ORDER BY r.distance, r.id
    LIMIT LEAST(GREATEST(COALESCE(match_count, 12), 0), 50)
  )
  SELECT te.video_hash, ov.job_id, ov.filename, te.chunk_index,
         te.start_time, te.end_time, te.start_timestamp, te.end_timestamp,
         te.speaker, te.chunk_text, 1 - th.distance AS similarity
  FROM top_hits AS th
  JOIN transcript_embeddings_v2 AS te ON te.id = th.id AND te.user_id = p_user_id
  JOIN owned_videos AS ov ON ov.video_hash = th.video_hash
  ORDER BY th.distance, th.id;
$$;

CREATE OR REPLACE FUNCTION public.workspace_transcript_index_coverage(
  p_user_id UUID,
  p_embedding_model TEXT,
  target_index_config TEXT DEFAULT 'chunk_size_3'
)
RETURNS TABLE (completed_videos BIGINT, indexed_videos BIGINT)
LANGUAGE sql STABLE
SET search_path = public
AS $$
  WITH owned_videos AS (
    SELECT DISTINCT j.video_hash
    FROM jobs AS j
    WHERE p_user_id IS NOT NULL
      AND j.user_id = p_user_id
      AND j.status = 'completed'
      AND j.video_hash IS NOT NULL
  )
  SELECT
    count(*) AS completed_videos,
    count(*) FILTER (WHERE EXISTS (
      SELECT 1 FROM transcript_embeddings_v2 AS te
      WHERE te.user_id = p_user_id
        AND te.video_hash = ov.video_hash
        AND te.embedding_model = p_embedding_model
        AND te.index_config = target_index_config
    )) AS indexed_videos
  FROM owned_videos AS ov;
$$;

REVOKE ALL ON FUNCTION public.search_workspace_transcript_chunks(UUID, vector, TEXT, INTEGER, INTEGER, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.search_workspace_transcript_chunks(UUID, vector, TEXT, INTEGER, INTEGER, TEXT) TO service_role;
REVOKE ALL ON FUNCTION public.workspace_transcript_index_coverage(UUID, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.workspace_transcript_index_coverage(UUID, TEXT, TEXT) TO service_role;

INSERT INTO public.schema_migrations (version) VALUES ('027') ON CONFLICT (version) DO NOTHING;
COMMIT;
