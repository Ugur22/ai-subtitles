-- Rollback for 027_workspace_transcript_search.sql: drops the workspace search
-- and index-coverage functions. No data is stored or changed by 027, so
-- nothing is lost.
-- The previous backend image works with either version: code on main never
-- calls these functions. A backend that ships workspace chat needs 027; with
-- it rolled back, workspace chat requests fail while per-video chat keeps working.

BEGIN;

DROP FUNCTION IF EXISTS public.search_workspace_transcript_chunks(UUID, vector, TEXT, INTEGER, INTEGER, TEXT);
DROP FUNCTION IF EXISTS public.workspace_transcript_index_coverage(UUID, TEXT, TEXT);

DELETE FROM public.schema_migrations WHERE version = '027';

COMMIT;
