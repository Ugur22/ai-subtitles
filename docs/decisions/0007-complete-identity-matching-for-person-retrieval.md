# 0007. Person retrieval reads every face match, and ranks by the question afterwards

- Status: proposed
- Date: 2026-12-06
- Applies to: `face_matches` in `backend/services/image_embedding_service.py`, `_load_face_presence` in `backend/services/chat/visual_retrieval.py`, `match_faces_by_embedding` (`backend/sql/migrations/009_owner_scoped_visual_embeddings.sql`), `backend/evals/measure_person_face_matches.py`

## Context
For a question that names a tagged person, chat works in this order:
1. Face presence finds where the person is.
2. Those spans, padded by 15 s, choose the frames to search.
3. CLIP and caption scores rank all of those frames by the question.
4. Fusion, diversity and the frame check (ADR 0004, ADR 0006) select the screenshots.

Only step 1 was cut short. `_load_face_presence` called `match_faces_by_embedding` without `match_limit`, so it got the function's default: the 500 faces most similar to the reference, regardless of time.

A read-only run by the maintainer (2026-12-06; *Not recorded in repo*) measured job `1b4f168e`: 1,612 frames, 1,862 face rows and 8 Bianca tags, at threshold 0.5.

| match_limit | Matches | Time range | Lowest similarity | Frames in her scenes |
|---|---|---|---|---|
| 500 | 500 | 11:02–57:58 | 0.751 | 1,086 |
| 1000 | 1,000 | 10:19–1:12:55 | 0.565 | 1,331 |
| none | 1,071 | 10:13–1:12:55 | 0.502 | 1,345 |

- Matches per 10 minutes at 500 were 118/115/130/133/4/0/0, and without a limit 183/195/272/274/61/69/17.
- "Where is Bianca wearing a cap?": nothing after 58 min was among the top 64 CLIP candidates. Without the limit 3 frames were, and 1:12:55 ranked #1.
- "Where is Bianca laughing?": likewise nothing after 58 min. Without the limit 5 were, and 1:10:33 ranked #5.
- Reading all 1,071 rows takes 17 ms. The planner sorts them exactly through the owner/video index, and HNSW is unused.
- PostgREST returns at most 1,000 rows per response, so raising `match_limit` alone silently returns at most 1,000.
- In the function, `LIMIT GREATEST(match_limit, 0)` turns a NULL limit into `LIMIT 0`.

## Decision
`image_embedding_service.face_matches` passes the largest integer as `match_limit`, so the function's `LIMIT` never cuts. It reads the rows through PostgREST in pages of 1,000, ordered by `similarity DESC, image_embedding_id`, until a page comes back empty. The loop stops after 10 pages and logs a warning when it does. Thresholds, padding, reference embeddings and everything after step 1 are unchanged. There is no migration.

## Alternatives considered
- **Raise `match_limit`.** Rejected: the 1,000-row cap truncates silently.
- **A new RPC returning every match in one `jsonb` value, with an exact scan in a materialized CTE as in 028.** One round trip and exact by construction. Not chosen by the maintainer, because it needs a migration for what paging does without one. It remains the fix if the HNSW check below ever fails.
- **Merge the spans in the database.** Rejected: steps 3–4 need each candidate image's own similarity and the unmerged spans for proximity scoring.
- **Rank by the question in the database** (face matches, then scene frames, then CLIP and caption scores in SQL). Deferred: see Consequences.

## Rationale and trade-offs
Step 3 already ranks every frame of the person's scenes and limits only afterwards, so a complete step 1 is all that ranking by the question needs. Paging adds one round trip per 1,000 faces, plus a final empty page that guards against a server cap below the page size. Each page re-runs the function, which is cheap at 17 ms. Because pages are separate queries, two faces of one image with equal similarity can swap pages (same image, same score), and faces written between pages by a backfill can repeat or skip a row; a repeat only duplicates a time span. `match_limit` is the largest int4 because the function's `LIMIT GREATEST(match_limit, 0)` turns NULL into `LIMIT 0`.

## Consequences and limitations
- **Exactness depends on the planner.** An HNSW plan stops at `ef_search` (200) rows without any error. Migration 028 records this happening in production for the CLIP search, which has the same shape. The risk grows with `image_face_presence`, and under a generic plan the limit is unknown.
- **Checks:**
  - **CI:** two Postgres tests on a 3,100-row table. The function returns every match under a custom and a generic plan, and a forced HNSW plan would lose matches on the same data.
  - **Production:** before merge, the function's count must equal an exact count for job `1b4f168e` under both plans; after deploy, `measure_person_face_matches.py` must return every match. Checked 2026-12-06 by the maintainer (*Not recorded in repo*): 1,071 = 1,071 under a custom and a generic plan, and the paged read returned 1,071 distinct rows.
  - If a check fails, or the table grows several-fold, the next step is the exact-scan function (a materialized CTE as in 028) rejected above.
- **Page bound:** 10 pages, i.e. 10,000 faces, ordered strongest first. Hitting the bound is logged, not silent.
- **Cost moves to step 3.** More matches mean more scene frames, and `search_images_within_many` and `search_images_by_caption_within` download a CLIP and a caption vector for each, 100 ids per request. The `person` stage already took 9–10 s for 1,066 frames (visual-diag, 2026-12-05; *Not recorded in repo*). `measure_person_face_matches.py --vectors` measures the bytes and time before and after. **Revisit** with database-side ranking when that stage dominates turn latency.
- **Comparison path:** done in ADR 0008. `backend/services/chat/comparison/appearances.py` now reads every match through `face_matches` at the 0.38 threshold, and loads face vectors for a bounded, time-spread set of images.
- **Bbox-aware frame check:** `image_face_presence.bbox` could mark the matched person in the screenshot the frame check sends, so that "Bianca wearing a cap" isn't confirmed by someone else's cap. Not built. It needs its own `evaluate_frame_check.py` run, because a face box covers a cap but not a phone in the hand.
- More coverage is not visual accuracy: CLIP scores in her scenes are flat (0.24–0.26), so whether late frames get selected and actually show the cap or the laugh must be checked by eye.

## Boundaries
Governs how person-scoped chat retrieval reads face matches. It leaves open the ranking and selection (ADR 0004), the frame check (ADR 0006) and the comparison path (ADR 0008).
