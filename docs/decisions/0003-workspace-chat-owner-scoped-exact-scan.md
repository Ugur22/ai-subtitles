# 0003. Workspace chat is a separate text-only retrieval path over an owner-scoped exact scan

- Status: proposed
- Date: 2026-12-02
- Applies to: `backend/sql/migrations/027_workspace_transcript_search.sql`, `backend/services/chat/workspace.py`, `backend/services/transcript_embedding_service.py` (workspace search), the `scope` branch in `backend/routers/chat.py`

## Context
Chat answers questions about one video (ADR 0002). Users ask questions across their library ("across all my interviews, where did Alex mention the budget?"). Every transcript chunk is already in `transcript_embeddings_v2` under its owner's `user_id`, but the only search RPC (`search_transcript_chunks_by_embedding_v2`, migration 013) filters by one `video_hash`. ADR 0002 lists multi-video retrieval as a reason to revisit it.

Facts that shape the design:
- The table has one global HNSW index (`idx_transcript_v2_embedding_hnsw`). pgvector applies a `WHERE user_id = ...` filter after HNSW has picked its `ef_search` candidates, so a user who owns a small share of the rows can get too few results or none. pgvector 0.8's `hnsw.iterative_scan` mitigates this, but it ties us to that version and still gives approximate recall.
- The leading column of `idx_transcript_v2_owner_model_config_chunk` is `user_id`, so the owner's rows can be read without touching anyone else's.
- The per-video pipeline (screenshots, audio events, summaries, the agent loop, person comparison) depends on one `video_hash` at every stage.

## Decision
Workspace chat has its own retrieval path: one owner-scoped SQL function (`search_workspace_transcript_chunks`) does an exact cosine scan over the owner's chunks, joined to the owner's newest completed job for each video, with a cap per video. `services/chat/workspace.py` then builds a text-only prompt in which each video gets a label (`V1`, `V2`, ...). Per-video chat is unchanged and remains governed by ADR 0002.

## Alternatives considered
- **Global HNSW index with a user filter.** Rejected for v1: recall for small users is unpredictable, as described above.
- **A partial or partitioned HNSW index per user.** Indexes would grow with the number of users and need DDL at signup. Too heavy for the current scale.
- **Calling the per-video RPC once per video.** N round trips. The rankings from separate calls can't be compared fairly against a shared top-k, and the cost still grows with the size of the library.
- **Making the full per-video pipeline workspace-aware.** Screenshots, audio events, summaries and the comparison handler are all keyed per video. That is a large, Sensitive rewrite with no clear benefit for text questions.
- **Resolving `job_id` and `filename` in Python after the search.** Chunks that are orphaned or belong to an incomplete job would take top-k slots, so the search would return fewer than k results and need a second query.

## Rationale and trade-offs
Ownership stays in one SQL function, which offline string tests and a two-user Postgres test check. Only the owner's rows are read. Ranking uses narrow `(id, video_hash, distance)` tuples, and the chunk text is joined back after the LIMIT, so the sort does not carry text.

Costs:
- Latency grows linearly with the owner's chunk count, at roughly 400 chunks per hour of media with `chunk_size_3`.
- Workspace answers drop the lexical half of ADR 0002's semantic plus lexical retrieval, and the neighbour expansion. That is a known loss of quality for exact names and rare keywords.
- Workspace answers do not use screenshots, audio events or summaries.

## Consequences and limitations
- Videos whose transcripts were never indexed are not searched. Indexing still happens on first chat, so the response reports how many completed videos are not indexed (`workspace_transcript_index_coverage`) instead of skipping them silently. Indexing at job completion is a follow-up.
- **Revisit** when one owner holds more than about 200k chunks (roughly 500 hours of media), or when workspace search p95 latency exceeds 1.5 s. Options then: `hnsw.iterative_scan` once the pgvector version allows it, or an index per owner.
- Speaker filtering across videos was left out: diarization labels such as `SPEAKER_00` refer to different people in different videos. Names that were enrolled or renamed are in the chunk text that the prompt shows.

## Boundaries
This ADR governs how workspace chat retrieves and cites transcript text. It does not decide indexing at job completion, workspace retrieval of visuals or audio events, or sharing across users.
