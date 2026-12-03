-- Rollback for 028_visual_search_exact_scan.sql: drops the exact screenshot
-- search and the by-ids CLIP vector lookup. 028 stores and changes no data, so
-- nothing is lost.
-- The backend image from before the visual retrieval change works with either
-- schema: it never calls these functions. Once a backend that calls them is
-- deployed, revert and redeploy that code first, then apply this rollback;
-- otherwise chat screenshot search fails while transcript chat keeps working.

BEGIN;

DROP FUNCTION IF EXISTS public.search_video_images_exact(UUID, TEXT, vector, INTEGER, UUID[]);
DROP FUNCTION IF EXISTS public.image_clip_embeddings_by_ids(UUID, TEXT, UUID[]);

DELETE FROM public.schema_migrations WHERE version = '028';

COMMIT;
