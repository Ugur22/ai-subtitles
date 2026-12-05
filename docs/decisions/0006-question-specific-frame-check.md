# 0006. A question-specific yes/no vision check on the top chat screenshots

- Status: proposed
- Date: 2026-12-05
- Applies to: `backend/services/chat/frame_check.py`, the frame check in `backend/services/chat/visual_retrieval.py`, `vision_reply` in `backend/llm_providers.py`, `backend/sql/migrations/031_chat_vision_budget.sql`, `backend/evals/evaluate_frame_check.py`
- Narrows: 0004 (its rejected alternative "a vision-LLM check of each frame against the question", and its chat caption budget, which the check now shares)

## Context
Hand-checked on two episodes (La Casa de Papel S01E05 and S01E09, 9 cases each). The figures below are *Not recorded in repo*: the cases and results live on the maintainer's machine, and the eval added in the follow-up PR (`evaluate_frame_check.py`) is meant to reproduce them there.
- With CLIP and the production selection at λ=1.0, precision@6 is 0.71 on E05 and 0.64 on E09. Recall is 1.00: the right frames are among CLIP's candidates. What fails is the ordering and the verification.
- Two things in one frame fail. "Show me the police car" returns officers without a car. "The people in red jumpsuits with the money" returns jumpsuits without money.
- Scores can't tell when something is absent. Absent questions score as high as real hits (margin under 0.004); on E05 an absent question has the highest top score of all 9 cases (0.319).
- Neither model tells a pistol from a rifle.
- These ideas were measured and rejected: SigLIP and the combined CLIP+SigLIP ranking (ADR 0005, paused in #216), and splitting the question and scoring a frame by its weakest part (#217, reverted in #218).
- Captions don't cover every video. S01E05 was uploaded with `caption_frames: false` and has none.

ADR 0004 rejected a per-frame vision check because it costs one call per question and leaves nothing reusable. Its stored, neutral chat captions were never built: the budget migration was deferred when 029 went to ADR 0005.

## Decision
Per-video chat asks the video's caption model, on the owner's saved key, whether each of the top 4 selected screenshots shows what the viewer asked to see. "Yes" frames move to the front and "no" frames are dropped. When all 4 come back a definite no, chat answers that it did not find the thing in the frames it checked. Checks share ADR 0004's per-turn budget for neutral chat captions (decided 2026-12-04, *Not recorded in repo*).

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
- **Frames and order:** the check runs on the top 4 by score of the selection, after CLIP and caption fusion and the diversity step. A dropped frame's slot is refilled from the next frames in selection order, never with a frame that was answered no.
- **Wording:** chat never says the thing is not in the video. A timeout, an unclear reply, fewer than 4 candidates, no key or a failed claim leave the turn on today's ranking.
- **When it runs:** only on the whole-video search path (not a time range or scene follow-up), and only when the question asks to see something ("show me", "find the scene", "what is she wearing"; `_asks_to_see` in `backend/services/chat/query.py`). Questions about what someone says keep today's ranking and spend nothing.
- **False not-found:** if all 4 checked frames are wrong while the right ones sit at selection ranks 5–10, four definite no answers say "not found" although the thing is there. The eval counts these, and any count above 0 fails its pass bar.
- **Provider:** the ingest caption provider (`resolve_caption_provider` on the job's params). No provider is added.
- **Budget:** a turn makes at most 4 vision calls, checks first; neutral captions get only what is left (the maintainer's choice). Captions remain stored and reused, counted apart from the ingest cap; check answers aren't stored, so asking again pays again. Migration 031 clamps 4 calls per turn, 300 per user in any rolling 24 hours (both kinds) and 200 chat captions per video. Any later agent tool that looks at frames draws from the same claim.
- **Calls per turn, worst case:** 1 claim RPC, at most 4 vision calls (single attempt, no retry), and 1 release RPC.
- **Latency:** the checks run in parallel under their own limit, `CHAT_FRAME_CHECK_TIMEOUT_SECONDS` (6 s), after retrieval. A visual turn's worst case is ADR 0004's retrieval stages plus 6 s. A check that misses the deadline counts as unclear.
- **Cost per question:** 4 calls to the caption model, each one screenshot plus about 100 prompt tokens, with at most 64 output tokens. The image token count depends on the provider and model; *Not recorded*. `evaluate_frame_check.py` reports the tokens actually used and the cost at the prices you pass in.
- **Ingest cap:** frames chat claims for a caption are marked `caption_origin = 'chat'`, and ingest's count leaves them out. A frame chat claimed and then failed to caption stays marked, so ingest can caption up to 200 extra frames per video that its cap does not count (bounded by the per-video chat caption limit). Released frames go back to `ingest`.
- **Open: latency** (*Not recorded in repo*; maintainer's host eval, 2026-12-05). Each vision call took 3–15 s on the host against `CHAT_FRAME_CHECK_TIMEOUT_SECONDS` = 6 s. The time is spent at the provider's API, so Cloud Run is unlikely to be much faster. At 6 s many checks would come back unanswered: those turns keep today's ranking (status `failed`), so the check would add up to 6 s and often change nothing. Decide before merging: raise the limit (turns slower by up to the new limit), use a faster model for checks, or accept fewer answers.
- **Open: what "not found" shows.** Today a turn with 4 definite no answers shows no screenshots, including the unchecked ranks 5–6. Alternative (R-host9): drop only the no frames, show the next unchecked ones, and add the "not found in the frames I checked" note. That keeps possible hits visible and makes the note less absolute.
- **Wording** (*Not recorded in repo*; maintainer's host debug run, 2026-12-05, 8 hand-checked E09 frames). The first production wording, which passed the question verbatim and answered no "if any part of it is missing", got 4 of 7 answered frames right (1 call failed); it rejected true frames over "when" and the plural "people". A lenient wording got 6 of 8 right but accepted red jumpsuits without the money. Production now uses a middle wording: it ignores "when"/"show me"/"find", lets one instance satisfy a plural, and still requires every named thing in the frame. It has not been measured yet; `evaluate_frame_check.py --check-prompt current|strict|frame` compares all three on the same frames.
- **Measured model errors:** on those deliberately hard frames, 2 of 8 answers were wrong with the better wording: a false no on a clearly visible pistol (E09 33:23) and, with the lenient wording only, a false yes on red jumpsuits without money (E09 17:55).
- **Revisit** when the eval on a third kind of video shows a false "not found" on a present case, or many correct frames at ranks 5–10. Options then: check more frames per turn, or check in two waves.

## Boundaries
Governs which frames chat checks with a vision call, what the answers do to the selection, the per-turn vision budget and how "not found" is worded. It leaves open the candidate search and fusion (ADR 0004, ADR 0005), ingest captioning (026) and the answer prompt beyond the not-found wording.
