# 0005. Chat screenshot search uses SigLIP from a per-model vector table, with CLIP kept as the fallback

- Status: proposed
- Date: 2026-12-03
- Applies to: `backend/sql/migrations/029_visual_embeddings_per_model.sql`, `backend/services/visual_encoder.py`, screenshot indexing and search in `backend/services/image_embedding_service.py`, `backend/services/chat/visual_retrieval.py`
- Narrows: 0004, where it names CLIP as the image model for search and fusion

## Context
Per-video chat ranks screenshots by text-image similarity (ADR 0004). Since #199 that has been CLIP ViT-B/32 (`clip-ViT-B-32`, 512-d, in `image_embeddings.embedding`). On La Casa de Papel S01E09 (698 frames, 7 questions with known moments, 2 absent ones), `backend/evals/compare_visual_models.py` measured:
- **Precision in the 6 shown,** with the production selection at λ = 1.0 (#207): SigLIP-base 0.79, CLIP 0.64. Recall was 1.0 for both.
- **Raw top 6:** SigLIP 0.74 vs CLIP 0.69. Recall 0.86 vs 1.0. MRR 0.80 vs 0.89.
- **Separation:** top scores for absent questions were 0.04-0.06 under SigLIP, against 0.09-0.18 for present ones. Under CLIP they were 0.2485 vs 0.2664.

This is one video. The measurement ranks raw similarities without the production calibration or caption fusion, which must be rechecked before search switches.

## Decision
Chat screenshot search uses `google/siglip-base-patch16-224` (768-d, `transformers.SiglipModel`, supported by the pinned transformers 4.38.2).
- **Storage.** Vectors live in `image_visual_embeddings`, one row per frame and model, tied to the owner's frame. The CLIP vectors stay, and all existing CLIP paths keep working.
- **Per-video switch.** A video is searched with SigLIP only when `visual_embedding_coverage` reports at least 95% of its frames embedded. Any SigLIP failure falls back to CLIP.
- **Two settings.** One selects the model for search (`clip` switches back without a deploy). Indexing is a separate setting, so switching search back doesn't open coverage gaps.

## Alternatives considered
- **Keep CLIP only.** It loses about 0.15 precision on the measured video, and it separates absent questions worse, which weak-evidence handling needs.
- **SigLIP so400m (1152-d).** Not measured. It is about 4 times the size, which costs more memory on the 8 GiB Service and a slower cold start.
- **SigLIP 2.** Needs transformers ≥ 4.49. Requirements pin 4.38.2 after an unpinned bump broke the build.
- **Replacing the CLIP column in `image_embeddings`.** It would remove CLIP, which the user asked to keep, and leave no fallback.
- **Rank fusion instead of mapping SigLIP onto the CLIP scale.** It would mean retuning the caption fusion, the face-tag score and the hybrid weights, all of which are on the CLIP scale.

## Rationale and trade-offs
A per-model table makes the model a row attribute, so a later model needs no new column, and owner scoping stays in SQL as for 028. Coverage gating lets the backfill switch videos one by one.

Costs:
- about 0.8 GB more in the image
- the text tower on every Service instance, with the vision tower only where frames are encoded
- a one-time CPU backfill (about 6.4k frames)
- 768 floats per frame stored a second time

## Consequences and limitations
- Every path that indexes frames must also write SigLIP vectors (`index_video_images`), or a video's coverage drops below the switch.
- Rolling back 029 deletes the SigLIP vectors. The backfill regenerates them.
- **Revisit** if a second video does not show SigLIP ahead with the production scoring, or if Service memory or latency becomes a limit.

## Boundaries
Governs which image-text model ranks screenshots for chat, and how its vectors are stored and switched. It leaves open the selection logic (ADR 0004), face recognition, and captions.
