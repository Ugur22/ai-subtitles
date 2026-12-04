# 0005. SigLIP for chat screenshot search: built behind switches, paused after a second episode

- Status: proposed
- Date: 2026-12-03 (paused 2026-12-04)
- Applies to: `backend/sql/migrations/029_visual_embeddings_per_model.sql`, `backend/sql/migrations/030_visual_search_combined.sql`, `backend/services/visual_encoder.py`, screenshot indexing and search in `backend/services/image_embedding_service.py`, `backend/services/chat/visual_retrieval.py`, `VISUAL_*` settings in `backend/config.py`
- Narrows: 0004, where it names CLIP as the image model for search and fusion

## Context
Per-video chat ranks screenshots by text-image similarity (ADR 0004). Since #199 that has been CLIP ViT-B/32 (`clip-ViT-B-32`, 512-d, in `image_embeddings.embedding`). `backend/evals/compare_visual_models.py` compared it with `google/siglip-base-patch16-224` (768-d) and with a combination of the two: CLIP's score averaged 50/50 with SigLIP's score mapped onto the CLIP scale (`visual_encoder.on_clip_scale`, `0.212 + 0.54 × score`).

The cases are two La Casa de Papel episodes, with every expected window checked by eye. Precision in the 6 frames shown, with the production selection at λ = 1.0 (#207):

| | CLIP | SigLIP | CLIP+SigLIP |
|---|---|---|---|
| S01E09 (9 cases) | 0.64 | 0.71 | 0.79 |
| S01E05 | 0.71 | 0.54 | 0.62 |
| average | 0.68 | 0.63 | 0.70 |

An earlier S01E09 run gave SigLIP 0.79. That run had answer-key windows missing for frames that did show the asked-for thing, and the table above uses the corrected windows.

Across both episodes:
- **Two things in one frame** fails under SigLIP: "jumpsuits and money" (E09 P2) and "police car" picked as officers without a car (E05 P4). The combination only partly repairs it.
- **"Not in the video" can't be told from the top score** by any of the three models. On E05 the margins were under 0.004, and frames matching half of a two-part question outscore real hits.
- **No model tells a pistol from a rifle.**

## Decision
The SigLIP transition is paused. Chat screenshot search stays on CLIP.
- **Kept in place,** so it can resume without new schema work:
  - the per-model vector table (029) and the vectors already stored
  - the combined search function (030), which nothing calls
  - the encoder and the indexing step
  - the settings
- **SigLIP indexing is off by default** (`VISUAL_EMBEDDING_INDEXING = False`). Indexing runs in the GPU worker Job. Re-enabling it durably means changing that default in code, or adding the variable to `infra/scripts/deploy_image.sh` (owner-only). An env var set with `gcloud ... --update-env-vars` lasts only until the next deploy, because the deploy replaces every env var.
- **Not built:** chat calling the combined search (slice 5b), and the backfill of existing videos.

The next step for visual answers is the caption-based evidence check (ADR 0004). It addresses both weak spots above, which a different image-text model did not.

## Alternatives considered
- **Switch to the combined score anyway.** It's 0.02 ahead of CLIP on average and 0.09 behind on E05. On 7-9 cases per episode that is within noise, and it costs a SigLIP text model on every Service instance and an encoding per question.
- **Switch to SigLIP alone.** It's behind CLIP on average (0.63 vs 0.68).
- **Revert 029, 030 and the encoder.** That gives up the measurement setup and the stored vectors, for a small saving: 030 is additive and nothing calls it.
- **SigLIP so400m or SigLIP 2.** Not measured. so400m is about 4 times the size. SigLIP 2 needs transformers ≥ 4.49, and requirements pin 4.38.2.

## Rationale and trade-offs
A per-model table makes the model a row attribute, so a later model needs no new column, and owner scoping stays in SQL as for 028. Keeping it costs little while paused.

Costs while paused:
- about 0.8 GB of SigLIP weights in the image, used by neither indexing nor search, kept so re-enabling needs no rebuild
- the vectors already stored, 768 floats per frame for the videos indexed between #213 and the pause
- `VISUAL_EMBEDDING_COVERAGE_MIN` is not read by any code until search can switch

## Consequences and limitations
- **Coverage only drifts down during the pause.** Videos indexed with indexing off get no SigLIP vectors, and deleting or reindexing frames removes theirs (`ON DELETE CASCADE`). Re-enabling indexing only covers future jobs. Switching search later therefore needs the backfill of every video first, not as an optional step.
- Rolling back 029 deletes the stored SigLIP vectors. Rolling back 030 removes only the unused function.
- **Revisit** when the caption check is in place and a third, different kind of video shows a clear gain (more than 0.05 in the shown 6) for SigLIP or the combination with the production scoring. Also revisit if a newer model (SigLIP 2, after a transformers upgrade) is worth measuring.

## Boundaries
Governs which image-text model ranks screenshots for chat, and how its vectors are stored and switched. It leaves open the selection logic and the evidence check (ADR 0004), face recognition, and captions.
