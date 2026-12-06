# Architecture decisions

An ADR records one significant decision, so a later session can recover why the system is built this way and doesn't reverse it by accident. Read the index below, then open only the ADRs whose "Applies to" matches the files you plan to touch.

## When to write one
- Choosing or replacing a framework, data store, queue, LLM or model provider, runtime or deployment target.
- Changing how jobs flow, how agents are confined or reviewed, or a public API or data-model contract.
- Reversing or narrowing an accepted ADR: write a superseding one.
- Any other choice that is costly to reverse and had a real alternative.

Not for routine implementation, naming, refactors inside a module, or anything a small PR can undo. Rules that tests or ratchets enforce belong in `.claude/rules/` and the tests, not here.

## Rules
- Files are `NNNN-short-title.md`, numbered in order and never renumbered. Add the index row in the same PR.
- Status is `proposed`, `accepted`, `rejected` or `superseded by NNNN`. Agents write `proposed`; only the maintainer sets `accepted` or `rejected`.
- A `proposed` ADR is context, not a constraint: read it if it applies, but only an accepted one binds.
- An accepted ADR changes only its Status line. Reversing it takes a new ADR that names it under Supersedes; when that one is accepted, the old one becomes `superseded by NNNN`.
- Code does not contradict an accepted ADR. A task that would has to stop and surface the conflict (see `CLAUDE.md`, Architecture decisions), never resolve it silently.
- Facts cite evidence: a file, commit or doc. Rationale that is recorded nowhere is marked *Inferred*, and what can't be established is marked *Not recorded*. Never invent history or alternatives.
- About one page. Link code instead of copying it.

## Template
```markdown
# NNNN. Title

- Status: proposed
- Date: YYYY-MM-DD
- Applies to: paths or modules this governs
- Supersedes: NNNN (omit when none)

## Context
The problem and the forces at play: facts with evidence.

## Decision
One or two sentences.

## Alternatives considered
Real options only, each with why it lost.

## Rationale and trade-offs
Why this option, and what it costs.

## Consequences and limitations
Downsides, follow-up work, and what would make us revisit it.

## Boundaries
What this decision governs, and what it leaves open.
```

## Index
| ADR | Decision | Status | Applies to |
|---|---|---|---|
| [0001](0001-agent-isolation-and-independent-review.md) | Autonomous agents run in an isolated container; the owner keeps merge, guard paths and production; risk tiers decide review | accepted | `bin/agent`, `tools/agent-container/`, `tools/policy/`, `tools/harness/`, `.github/`, `.claude/`, `.agents/`, `CLAUDE.md`, `GEMINI.md` |
| [0002](0002-custom-multimodal-retrieval-and-bounded-chat-agent.md) | Chat uses in-house per-modality retrieval on pgvector, a bounded tool-lookup loop and httpx providers, with no LLM framework | accepted | `backend/services/chat/`, `backend/llm_providers.py`, `backend/routers/chat.py` |
| [0003](0003-workspace-chat-owner-scoped-exact-scan.md) | Workspace (cross-video) chat is a separate text-only path over an owner-scoped exact-scan RPC, with per-video caps and `V1`-style citations | proposed | `backend/sql/migrations/027_workspace_transcript_search.sql`, `backend/services/chat/workspace.py`, workspace search in `backend/services/transcript_embedding_service.py` and `backend/routers/chat.py` |
| [0004](0004-chat-visual-evidence-loop-and-on-demand-captions.md) | Per-video screenshot retrieval scans the owner's frames exactly, fuses CLIP and caption evidence by rank, selects diverse frames, runs a bounded evidence loop and may caption frames on demand within separate SQL-enforced budgets | proposed | `backend/services/chat/visual_retrieval.py`, `backend/services/chat/visual_diagnostics.py`, screenshot search in `backend/services/image_embedding_service.py`, migration 028 and the chat-caption migration |
| [0005](0005-siglip-for-chat-screenshot-search.md) | SigLIP for chat screenshot search: per-model vector table (029) and combined CLIP+SigLIP search (030) built behind switches, then paused after a second episode showed no clear gain; search stays on CLIP and SigLIP indexing is off by default | proposed | `backend/sql/migrations/029_visual_embeddings_per_model.sql`, `backend/sql/migrations/030_visual_search_combined.sql`, `backend/services/visual_encoder.py`, screenshot indexing and search in `backend/services/image_embedding_service.py`, `backend/services/chat/visual_retrieval.py`, `VISUAL_*` settings in `backend/config.py` |
| [0006](0006-question-specific-frame-check.md) | Chat asks the video's caption model a yes/no question about the top 4 selected screenshots on the owner's key; yes moves a frame up, no drops it, four definite no answers mean "not found in the frames I checked"; checks and neutral chat captions share one SQL-enforced budget (migration 031) | accepted | `backend/services/chat/frame_check.py`, the frame check in `backend/services/chat/visual_retrieval.py`, `vision_reply` in `backend/llm_providers.py`, `backend/sql/migrations/031_chat_vision_budget.sql`, `backend/evals/evaluate_frame_check.py` |
| [0007](0007-complete-identity-matching-for-person-retrieval.md) | Person-scoped chat retrieval reads every face match (largest `match_limit`, deterministic `.range()` pages, 10-page bound with a warning) before ranking by the question; no migration | proposed | `face_matches` in `backend/services/image_embedding_service.py`, `_load_face_presence` in `backend/services/chat/visual_retrieval.py`, `match_faces_by_embedding` (009), `backend/evals/measure_person_face_matches.py` |
| [0008](0008-comparison-path-face-row-selection.md) | The chat comparison path reads every face match at 0.38, applies the confident-plus-15-faint guardrail before loading rows, loads scene rows for every image and face rows for at most 400 (the 200 strongest, then time-spread picks) | proposed | `_load_person_appearances` in `backend/services/chat/comparison/appearances.py`, `backend/evals/measure_person_face_matches.py` |
| [0009](0009-rank-person-scene-frames-in-the-database.md) | The person stage ranks its scene frames by CLIP and caption similarity in Postgres (migration 032: owner-scoped exact scan over the given ids, top rows per query without vectors), with the download path as fallback; supersedes 0007's deferred item | proposed | `backend/sql/migrations/032_person_scene_ranking.sql`, the person stage in `backend/services/chat/visual_retrieval.py`, `search_images_within_many` and `search_images_by_caption_within` in `backend/services/image_embedding_service.py` |
