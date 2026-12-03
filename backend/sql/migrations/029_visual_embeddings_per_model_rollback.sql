-- Rollback for 029_visual_embeddings_per_model.sql: drops the per-model image
-- vectors and their functions. Every stored SigLIP (or other per-model) vector is
-- deleted; the admin backfill regenerates them from the screenshots. CLIP vectors in
-- image_embeddings are untouched.
-- The backend image from before the SigLIP change works with either schema. Once a
-- backend that reads or writes these objects is deployed, set VISUAL_SEARCH_MODEL=clip
-- (or revert and redeploy) before applying this rollback; that backend falls back to
-- CLIP when the functions are missing, but its indexing writes would fail and log.

BEGIN;

DROP FUNCTION IF EXISTS public.search_video_images_by_model(UUID, TEXT, TEXT, vector, INTEGER, UUID[]);
DROP FUNCTION IF EXISTS public.visual_embedding_coverage(UUID, TEXT, TEXT);
DROP FUNCTION IF EXISTS public.videos_missing_visual_embeddings(TEXT, INTEGER);
DROP TABLE IF EXISTS public.image_visual_embeddings;

DELETE FROM public.schema_migrations WHERE version = '029';

COMMIT;
