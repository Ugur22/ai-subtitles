-- Rollback for 030_visual_search_combined.sql: drops the combined screenshot
-- search. 030 stores and changes no data, so nothing is lost.
-- The backend image from before the combined search works with either schema:
-- it never calls this function. A backend that calls it also keeps working
-- after the rollback: each search falls back to CLIP when the call fails, at
-- the cost of one failed call and one SigLIP text encoding per search. Set
-- VISUAL_SEARCH_MODEL=clip to skip both.

BEGIN;

DROP FUNCTION IF EXISTS public.search_video_images_combined(UUID, TEXT, vector, TEXT, vector, FLOAT8, FLOAT8, FLOAT8, INTEGER, UUID[], UUID[]);

DELETE FROM public.schema_migrations WHERE version = '030';

COMMIT;
