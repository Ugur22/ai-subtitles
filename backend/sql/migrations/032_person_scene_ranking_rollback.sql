-- Rollback for 032_person_scene_ranking.sql: drops the two ranking functions.
-- 032 stores and changes no data, so nothing is lost.
-- The backend image on main works with either schema: it never calls these
-- functions. A backend that calls them also keeps working after the rollback:
-- the person stage falls back to downloading the vectors and scoring them in
-- Python when the call fails, at the cost of one failed call per search.

BEGIN;

DROP FUNCTION IF EXISTS public.rank_image_ids_by_clip(UUID, TEXT, UUID[], JSONB, INTEGER);
DROP FUNCTION IF EXISTS public.rank_image_ids_by_caption(UUID, TEXT, UUID[], vector, TEXT, INTEGER);

DELETE FROM public.schema_migrations WHERE version = '032';

COMMIT;
