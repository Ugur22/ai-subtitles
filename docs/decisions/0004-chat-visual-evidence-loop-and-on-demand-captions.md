# 0004. Per-video screenshot retrieval: exact scan, diverse selection, a bounded evidence loop and chat captions

- Status: proposed
- Date: 2026-12-03
- Applies to: `backend/services/chat/visual_retrieval.py`, `backend/services/chat/visual_diagnostics.py`, the screenshot search in `backend/services/image_embedding_service.py`, `backend/sql/migrations/028_visual_search_exact_scan.sql` and the chat-caption migration that follows it (the next free number; 029 went to ADR 0005)

## Context
A video has 1,400-1,700 indexed screenshots (CLIP ViT-B-32 vectors in `image_embeddings`), and ingest captions at most `CAPTION_MAX_FRAMES` (300) of them (`config.py`, migration 026). Chat questions about specific scenes, silent ones especially, kept getting the same few frames. The code shows why:
- Each query variant returned 6 CLIP frames (`visual_retrieval.py`, `per_variant_results`), so about 12-18 candidates were scored out of ~1,500.
- `search_images_by_embedding` (009) filters by owner and video after ordering by distance, and `image_embeddings` has a global HNSW index (`image_embeddings_schema.sql`). When the planner uses it, the filter runs after HNSW has picked its candidates across all videos, the problem ADR 0003 describes for transcripts. Not yet confirmed with `EXPLAIN` in production.
- Fusion took `max(clip, calibrated caption)`, which favours captioned frames. Diversity was a 4 s gap, so the picks could all come from one shot. Scene follow-ups sampled frames evenly and ignored the question.
- The agent loop (ADR 0002) has no visual search and skips visual-only questions.

ADR 0002 (accepted) bounds the chat agent loop: `MAX_ROUNDS = 4`, `MAX_CALLS_PER_ROUND = 4`, 12 s.

## Decision
Per-video screenshot retrieval:
- Searches every frame of the owner's video exactly, through the owner-scoped SQL functions in 028.
- Fuses CLIP and caption evidence by rank instead of max.
- Selects frames with maximal marginal relevance over the stored CLIP vectors plus a time penalty.
- When the selected frames don't support the question, runs a deterministic, bounded evidence loop inside `visual_retrieval.py`, with no LLM call. It tries reformulated variants, neighbouring frames and frames not yet inspected.
- May caption a few uncaptioned candidates on demand, with the ingest caption provider and prompt and the user's saved key. Chat captions are neutral descriptions, stored and reused like ingest captions, and never the answer to one question. Their budget is separate from the ingest cap: 4 per turn, 200 per video on top of the ingest cap, 300 per user per day (user's decision). It is enforced inside the claim function and counted in an append-only usage table (a later migration).

## Alternatives considered
- **Global HNSW with the owner filter, or `hnsw.iterative_scan`.** Rejected for the reasons in ADR 0003: recall depends on the video's share of the table, and iterative scan ties us to pgvector 0.8.
- **Returning vectors from the search for MMR.** Rejected: about 6 KB of JSON per vector makes every turn carry megabytes. Vectors come from a by-ids lookup capped at 64.
- **A vision-LLM check of each frame against the question.** Rejected by the user: one call per question, nothing reusable. Stored captions serve as the evidence instead.
- **One caption budget shared with ingest.** Rejected by the user: chat captions would eat the even coverage that 026 gives.
- **Putting the visual search in the agent loop.** Rejected: the loop runs only with a ready summary and not for visual-only questions, the questions that need it most.

## Rationale and trade-offs
Exact scans keep owner scoping in SQL, where offline string tests, a two-owner Postgres test and mutation controls check it. Selection gets more distinct moments without randomness. The loop costs nothing extra when the first round is enough.

Worst case per chat turn, which binds even if a later change adds a visual tool to the agent loop (that tool must draw from the same per-turn budget rather than get its own):
- 3 evidence rounds × at most 6 query variants = 18 exact scans
- 3 caption searches
- 3 by-ids vector lookups of at most 64 frames each
- 4 vision caption calls
- a 6 s time budget

ADR 0002's 12 s loop budget still governs the agent's own lookups.

Costs: each scan is linear in the video's frame count (~1,700 × 512 floats, milliseconds). Chat captions spend the user's key, and a turn that captions waits for the calls.

## Consequences and limitations
- The caption budgets, the claim-by-ids function and the usage table come with a later migration (029 went to ADR 0005). Until it ships, chat never captions.
- **Revisit** when a video exceeds ~5,000 frames or the p95 of an exact scan exceeds 300 ms (the `[visual-diag]` log line records stage timings). Options then: one scan taking an array of query vectors, or a per-video index.
- Excluding frames already shown needs the client to send them back, which is an additive request field.

## Boundaries
Governs how per-video chat finds, ranks and enriches screenshots. Leaves open ingest captioning (026), workspace chat (ADR 0003), face recognition and the answer prompt.
