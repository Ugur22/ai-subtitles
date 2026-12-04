"""Compare image-text models on one video's screenshots: does a model rank the right frames first?

Read-only developer tool. For one owner's video it loads the indexed frames, scores every
frame against each case's question with every model, and reports how many of the top-k frames
fall in the case's expected windows. CLIP scores come from the stored vectors; other models
encode the screenshots locally (cached in --cache-dir, so a second run is fast).

Usage (from backend/):
    python evals/compare_visual_models.py --allow-remote --cases <cases.json> \\
        --models clip google/siglip-base-patch16-224 clip+google/siglip-base-patch16-224

Cases use the format of evaluate_visual_retrieval.py (evals/README.md, "Visual retrieval");
every case must name the same user_id and video_hash.
"""

import argparse
import functools
import json
import math
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals.evaluate_visual_retrieval import load_cases, validate_case, window_hits  # noqa: E402
from services.chat.query import _visual_query_parts  # noqa: E402
from services.visual_encoder import combined_scores  # noqa: E402

DEFAULT_TOP_K = 6
DEFAULT_TOLERANCE_SECONDS = 10.0


def rank_metrics(
    scores: List[float], starts: List[float], windows: List[List[float]], top_k: int, tolerance: float
) -> Dict[str, Any]:
    """How the frames ranked by `scores` (one per frame start) meet the expected windows."""
    order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
    top = order[:top_k]
    in_window = [any(window_hits([starts[i]], windows, tolerance)) for i in order] if windows else []
    hits = sum(1 for flag in in_window[:top_k] if flag)
    first_hit = next((rank + 1 for rank, flag in enumerate(in_window) if flag), None)
    found_windows = window_hits([starts[i] for i in top], windows, tolerance) if windows else []
    return {
        "top_score": round(scores[order[0]], 4) if order else None,
        "top_starts": [round(starts[i], 1) for i in top],
        "top_scores": [round(scores[i], 4) for i in top],
        "hits_at_k": hits if windows else None,
        "first_hit_rank": first_hit,
        "windows_found": sum(found_windows) if windows else None,
    }


def window_ranks(
    scores: List[float], starts: List[float], windows: List[List[float]], tolerance: float
) -> List[Any]:
    """For each expected window, the rank (1-based) of its best-ranked frame, or None when
    no frame falls in it: shows where a right frame lands even when it misses the top k."""
    order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
    ranks: List[Any] = [None] * len(windows)
    for rank, i in enumerate(order, start=1):
        for w, flag in enumerate(window_hits([starts[i]], windows, tolerance)):
            if flag and ranks[w] is None:
                ranks[w] = rank
        if all(r is not None for r in ranks):
            break
    return ranks


PART_SPECS = ("clip-parts-min", "clip-parts-z", "clip-parts-blend")


def _zscore(matrix):
    import numpy as np

    std = matrix.std(axis=0, keepdims=True)
    return (matrix - matrix.mean(axis=0, keepdims=True)) / np.where(std == 0, 1.0, std)


def combine_part_scores(whole, parts, mode: str):
    """One question's frame scores from its whole-phrase scores (frames,) and its part
    scores (frames, parts), ranked by the weakest part.

    min:   the lowest raw part score.
    z:     each part z-scored over the video's frames first, then the lowest. A word like
           "money" scores lower than "people" on every frame, so a raw minimum ranks by
           money alone; z asks how unusual the frame is for that word in this video.
    blend: half the z-scored whole phrase, half the z minimum.
    With fewer than two parts the question names one thing: the whole phrase, on the
    scale the mode uses (raw for min, z otherwise), so the ranking is today's.
    """
    import numpy as np

    whole = np.asarray(whole, dtype=np.float32)
    parts = np.asarray(parts, dtype=np.float32).reshape(len(whole), -1)
    if mode not in ("min", "z", "blend"):
        raise ValueError(f"unknown part mode {mode!r}")
    if parts.shape[1] < 2:
        return whole if mode == "min" else _zscore(whole[:, None])[:, 0]
    if mode == "min":
        return parts.min(axis=1)
    weakest = _zscore(parts).min(axis=1)
    if mode == "z":
        return weakest
    return 0.5 * _zscore(whole[:, None])[:, 0] + 0.5 * weakest


def score_percentiles(scores: List[float]) -> Dict[str, float]:
    """Where a model's scores for one question sit over all frames: the scale calibration needs."""
    ordered = sorted(scores)
    if not ordered:
        return {}

    def at(pct: float) -> float:
        return round(ordered[min(len(ordered) - 1, int(pct / 100.0 * len(ordered)))], 4)

    return {"p50": at(50), "p90": at(90), "p99": at(99), "max": round(ordered[-1], 4)}


def summarize(per_case: List[Dict[str, Any]], top_k: int) -> Dict[str, Any]:
    present = [c for c in per_case if c["hits_at_k"] is not None]
    absent = [c for c in per_case if c["hits_at_k"] is None]
    present_tops = [c["top_score"] for c in present if c["top_score"] is not None]
    absent_tops = [c["top_score"] for c in absent if c["top_score"] is not None]
    ranks = [c["first_hit_rank"] for c in present]
    return {
        "precision_at_k": statistics.mean(c["hits_at_k"] / top_k for c in present) if present else None,
        "recall_at_k": statistics.mean(1.0 if c["hits_at_k"] else 0.0 for c in present) if present else None,
        "mean_reciprocal_rank": statistics.mean(1.0 / r if r else 0.0 for r in ranks) if ranks else None,
        "median_first_hit_rank": statistics.median(r if r else math.inf for r in ranks) if ranks else None,
        "lowest_present_top": min(present_tops) if present_tops else None,
        "highest_absent_top": max(absent_tops) if absent_tops else None,
        "top_score_separates": (min(present_tops) > max(absent_tops)) if present_tops and absent_tops else None,
        # Positive: every present case's best frame outscores every absent case's.
        "separation_margin": (
            round(min(present_tops) - max(absent_tops), 4) if present_tops and absent_tops else None
        ),
    }


def selection_metrics(
    scores: List[float],
    starts: List[float],
    ids: List[str],
    vectors,
    windows: List[List[float]],
    top_k: int,
    tolerance: float,
    mmr_lambda: float,
    pool_size: int,
) -> Dict[str, Any]:
    """What the production selection (MMR + caption cap + gap) keeps from the top `pool_size`
    frames, with the diversity weight set to `mmr_lambda` (1.0 = relevance only)."""
    from services.chat import visual_retrieval
    from services.chat.visual_diagnostics import time_clusters

    pool = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:pool_size]
    candidates = [
        {"metadata": {"start": starts[i], "end": starts[i], "image_embedding_id": ids[i]}, "similarity": scores[i]}
        for i in pool
    ]
    pool_vectors = {ids[i]: vectors[i] for i in pool}
    saved = visual_retrieval._MMR_LAMBDA
    visual_retrieval._MMR_LAMBDA = mmr_lambda
    try:
        selected = visual_retrieval._select_with_caption_cap(
            candidates, top_k, lambda c: c["similarity"], vectors=pool_vectors
        )
    finally:
        visual_retrieval._MMR_LAMBDA = saved
    selected_starts = [c["metadata"]["start"] for c in selected]
    hits = sum(1 for s in selected_starts if any(window_hits([s], windows, tolerance))) if windows else None
    return {
        "selected_starts": [round(s, 1) for s in selected_starts],
        "hits": hits,
        "moments": time_clusters(selected_starts),
    }


def summarize_selection(rows: List[Dict[str, Any]], top_k: int) -> Dict[str, Any]:
    present = [c for c in rows if c["hits"] is not None]
    return {
        "precision_at_k": statistics.mean(c["hits"] / top_k for c in present) if present else None,
        "recall_at_k": statistics.mean(1.0 if c["hits"] else 0.0 for c in present) if present else None,
        "mean_moments": statistics.mean(c["moments"] for c in rows) if rows else None,
        "cases": rows,
    }


FUSION_PREFIX = "clip+"


class Scored(NamedTuple):
    diversity_vectors: Any
    matrix: Any


def _fmt(value, digits: int = 2) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def _unit(rows):
    import numpy as np

    matrix = np.asarray(rows, dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=-1, keepdims=True)
    return matrix / np.where(norms == 0, 1.0, norms)


def load_frames(user_id: str, video_hash: str) -> List[Dict[str, Any]]:
    """The owner's indexed frames for the video, with their stored CLIP vectors."""
    from services.chat.visual_refs import _parse_vector
    from services.supabase_service import supabase

    frames: List[Dict[str, Any]] = []
    page = 500
    offset = 0
    while True:
        rows = (
            supabase().table("image_embeddings")
            .select("id, start_time, screenshot_url, embedding")
            .eq("user_id", user_id).eq("video_hash", video_hash)
            .order("start_time").order("id").range(offset, offset + page - 1)
            .execute()
        ).data or []
        for row in rows:
            frames.append({
                "id": str(row["id"]),
                "start": float(row.get("start_time") or 0.0),
                "reference": row.get("screenshot_url"),
                "clip": _parse_vector(row.get("embedding")),
            })
        if len(rows) < page:
            return frames
        offset += page


class SiglipScorer:
    def __init__(self, name: str):
        import torch
        from transformers import AutoProcessor, SiglipModel

        self.name = name
        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.model = SiglipModel.from_pretrained(name).to(self.device).eval()
        self.processor = AutoProcessor.from_pretrained(name)

    def encode_images(self, paths: List[str], batch_size: int = 16):
        from PIL import Image

        vectors = []
        for i in range(0, len(paths), batch_size):
            images = [Image.open(p).convert("RGB") for p in paths[i:i + batch_size]]
            inputs = self.processor(images=images, return_tensors="pt").to(self.device)
            with self.torch.no_grad():
                vectors.append(self.model.get_image_features(**inputs).cpu().numpy())
            print(f"  {self.name}: {min(i + batch_size, len(paths))}/{len(paths)} frames")
        import numpy as np
        return _unit(np.concatenate(vectors))

    def encode_texts(self, texts: List[str]):
        # SigLIP was trained with text padded to max_length; other padding degrades it.
        inputs = self.processor(
            text=texts, padding="max_length", truncation=True, max_length=64, return_tensors="pt"
        ).to(self.device)
        with self.torch.no_grad():
            return _unit(self.model.get_text_features(**inputs).cpu().numpy())


def _cache_file(cache_dir: Path, model: str, user_id: str, video_hash: str) -> Path:
    import hashlib

    key = hashlib.sha256(f"{model}|{user_id}|{video_hash}".encode()).hexdigest()[:32]
    return cache_dir / f"{model.replace('/', '__')}__{key}.npz"


def model_image_vectors(scorer: SiglipScorer, frames, user_id, video_hash, cache_dir: Path):
    import numpy as np

    cache = _cache_file(cache_dir, scorer.name, user_id, video_hash)
    ids = [f["id"] for f in frames]
    keys = [f"{f['id']}|{str(f['reference']).split('?', 1)[0]}" for f in frames]
    if cache.exists():
        stored = np.load(cache, allow_pickle=False)
        if list(stored["keys"]) == keys:
            return stored["vectors"]
    from services.media_storage import get_media_storage

    storage = get_media_storage()
    paths: List[str] = []
    try:
        for frame in frames:
            paths.append(storage.materialize_screenshot(frame["reference"], user_id, video_hash, False))
        vectors = scorer.encode_images(paths)
    finally:
        for path in paths:
            Path(path).unlink(missing_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)
    np.savez(cache, ids=np.asarray(ids), keys=np.asarray(keys), vectors=vectors)
    return vectors


def side_by_side(report: Dict[str, Any], top_k: int) -> List[str]:
    """One line per model: selection precision at each λ, whether the top score separates
    present from absent cases (with the margin), and the hits per case, for pasting next to
    FINDINGS.md. Scores of different specs are on different scales; compare margins within
    a row, not across rows."""
    lines = [f"== side by side (selection precision@{top_k}; separation of present vs absent top scores)"]
    for model, result in report["models"].items():
        summary = result["summary"]
        precisions = " ".join(
            f"λ={lam}:{_fmt(sel['precision_at_k'])}" for lam, sel in result["selection"].items()
        )
        first = next(iter(result["selection"].values()), None)
        hits = " ".join(
            f"{c['name'].split()[0]}={c['hits']}" for c in (first or {}).get("cases", []) if c["hits"] is not None
        )
        lines.append(
            f"  {model:<28} {precisions}  separates={summary['top_score_separates']} "
            f"margin={summary['separation_margin']}  [{hits}]"
        )
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cases", required=True)
    parser.add_argument("--models", nargs="+", default=["clip", "google/siglip-base-patch16-224"],
                        help=f"Model names; '{FUSION_PREFIX}<siglip model>' combines CLIP with that model; "
                             f"{', '.join(PART_SPECS)} rank CLIP by the question's weakest part")
    parser.add_argument("--siglip-weight", type=float, default=0.5,
                        help="SigLIP's share of a combined score, after mapping onto the CLIP scale")
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--tolerance-seconds", type=float, default=DEFAULT_TOLERANCE_SECONDS)
    parser.add_argument("--mmr-lambdas", nargs="*", type=float, default=[0.5, 0.7, 0.85, 1.0],
                        help="Diversity weights to run the production selection with (1.0 = relevance only)")
    parser.add_argument("--pool", type=int, default=60, help="Frames passed to the selection, by score")
    parser.add_argument("--cache-dir", default=str(Path(tempfile.gettempdir()) / "ai-subs-visual-model-cache"))
    parser.add_argument("--out", help="Write the full comparison to this JSON file")
    parser.add_argument("--allow-remote", action="store_true",
                        help="Required: reads the Supabase project and storage named in the environment")
    args = parser.parse_args()
    from evals.safety import require_remote_opt_in
    require_remote_opt_in(args.allow_remote, "read-only visual model comparison")

    cases = load_cases(Path(args.cases))
    problems = [f"{c.get('name', i)}: {p}" for i, c in enumerate(cases) for p in validate_case(c)]
    owners = {(c.get("user_id"), c.get("video_hash")) for c in cases}
    if len(owners) != 1:
        problems.append("all cases must name the same user_id and video_hash")
    if problems:
        print("Invalid cases:\n  - " + "\n  - ".join(problems))
        return 1
    user_id, video_hash = owners.pop()

    loaded = load_frames(user_id, video_hash)
    frames = [f for f in loaded if f["reference"] and f["clip"]]
    print(f"{len(frames)} indexed frames ({len(loaded) - len(frames)} skipped: no screenshot or stored vector)")
    starts = [f["start"] for f in frames]
    report: Dict[str, Any] = {"frames": len(frames), "models": {}}

    questions = [c["question"] for c in cases]
    case_parts = [_visual_query_parts(q) for q in questions]

    @functools.cache
    def clip_text_model():
        from sentence_transformers import SentenceTransformer
        from config import settings

        return SentenceTransformer(settings.CLIP_MODEL)

    @functools.cache
    def scored(model: str) -> Scored:
        if model.startswith(FUSION_PREFIX):
            clip, siglip = scored("clip"), scored(model[len(FUSION_PREFIX):])
            return Scored(clip.diversity_vectors, combined_scores(clip.matrix, siglip.matrix, args.siglip_weight))
        if model in PART_SPECS:
            import numpy as np

            clip = scored("clip")
            texts = sorted({part for parts in case_parts for part in parts})
            part_scores = (
                clip.diversity_vectors @ _unit(clip_text_model().encode(texts)).T if texts else None
            )
            mode = model[len("clip-parts-"):]
            columns = []
            for column, parts in enumerate(case_parts):
                indices = [texts.index(part) for part in parts]
                case_part_scores = (
                    part_scores[:, indices] if indices else np.zeros((len(frames), 0), dtype=np.float32)
                )
                columns.append(combine_part_scores(clip.matrix[:, column], case_part_scores, mode))
            return Scored(clip.diversity_vectors, np.stack(columns, axis=1))
        if model == "clip":
            image_vectors = _unit([f["clip"] for f in frames])
            text_vectors = _unit(clip_text_model().encode(questions))
        else:
            scorer = SiglipScorer(model)
            image_vectors = model_image_vectors(scorer, frames, user_id, video_hash, Path(args.cache_dir))
            text_vectors = scorer.encode_texts(questions)
        return Scored(image_vectors, image_vectors @ text_vectors.T)

    for model in args.models:
        started = time.monotonic()
        diversity_vectors, matrix = scored(model)
        per_case = []
        selection: Dict[str, List[Dict[str, Any]]] = {str(lam): [] for lam in args.mmr_lambdas}
        ids = [f["id"] for f in frames]
        for column, case in enumerate(cases):
            scores = matrix[:, column].tolist()
            metrics = rank_metrics(scores, starts, case["expected_windows"], args.top_k, args.tolerance_seconds)
            per_case.append({
                "name": case["name"], "category": case["category"], **metrics,
                "parts": case_parts[column],
                "window_ranks": window_ranks(
                    scores, starts, case["expected_windows"], args.tolerance_seconds
                ),
                "percentiles": score_percentiles(scores),
            })
            for lam in args.mmr_lambdas:
                selection[str(lam)].append({"name": case["name"], **selection_metrics(
                    scores, starts, ids, diversity_vectors, case["expected_windows"], args.top_k,
                    args.tolerance_seconds, lam, args.pool,
                )})
        report["models"][model] = {
            "summary": summarize(per_case, args.top_k),
            "cases": per_case,
            "selection": {lam: summarize_selection(rows, args.top_k) for lam, rows in selection.items()},
            "seconds": round(time.monotonic() - started, 1),
        }

    for model, result in report["models"].items():
        print(f"\n== {model} ({result['seconds']} s)")
        for case in result["cases"]:
            print(
                f"  {case['name']:<24} hits@{args.top_k}={case['hits_at_k']} first_hit={case['first_hit_rank']} "
                f"window_ranks={case['window_ranks']} top={case['top_score']} top_starts={case['top_starts']}"
                + (f" parts={case['parts']}" if case["parts"] and model in PART_SPECS else "")
            )
        print("  summary: " + json.dumps(result["summary"], sort_keys=True))
        for case in result["cases"]:
            pct = case["percentiles"]
            print(f"  scores {case['name']:<24} p50={pct['p50']} p90={pct['p90']} p99={pct['p99']} max={pct['max']}")
        for lam, sel in result["selection"].items():
            hits = " ".join(f"{c['name'].split()[0]}={c['hits']}" for c in sel["cases"] if c["hits"] is not None)
            print(
                f"  selection λ={lam}: precision@{args.top_k}={_fmt(sel['precision_at_k'])} "
                f"recall={_fmt(sel['recall_at_k'])} moments={_fmt(sel['mean_moments'], 1)}  [{hits}]"
            )
    print()
    for line in side_by_side(report, args.top_k):
        print(line)
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
        print(f"\nWrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
