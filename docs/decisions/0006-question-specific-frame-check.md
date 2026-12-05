# 0006. A question-specific yes/no vision check on the top chat screenshots

- Status: proposed
- Date: 2026-12-05
- Applies to: `backend/services/chat/frame_check.py`, the frame check in `backend/services/chat/visual_retrieval.py`, `vision_reply` in `backend/llm_providers.py`, `backend/sql/migrations/031_chat_vision_budget.sql`, `backend/evals/evaluate_frame_check.py`
- Narrows: 0004 (its rejected alternative "a vision-LLM check of each frame against the question", and its chat caption budget, which the check now shares)

## Context
Hand-checked on two episodes (La Casa de Papel S01E05 and S01E09, 9 cases each; the cases and results are kept on the maintainer's machine, not in the repo):
- With CLIP and the production selection at λ=1.0, precision@6 is 0.71 on E05 and 0.64 on E09. Recall is 1.00: the right frames are among CLIP's candidates. What fails is the ordering and the verification.
- Two things in one frame fail. "Show me the police car" returns officers without a car. "The people in red jumpsuits with the money" returns jumpsuits without money.
- Scores can't tell when something is absent. Absent questions score as high as real hits (margin under 0.004); on E05 an absent question has the highest top score of all 9 cases (0.319).
- Neither model tells a pistol from a rifle.
- These ideas were measured and rejected: SigLIP and the combined CLIP+SigLIP ranking (ADR 0005, paused in #216), and splitting the question and scoring a frame by its weakest part (#217, reverted in #218).
- Captions don't cover every video. S01E05 was uploaded with `caption_frames: false` and has none.

ADR 0004 rejected a per-frame vision check because it costs one call per question and leaves nothing reusable. Its stored, neutral chat captions were never built: the budget migration was deferred when 029 went to ADR 0005.

## Decision
The maintainer decided on 2026-12-04. Per-video chat now asks the video's caption model a yes/no question about up to 4 of the frames it is about to show: does the frame show what the viewer asked to see? The call uses the owner's saved key for the ingest caption provider (`resolve_caption_provider` on the job's params), and no other provider is added.
- **Which frames:** the top 4 by score of the selection, after CLIP and caption fusion and the diversity step.
- **Yes:** the frame moves to the front. **No:** the frame is dropped, and its slot is refilled from the next frames in selection order, never with a frame that was checked and answered no.
- **Not found:** when all 4 come back a definite no, chat shows no screenshots and answers that it did not find the thing in the frames it checked. It never says the thing is not in the video.
- **Unclear answers:** a timeout, an unclear reply, fewer than 4 candidates, no key or a failed claim leave the turn on today's ranking. So does any check that is not a definite answer.
- **Not stored:** check answers aren't stored, so asking the same question again pays again.
- **One budget:** checks and ADR 0004's neutral chat captions share it. A turn makes at most 4 vision calls, checks first, and neutral captions get only what is left (the maintainer's choice). Captions remain stored and reused, and are counted apart from the ingest cap.

Migration 031 claims a turn's calls in one owner-scoped transaction and clamps every limit in SQL:
- 4 calls per turn.
- 300 calls per user in any rolling 24 hours, checks and captions together.
- 200 chat captions per video.

These limits also bind any later agent tool that looks at frames: it draws from the same claim.

## Alternatives considered
- **A second image-text model, a combination of models, or splitting the question.** Measured and rejected (see Context).
- **Calibrating a score threshold for "not in the video".** Rejected: absent and present cases overlap within 0.004.
- **Separate budgets: 4 captions plus 4 checks per turn.** Rejected by the maintainer: it doubles the cost of a turn.
- **One combined call returning a neutral caption and a yes/no answer.** Rejected: the model sees the question, which can bias the stored caption, and ADR 0004 requires chat captions to be neutral.
- **Checking CLIP's raw top 4 instead of the fused, diverse selection.** Rejected by the maintainer: near-duplicate frames would use up the 4 checks on one moment.
- **Saying "not in the video" when every check is no.** Rejected by the maintainer: 4 checked frames out of about 1,500 can't prove that.

## Rationale and trade-offs
CLIP already finds the right frames, so the problem is ordering and verification. A yes/no question about a few candidates fixes the ordering and can say "not found", which no similarity score can. Requiring 4 definite no answers keeps an unreliable negative from hiding real hits (the pistol/rifle confusion). Frames at selection ranks 5 and beyond are never checked: the eval reports how many correct frames sit at ranks 5–10, to show whether 4 checks are enough.

## Consequences and limitations
- **Calls per turn, worst case:** 1 claim RPC, at most 4 vision calls (single attempt, no retry), and 1 release RPC.
- **Latency:** the checks run in parallel under their own limit, `CHAT_FRAME_CHECK_TIMEOUT_SECONDS` (6 s), after retrieval. A visual turn's worst case is ADR 0004's retrieval stages plus 6 s. A check that misses the deadline counts as unclear.
- **Cost per question:** 4 calls to the caption model, each one screenshot plus about 100 prompt tokens, with at most 64 output tokens. The image token count depends on the provider and model; *Not recorded*. `evaluate_frame_check.py` reports the tokens actually used and the cost at the prices you pass in.
- **Ingest cap:** frames chat claims for a caption are marked `caption_origin = 'chat'`, and ingest's count leaves them out. A frame chat claimed and then failed to caption stays marked, so ingest can caption up to 200 extra frames per video that its cap does not count (bounded by the per-video chat caption limit). Released frames go back to `ingest`.
- **Revisit** when the eval on a third kind of video shows a false "not found" on a present case, or many correct frames at ranks 5–10. Options then: check more frames per turn, or check in two waves.

## Boundaries
Governs which frames chat checks with a vision call, what the answers do to the selection, the per-turn vision budget and how "not found" is worded. It leaves open the candidate search and fusion (ADR 0004, ADR 0005), ingest captioning (026) and the answer prompt beyond the not-found wording.
