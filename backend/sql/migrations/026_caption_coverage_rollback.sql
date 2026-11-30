-- Rollback for 026_caption_coverage.sql: drops the claim, release and
-- discovery functions and the attempt columns. Captions already stored stay; only the
-- attempt bookkeeping is lost, so a re-apply may retry frames that were
-- refused before.
-- The previous backend image works with either version: code on main only
-- calls caption_frames_to_process and videos_missing_captions from 017.

BEGIN;

DROP FUNCTION IF EXISTS public.claim_caption_frames(UUID, TEXT, TEXT, INTEGER, BOOLEAN, INTEGER, INTEGER);
DROP FUNCTION IF EXISTS public.videos_missing_captions_recent(TEXT, INTEGER, INTEGER, INTEGER, INTEGER);
DROP FUNCTION IF EXISTS public.release_caption_frames(UUID, TEXT, UUID[], TIMESTAMPTZ);

ALTER TABLE public.image_embeddings DROP COLUMN IF EXISTS caption_attempted_at;
ALTER TABLE public.image_embeddings DROP COLUMN IF EXISTS caption_attempts;

DELETE FROM public.schema_migrations WHERE version = '026';

COMMIT;
