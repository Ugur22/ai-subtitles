# 0008. The comparison path reads every face match, and loads face vectors for a bounded, time-spread set

- Status: proposed
- Date: 2026-12-06
- Applies to: `_load_person_appearances` and `_load_comparison_presence_rows` in `backend/services/chat/comparison/appearances.py`, `backend/evals/measure_person_face_matches.py --threshold`
- Extends: 0007 (its "Comparison path" follow-up)

## Context
Chat comparisons ("how does Bianca look at the start vs the end", the frame swap endpoint) load a person's appearances in `_load_person_appearances`. It called `match_faces_by_embedding` with `match_limit` 500 at `FACE_PRESENCE_COMPARISON_THRESHOLD` (0.38). That keeps the 500 strongest faces, and on a long film the later scenes match more weakly, so they were lost: the bug ADR 0007 fixed for person-scoped retrieval (on job `1b4f168e`, 500 matches at 0.5 stopped at 57:58 of a 1:12:55 film).

After the RPC, the path loaded for every matched image its `image_embeddings` row (one CLIP vector) and its `image_face_presence` rows (face vectors), 8 ids per request and 2 requests per batch, one after another. It then kept all confident images (>= `FACE_PRESENCE_SIMILARITY_THRESHOLD`, 0.5) and the 15 strongest faint ones, and threw the rest away. Bianca has 1,071 face matches at 0.5, so at 0.38 there are about 1,100–1,600 images (*estimate*; `--threshold 0.38` measures it). Loading them all this way is about 400 sequential requests carrying vectors, against at most 126 at the 500 cut.

The consumers (`comparison/state_pairs.py`, `comparison/handler.py`, the swap endpoint in `routers/chat.py`) take at most the 200 strongest appearances, except two: the query-aware pair scores every appearance's scene vector against the named states ("with a cap" / "without"), and the two-person pair needs frames of both people within 2 s of each other.

## Decision
- The path reads every match through `image_embedding_service.face_matches` (ADR 0007's paging), keeps the strongest face per image, and applies the confident-plus-15-faint guardrail **before** loading any row. The RPC similarity is the same cosine the old code recomputed locally, so the guardrail selects the same images.
- Every selected image becomes an appearance. Its `image_embeddings` row (scene vector, screenshot, times) loads 100 ids per request, as `search_images_within_many` does.
- Face rows (face vector and bbox) load, 8 ids per request, for at most 400 images: the 200 strongest, which covers every top-N cut downstream, then picks taken in turn from 40 equal-time buckets of the person's time range, strongest first. Ties break on `image_embedding_id`, so a reload (the swap endpoint) picks the same set.
- Appearances outside those 400 carry the match similarity, no face vector and no bbox, as face-tag appearances already may.

## Alternatives considered
- **Load face rows for every image.** Rejected: up to ~400 sequential requests per person for vectors that are used only in the top 30–200 and for the bbox of shown frames.
- **Load them concurrently.** Rejected: more load on Supabase, Cloudflare and the executor threads, and the 8-id batches stay.
- **Cap appearances at the 400 strongest.** Rejected: it brings the original bug back, because the late scenes are the weak ones.
- **Cap appearances at 400 spread over time.** Rejected (advisor, A1/A2): the query-aware pair would miss the one frame that shows the named state, and capping each person on their own drops frames the two people share.

## Rationale and trade-offs
Only face rows are heavy, and they matter only for the frames that can become a pair or a timeline pick. Scene vectors are small enough to load for every image in ~12 requests. A time-spread fill keeps face vectors and bboxes on late scenes for the timeline strip and the query-aware pair.

## Consequences and limitations
- **Requests per person:** about `images/100` image requests plus at most 50 face requests (400/8), down from up to 126 at the 500 cut and 400 without one.
- **Faint frames:** with more than 400 confident images, the 15 faint ones are still appearances but may lose their face vectors.
- **A pair outside the 400** (query-aware or the early/late cross pair) is shown without a bbox, and its face distance counts as 0 in `_state_pair_score`.
- **HNSW exactness at 0.38** is not verified in production: ADR 0007's exact-count check ran at 0.5. Repeat it at 0.38 under a custom and a generic plan, and run `measure_person_face_matches.py --threshold 0.38`.
- **Revisit** if the image requests dominate a comparison turn, or with ADR 0007's database-side ranking.

## Boundaries
Governs which face matches and rows the comparison path loads. It leaves open how pairs and the timeline are chosen (`state_pairs.py`, `handler.py`) and person-scoped retrieval (ADR 0007).
