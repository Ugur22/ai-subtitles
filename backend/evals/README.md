# Retrieval and chat evaluation

These developer tools measure retrieval timestamps and check chat answers against reviewed cases. They do not change application authentication, storage or runtime mode. Chat evaluation and case generation make real LLM calls; run them deliberately against a designated dataset.

The scripts that use the Supabase project named in your environment (`evaluate_retrieval.py`, `generate_cases.py` and `scripts/build_retrieval_index.py`) use the service key, which bypasses row-level security. They print the target project and refuse to run unless you pass `--allow-remote`. `evaluate_chat.py` calls a backend over HTTP and needs an explicit `--base-url` instead.

The transferred JSON files and `FINDINGS.md` describe historical development datasets. Update their `user_id` and `video_hash` to a dataset you control before running them. Historical pass rates are not validation of the current deployment.

## Retrieval

From `backend/`, with the usual Supabase configuration and the intended `TEXT_EMBEDDING_MODEL`:

```bash
python evals/evaluate_retrieval.py --allow-remote --cases evals/retrieval_cases.json --top-k 5
python evals/evaluate_retrieval.py --allow-remote --index-config chunk_size_5 --top-k 10
```

Every case has `name`, `video_hash`, `user_id`, `question`, `expected_start_seconds` and `acceptable_window_seconds`. A case passes if one of the first k returned timestamps lies within the expected window. This evaluates retrieval, not the correctness of a generated answer.

The evaluator searches `transcript_embeddings_v2`, scoped to the explicit owner, selected model and chunk configuration. Index the selected model/config first; it never substitutes legacy MiniLM vectors when evaluating BGE.

```bash
python scripts/build_retrieval_index.py --allow-remote --video-hash <hash> --user-id <owner> --index-config chunk_size_5
```

Alternate chunk sizes are `chunk_size_2`, `chunk_size_3` (the default) and `chunk_size_5`. Each configuration is independent. See the script's `--help` for rebuild options.

## Visual retrieval

`evaluate_visual_retrieval.py` runs the chat's screenshot retrieval (`_retrieve_visual_context`) for each case and reports how well the selected frames match. It is read-only: it never captions frames or calls an LLM. It loads the CLIP model and reads the owner's frames, so run it on a dataset you control.

```bash
python evals/evaluate_visual_retrieval.py --allow-remote --cases <your_visual_cases.json> --out before.json
```

Keep the cases file outside the repository, or review it before committing it: it names a real owner and video. Each case has:

- `name`, `video_hash`, `user_id`, `question`.
- `category`: one of `silent_scene`, `visual_action`, `uncaptioned`, `captioned`, `similar_scenes`, `named_character`, `follow_up` or `insufficient_evidence`.
- `expected_windows`: a list of `[start, end]` seconds where the answer is visible. Give one window per matching scene, so cases with several similar scenes measure how many are found. The list is empty only for `insufficient_evidence` cases, whose hit is reported as `n/a`.
- Optional: `tolerance_seconds` (default 5), `n_images` (default 6), `conversation_history` and `prior_visual_ranges` for follow-ups, `paraphrase_group` (cases asking the same thing in different words) and `must_differ_from` (the name of an earlier case whose frames this one should not repeat, such as "show me another time she does that").

The summary reports:

| Metric | Meaning |
|---|---|
| `hit_rate` | Share of cases where a selected frame falls in an expected window. |
| `mean_window_recall` | Share of the expected windows that were found, averaged over cases. |
| `mean_distinct_moments` | Distinct moments among the selected frames; frames within 15 s count once. |
| `paraphrase_overlap_mean` | Jaccard overlap of the selected frames between paraphrases. Lower means less repetition. |
| `follow_up_repeated_frames_mean` | Frames shared with the `must_differ_from` case. |
| `captioned_share_selected`, `captioned_share_pool`, `captioned_share_video` | The captioned share of the selected frames, of the candidate pool and of the whole video. A selected share well above the video's share shows a caption bias. |
| `latency_ms_p50`, `latency_ms_p95` | Retrieval latency. |

Every chat request also logs one `[visual-diag]` JSON line with the same counts: eligible frames, candidates per strategy, exclusions by reason, the scores of the selected frames, their spread in time and the stage timings. The line holds no frame ids, URLs or captions.

## Comparing image models

`compare_visual_models.py` scores every indexed frame of one video against each case's question with each model, and reports how many of the top-k frames land in the expected windows. Pure ranking, without the selection step. It is read-only. CLIP uses the stored vectors; other models (SigLIP) encode the screenshots locally and cache the vectors in a temp folder, so the first run per model takes a few minutes on a CPU.

```bash
python evals/compare_visual_models.py --allow-remote --cases <cases.json> \
  --models clip google/siglip-base-patch16-224 clip+google/siglip-base-patch16-224 --out compare.json
```

`clip+<model>` ranks by CLIP's score averaged with the model's score mapped onto the CLIP scale, using the mapping chat search uses (`services/visual_encoder.py`: `on_clip_scale`, `combined_scores`). `--siglip-weight` sets SigLIP's share (default 0.5); the mapping's offset doesn't change rankings, so this is the one ranking knob. Each model is encoded once per run, so a combined model adds no encoding time.

The cases use the visual retrieval format above, and all of them must name the same `user_id` and `video_hash`. The summary per model gives precision and recall at k, mean reciprocal rank, the median rank of the first hit, and whether the top score separates present cases from absent ones.

### Frame check (ADR 0006)

`evaluate_frame_check.py` runs the chat's screenshot retrieval for each case twice: first every case with the frame check off (the CLIP baseline), then every case with it on (CLIP, captions and the yes/no check). It reports, per case and in total:
- hits and precision@k against the baseline (hits / k, so dropping frames can't raise it by itself);
- whether absent cases (`insufficient_evidence`, `expected_windows: []`) come back "not found in the checked frames", and any present case that wrongly does;
- the vision calls made, their tokens, and their cost at the prices you pass;
- how many correct frames sit at selection ranks 5–10, which the check never looks at.

It ends with a PASS/FAIL line per rule of the pass bar: `--must-improve` cases (default P2 P4, matched by the first word of the case name) gain hits; absent cases are not found; `--must-not-worsen` cases (default P1 S1 R1) lose none; no present case is not found. It exits 1 when a rule fails.

Frames are scored as selected, before signing, so user ADC works. A free preflight (the first case with the check off, plus one screenshot download) runs before any paid call; `--check-timeout` (default 30 s) gives the check more time than production's 6 s, and the report shows download and vision-call time apart. The run stops with exit 3 when most checks return no answer. Cost shows as n/a when the provider reported no token usage; the report lists the usage fields it saw.

Frames are scored by the screenshot's own time (from its file name), not the segment start: a segment's screenshot can come from later in the segment. `--only P2 R1` reruns chosen cases; `--debug` prints every check's frame, image sizes, exact prompt and raw reply (always in `--out`); `--check-prompt current|strict|frame` compares production's wording with the earlier strict one and a lenient one on the same frames.

It is **not read-only**: the checked runs spend the case owner's saved caption key (at most 4 vision calls per case), write rows to `chat_vision_usage` (counted in the owner's 300 per 24 hours) and may store neutral captions. It needs migration 031 and both opt-in flags:

```bash
python evals/evaluate_frame_check.py --allow-remote --spend-key --cases <cases.json> \
  --price-in <USD per million input tokens> --price-out <USD per million output tokens> --out frame_check.json
```

## Candidate generation

```bash
python evals/generate_cases.py --allow-remote --video-hash <hash> --user-id <owner> --index-config chunk_size_3 --count 15 --provider grok
```

Generation reads only the chosen owner's video/model/configuration. `--min-chunk-chars` defaults to 90 to avoid questions invented around fragments. `--window` controls acceptable timestamp distance; `--out` defaults to `evals/generated_cases.json`.

Generated questions are candidates, not ground truth. Review the question, supporting transcript and expected timestamp before adding a case to `retrieval_cases.json`.

## Authenticated chat evaluation

Run a backend with normal authentication. Set these environment variables without putting session tokens into command arguments or tracked files:

- `EVAL_BASE_URL`: explicit backend origin, such as a staging HTTPS URL or `http://localhost:8000`.
- `EVAL_USER_ID`: the account that owns every case in the run.
- `EVAL_AUTH_TOKEN`: that account's `auth_token` session-cookie value.
- `EVAL_AUTH_REFRESH_TOKEN`: optional `auth_refresh_token` value for session renewal.

The runner requires HTTPS except for loopback hosts, disables redirects, verifies the account through `/api/auth/me`, and rejects cases belonging to another owner before submitting chat requests. No application-local login bypass is used. HTTP failures are recorded by status without storing response bodies or session cookies.

```bash
python evals/evaluate_chat.py --cases evals/chat_cases.json --provider grok --top-k 5
python evals/evaluate_chat.py --base-url https://your-staging-backend --cases evals/chat_cases_bosco_vecchio.json
python evals/evaluate_chat.py --stream --cases evals/chat_cases_lcdp.json --run-label summaries-on
```

Use `--stream` to hit `POST /api/chat/stream` (SSE) instead of `POST /api/chat/` so the video-summary planner tool loop runs and its `tool_calls` are recorded in the JSON output.

Each chat case requires:

- `id`, `video_hash`, `user_id`, `question` and a human-reviewed `expected_answer`.
- `expected_time_range`: numeric `start` and `end` seconds.
- `required_terms`: distinctive facts the answer must include. A string must appear; a list of synonyms passes when any member appears.
- Optional `what_must_not_be_claimed`: substrings that would indicate an incorrect claim.

A case passes only if required facts appear, forbidden claims do not, and a citation overlaps the expected time range. These checks are useful regression signals, not a substitute for reviewing ambiguous answers. `--top-k` controls retrieval results; `--index-config` is a history label, not a request to change the deployed chat index. Defaults to the backend's normal provider unless `--provider` is supplied.

Full results go to `evals/chat_eval_results.json`; use `--out` for a separate artifact. Results may include private answers/citations, so generated artifacts are ignored by Git.

## Evaluation history

Chat runs are saved in `evals/eval_history.db`, an optional local developer SQLite artifact separate from application persistence. Use `--no-save-history` to disable it, `--history-db` to select another file, and `--run-label` to distinguish experiments.

```bash
python evals/report_eval_history.py --latest
python evals/report_eval_history.py --latest --case-file evals/chat_cases.json
python evals/report_eval_history.py --compare 2 3
python evals/report_eval_history.py --analysis
```

History stores case scores, answers, citations, duration and model/provider labels when known; it never receives session cookies or API keys. For remote evaluation the model label read from local environment variables is informational: ensure it matches the deployed backend when comparing runs.

## Tests

```bash
python -m pytest tests/test_evaluate_retrieval.py tests/test_generate_cases.py tests/test_evaluate_chat.py tests/test_eval_history_db.py -q
```

The tests use fakes and temporary history databases, with no model downloads or paid API calls.

## Rebuilding embeddings after a model change

`scripts/rebuild_text_embeddings.py` re-embeds transcripts and audio events with the model in `TEXT_EMBEDDING_MODEL`. Rows for other models stay in place, so switching back is a configuration change.

```bash
python scripts/rebuild_text_embeddings.py --all --allow-remote            # lists what would be rebuilt, writes nothing
python scripts/rebuild_text_embeddings.py --all --allow-remote --execute  # rebuilds every completed job
python scripts/rebuild_text_embeddings.py --allow-remote --user-id <owner> --video-hash <hash>   # one video
```

To compare models on the same video, build each model's index with `--model` and run `evaluate_retrieval.py` with `TEXT_EMBEDDING_MODEL` set to the one being measured.

## Diarization A/B across pyannote versions

`diarization_ab.py` diarizes one clip, choosing full-audio or 900 s-group diarization the way the worker does (`USE_CHUNKED_DIARIZATION_ABOVE`), and records the raw diarizer turns, wall time and peak GPU memory. pyannote 3.1 and 4.x need different torch versions, so each side is its own image, run on the `ai-subs-diarization-ab` GPU job rather than the prod worker. No Supabase reads or writes; results go to `ab-results/<label>/` in the uploads bucket.

From your own terminal with Owner credentials, once per image (copy clips to `ab-clips/` first; `uploads/` expires after 30 days):

```bash
infra/scripts/diarization_ab.sh build                  # clean HEAD -> ai-subs-backend:<sha>
infra/scripts/diarization_ab.sh deploy <sha>
infra/scripts/diarization_ab.sh run ab-clips/meeting.mp4 pyannote-3.1
infra/scripts/diarization_ab.sh fetch pyannote-3.1 /tmp/ab/pyannote-3.1
```

Then compare offline:

```bash
python evals/diarization_compare.py /tmp/ab/pyannote-3.1/meeting.json /tmp/ab/community-1/meeting.json
```

`unmatched_shared_speech` is the share of shared speech time whose labels don't correspond under the best one-to-one speaker mapping. Neither side is ground truth, so it says how much the versions differ, not which is right; listen to the disagreeing stretches to judge.
