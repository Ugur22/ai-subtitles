# 0009. Rank the person's scene frames by the question in the database

- Status: proposed
- Date: 2026-12-06
- Applies to: `backend/sql/migrations/032_person_scene_ranking.sql`, the person stage and the scene follow-ups (`_ranked_images_in_ranges`) in `backend/services/chat/visual_retrieval.py`, `search_images_within_many` and `search_images_by_caption_within` in `backend/services/image_embedding_service.py`
- Supersedes: the deferred "Rank by the question in the database" item of 0007 (0007 itself stays as it is)

## Context
For a question that names a tagged person, step 3 of ADR 0007 ranks every frame in the person's padded scenes by CLIP and caption similarity. `search_images_within_many` and `search_images_by_caption_within` did that by downloading each frame's CLIP vector (512 floats) and caption vector (384 floats) as JSON, 100 ids per request, and scoring them with numpy.

Production `[visual-diag]` for "Where is Bianca laughing?" (v0.1.49, revision 00150, 2026-12-06; *Not recorded in repo*):
- 1,510 scene frames. `person` took 13.9 s, and `person.searches` 11.3 s of that.
- `person.clip.download` took 10.7 s and `person.caption.download` 6.8 s, run in parallel. Encoding, parsing and scoring took under 0.6 s.
- The same CLIP download from the maintainer's Mac took 3.0 s for 8.9 MB of JSON.

ADR 0007 deferred database-side ranking until this stage dominated turn latency. It now does.

## Decision
Migration 032 adds `rank_image_ids_by_clip` and `rank_image_ids_by_caption`. Each takes the owner, the video, the candidate frame ids and the query vector(s), computes the same cosine similarities over the same columns in an exact scan, and returns the top rows per query with the frame's metadata, never its vectors. Python keeps fusion, hybrid scoring and selection, and falls back to the download path when a call fails.

## Alternatives considered
- **Take the spans instead of the ids.** It would save the 60 KB request body and the `frame_times` read (0.8 s), but `_within_spans` would have to be re-implemented in SQL, and the candidate set would no longer be identical by construction. It is a later step if `person.scene_frames` starts to dominate.
- **One call per query variant, with `vector(512)` parameters.** Up to 6 round trips. One call takes all variants as a JSON array, because how PostgREST maps a JSON array of arrays to `vector[]` is unverified.
- **Return only ids and scores.** The caller would need a second request for the metadata of the at most 1,000 frames it formats. The extra columns are narrow, and the vectors were the cost.
- **An HNSW or per-video index.** Rejected for the reasons in 0004 and 0007: an `ORDER BY distance LIMIT` plan stops at `ef_search` with no error.

## Rationale and trade-offs
- Moving the arithmetic to the data removes about 11 MB of JSON per question. The scan itself is about 1,500 × 6 dot products.
- The scores keep the same definition, `1 - cosine distance`. Frames with a missing or all-zero vector are skipped, as before. The caption scan counts only `caption_embedding_model = TEXT_EMBEDDING_MODEL`.
- pgvector accumulates in float4, so scores can differ from numpy's by about 1e-6. Frames whose scores are that close can swap places at the cut-off. The old order among ties was already arbitrary, because it was the row order of an `.in_()` response; ties now break by id.
- Caps: a response holds at most 1,000 rows, the PostgREST cap. That allows up to 8 queries, each with at most 1,000 divided by the number of queries rows, and 5,000 ids per call. The caller uses the database path only when its request fits, and otherwise the old path, so no cap truncates silently.

## Consequences and limitations
- **Exactness depends on the planner never using HNSW.** The functions have no `ORDER BY ... LIMIT`: they read the table once into a materialized CTE and rank its rows with `row_number()`. A Postgres test runs on 3,100 rows with the production HNSW indexes present. It checks the result against a brute-force reference under a custom and a generic plan, and a control shows that an HNSW plan loses frames on the same data.
- **Fallback.** Until 032 is applied, or whenever a call fails, the person stage uses the download path. That costs one failed call, and `[visual-diag]` records which path ran and why.
- **Scene follow-ups** use the same path, because `search_images_within` delegates to `search_images_within_many`. Their ids come from `get_images_in_range`, which is already scoped to the owner. When they rank more than 120 frames (they rank up to 200), they hit the cap and use the download path. They pass no diagnostics callback, so `[visual-diag]` doesn't show which path ran for them.
- **Revisit** when a person's scenes exceed 5,000 frames, or when `person.scene_frames` dominates. The next step is then the span-based variant rejected above.

## Boundaries
Governs how the person stage scores its candidate frames. Consistent with ADR 0002: in-house retrieval on pgvector, with no new dependency. Keeps the exact-scan rule of ADR 0004. Leaves open how face matches are read (ADR 0007), fusion and selection (ADR 0004), and the frame check (ADR 0006).
