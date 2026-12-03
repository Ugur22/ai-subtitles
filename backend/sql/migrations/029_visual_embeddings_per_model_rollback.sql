-- Rollback for 029_visual_embeddings_per_model.sql. Deletes every stored per-model
-- vector; the admin backfill regenerates them. CLIP vectors are untouched.
-- The backend image from before the SigLIP change works with either schema. Once a
-- backend that uses these objects is deployed, set VISUAL_SEARCH_MODEL=clip (or
-- redeploy the previous image) before applying this rollback.

BEGIN;

DROP FUNCTION IF EXISTS public.search_video_images_by_model(UUID, TEXT, TEXT, vector, INTEGER, UUID[]);
DROP FUNCTION IF EXISTS public.visual_embedding_coverage(UUID, TEXT, TEXT);
DROP FUNCTION IF EXISTS public.videos_missing_visual_embeddings(TEXT, INTEGER);
DROP TABLE IF EXISTS public.image_visual_embeddings;

DELETE FROM public.schema_migrations WHERE version = '029';

COMMIT;
