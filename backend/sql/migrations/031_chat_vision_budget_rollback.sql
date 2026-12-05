-- Rollback for 031_chat_vision_budget.sql: drops the chat vision claim and release
-- functions, the chat_vision_usage table and image_embeddings.caption_origin.
--
-- Data lost: the usage rows (so every user's chat vision budgets start again from
-- zero) and which frames chat captioned. The chat captions themselves stay in
-- image_embeddings and are then counted against the ingest cap.
--
-- Order matters once the frame-check code (the PR after 031) is deployed: its ingest
-- caption count filters on caption_origin, so dropping the column first breaks ingest
-- captioning. Roll the backend back to an image from before that PR, then apply this.
-- The code on main before that PR never reads the column, table or functions, so it
-- works with either schema.

BEGIN;

DROP FUNCTION IF EXISTS public.claim_chat_vision_calls(UUID, TEXT, TEXT, UUID[], UUID[], INTEGER, INTEGER, INTEGER, INTEGER, INTEGER);
DROP FUNCTION IF EXISTS public.release_chat_caption_frames(UUID, TEXT, UUID[], TIMESTAMPTZ);
DROP TABLE IF EXISTS public.chat_vision_usage;
-- Dropping the column also drops its CHECK constraint.
ALTER TABLE public.image_embeddings DROP COLUMN IF EXISTS caption_origin;

DELETE FROM public.schema_migrations WHERE version = '031';

COMMIT;
