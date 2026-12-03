"""Screenshot-retrieval evaluation for per-video chat.

Runs the chat's visual retrieval (`_retrieve_visual_context`) for reviewed cases and
measures whether the selected frames land in the expected moments, how varied they are,
how often the same frames come back, how many are captioned, and how long it takes.
Read-only: it never captions frames or calls an LLM. Developer tool; it does not change
production behaviour.

Usage (run from backend/):
    python evals/evaluate_visual_retrieval.py --allow-remote --cases <cases.json>
    python evals/evaluate_visual_retrieval.py --allow-remote --cases <cases.json> --out before.json

Case format: see evals/README.md ("Visual retrieval").
"""

import argparse
import asyncio
import itertools
import json
import math
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

CATEGORIES = (
    "silent_scene",
    "visual_action",
    "uncaptioned",
    "captioned",
    "similar_scenes",
    "named_character",
    "follow_up",
    "insufficient_evidence",
)
REQUIRED_FIELDS = ("name", "video_hash", "user_id", "question", "category", "expected_windows")
PLACEHOLDER = "REPLACE_ME"
DEFAULT_TOLERANCE_SECONDS = 5.0


def load_cases(path: Path) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as handle:
        cases = json.load(handle)
    if not isinstance(cases, list):
        raise ValueError(f"{path} must contain a JSON array of cases")
    return cases


def _is_window(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
        and value[0] <= value[1]
    )


def validate_case(case: Any) -> List[str]:
    """Problems with the case; an empty list means it is valid."""
    if not isinstance(case, dict):
        return [f"case must be a JSON object, got {type(case).__name__}"]
    problems: List[str] = []
    for field in REQUIRED_FIELDS:
        if field not in case:
            problems.append(f"missing required field '{field}'")
    for field in ("name", "video_hash", "user_id", "question"):
        value = case.get(field)
        if field in case and (not isinstance(value, str) or not value.strip()):
            problems.append(f"field '{field}' must be a non-empty string")
        elif isinstance(value, str) and PLACEHOLDER in value:
            problems.append(f"field '{field}' still contains '{PLACEHOLDER}'")
    if "category" in case and case["category"] not in CATEGORIES:
        problems.append(f"category must be one of {', '.join(CATEGORIES)}")
    windows = case.get("expected_windows")
    if "expected_windows" in case:
        if not isinstance(windows, list) or not all(_is_window(w) for w in windows):
            problems.append("expected_windows must be a list of [start, end] seconds")
        elif not windows and case.get("category") != "insufficient_evidence":
            problems.append("expected_windows may only be empty for insufficient_evidence cases")
    for field in ("prior_visual_ranges",):
        if field in case and not (isinstance(case[field], list) and all(_is_window(w) for w in case[field])):
            problems.append(f"{field} must be a list of [start, end] seconds")
    if "conversation_history" in case and not isinstance(case["conversation_history"], list):
        problems.append("conversation_history must be a list of {role, content} messages")
    return problems


def window_hits(starts: List[float], windows: List[List[float]], tolerance: float) -> List[bool]:
    """For each expected window, whether any selected frame starts inside it (± tolerance)."""
    return [any(start - tolerance <= s <= end + tolerance for s in starts) for start, end in windows]


def jaccard(a: List[str], b: List[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def percentile(values: List[float], pct: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(pct / 100.0 * len(ordered)) - 1)
    return ordered[index]


def captioned_frame_ids(user_id: str, video_hash: str) -> set:
    """Ids of the owner's frames for this video that have a stored caption."""
    from services.supabase_service import supabase

    ids: set = set()
    page = 1000
    for offset in itertools.count(0, page):
        rows = (
            supabase()
            .table("image_embeddings")
            .select("id")
            .eq("user_id", user_id)
            .eq("video_hash", video_hash)
            .not_.is_("caption", "null")
            .range(offset, offset + page - 1)
            .execute()
        ).data or []
        ids.update(str(row["id"]) for row in rows)
        if len(rows) < page:
            return ids


async def _retrieve(case: Dict[str, Any]) -> Dict[str, Any]:
    from services.chat.context import _chat_user_id, _hash_resources_allowed
    from services.chat.query import _active_visual_ranges, _resolve_contextual_visual_question
    from services.chat.visual_retrieval import _retrieve_visual_context

    user_token = _chat_user_id.set(case["user_id"])
    hash_token = _hash_resources_allowed.set(True)
    try:
        history = case.get("conversation_history") or None
        question = _resolve_contextual_visual_question(
            case["question"], history, set(), [], case["video_hash"]
        )
        ranges = _active_visual_ranges(
            case["question"], history, [tuple(r) for r in case.get("prior_visual_ranges") or []]
        )
        return await _retrieve_visual_context(
            case["video_hash"], question, int(case.get("n_images") or 6), scene_ranges=ranges
        )
    finally:
        _chat_user_id.reset(user_token)
        _hash_resources_allowed.reset(hash_token)


def score_case(
    case: Dict[str, Any], vis: Dict[str, Any], latency_ms: float, captioned_ids: set
) -> Dict[str, Any]:
    diag = vis.get("visual_diagnostics")
    starts = [float(s.get("start") or 0.0) for s in vis.get("visual_sources") or []]
    selected_ids = list(getattr(diag, "selected_ids", []) or [])
    pool_ids = list(getattr(diag, "pool_ids", []) or [])
    windows = case["expected_windows"]
    hits = window_hits(starts, windows, float(case.get("tolerance_seconds", DEFAULT_TOLERANCE_SECONDS)))
    log = diag.log_dict() if diag is not None else {}
    return {
        "name": case["name"],
        "category": case["category"],
        "hit": any(hits) if windows else None,
        "window_recall": (sum(hits) / len(hits)) if windows else None,
        "selected_starts": [round(s, 2) for s in starts],
        "selected_ids": selected_ids,
        "distinct_moments": (log.get("temporal") or {}).get("clusters", 0),
        "captioned_selected": sum(1 for i in selected_ids if i in captioned_ids),
        "captioned_pool": sum(1 for i in pool_ids if i in captioned_ids),
        "pool_size": len(pool_ids),
        "latency_ms": round(latency_ms, 1),
        "diagnostics": log,
        "paraphrase_group": case.get("paraphrase_group"),
        "must_differ_from": case.get("must_differ_from"),
    }


def summarize(results: List[Dict[str, Any]], captioned_share_by_video: Dict[str, float]) -> Dict[str, Any]:
    scored = [r for r in results if r["hit"] is not None]
    latencies = [r["latency_ms"] for r in results]
    by_name = {r["name"]: r for r in results}

    group_overlaps = []
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in results:
        if r.get("paraphrase_group"):
            groups.setdefault(r["paraphrase_group"], []).append(r)
    for members in groups.values():
        group_overlaps.extend(jaccard(a["selected_ids"], b["selected_ids"]) for a, b in itertools.combinations(members, 2))

    follow_up_repeats = []
    for r in results:
        other = by_name.get(r.get("must_differ_from") or "")
        if other is not None:
            follow_up_repeats.append(len(set(r["selected_ids"]) & set(other["selected_ids"])))

    selected_total = sum(len(r["selected_ids"]) for r in results)
    pool_total = sum(r["pool_size"] for r in results)
    by_category: Dict[str, Dict[str, Any]] = {}
    for category in CATEGORIES:
        members = [r for r in scored if r["category"] == category]
        if members:
            by_category[category] = {
                "cases": len(members),
                "hit_rate": sum(1 for r in members if r["hit"]) / len(members),
                "mean_window_recall": statistics.mean(r["window_recall"] for r in members),
            }
    return {
        "cases": len(results),
        "hit_rate": (sum(1 for r in scored if r["hit"]) / len(scored)) if scored else None,
        "mean_window_recall": statistics.mean(r["window_recall"] for r in scored) if scored else None,
        "mean_distinct_moments": statistics.mean(r["distinct_moments"] for r in results) if results else None,
        "paraphrase_overlap_mean": statistics.mean(group_overlaps) if group_overlaps else None,
        "follow_up_repeated_frames_mean": statistics.mean(follow_up_repeats) if follow_up_repeats else None,
        "captioned_share_selected": (sum(r["captioned_selected"] for r in results) / selected_total) if selected_total else None,
        "captioned_share_pool": (sum(r["captioned_pool"] for r in results) / pool_total) if pool_total else None,
        "captioned_share_video": captioned_share_by_video,
        "latency_ms_p50": percentile(latencies, 50),
        "latency_ms_p95": percentile(latencies, 95),
        "vision_calls": sum((r["diagnostics"] or {}).get("vision_calls", 0) for r in results),
        "by_category": by_category,
    }


async def run(cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    captioned: Dict[tuple, set] = {}
    results = []
    for case in cases:
        key = (case["user_id"], case["video_hash"])
        if key not in captioned:
            captioned[key] = captioned_frame_ids(*key)
        started = time.monotonic()
        vis = await _retrieve(case)
        results.append(score_case(case, vis, (time.monotonic() - started) * 1000.0, captioned[key]))

    share_by_video = {}
    for (user_id, video_hash), ids in captioned.items():
        eligible = next(
            (r["diagnostics"].get("eligible_frames") for r, c in zip(results, cases)
             if c["video_hash"] == video_hash and c["user_id"] == user_id and r["diagnostics"]),
            None,
        )
        share_by_video[video_hash[:12]] = (len(ids) / eligible) if eligible else None
    return {"summary": summarize(results, share_by_video), "results": results}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cases", required=True, help="Path to the visual retrieval cases JSON file")
    parser.add_argument("--out", help="Write the full results (per case and summary) to this JSON file")
    parser.add_argument(
        "--allow-remote",
        action="store_true",
        help="Required: reads the Supabase project named in the environment",
    )
    args = parser.parse_args()
    from evals.safety import require_remote_opt_in
    require_remote_opt_in(args.allow_remote, "read-only visual retrieval evaluation")

    cases_path = Path(args.cases)
    try:
        cases = load_cases(cases_path)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        print(f"Failed to load cases from {cases_path}: {e}")
        return 1
    if not cases:
        print(f"No cases found in {cases_path}")
        return 1
    problems = [
        f"{case.get('name', f'case[{i}]') if isinstance(case, dict) else f'case[{i}]'}: {problem}"
        for i, case in enumerate(cases)
        for problem in validate_case(case)
    ]
    if problems:
        print(f"Invalid cases in {cases_path}:")
        for problem in problems:
            print(f"  - {problem}")
        return 1

    report = asyncio.run(run(cases))
    for r in report["results"]:
        status = "n/a " if r["hit"] is None else ("PASS" if r["hit"] else "FAIL")
        print(
            f"[{status}] {r['name']} ({r['category']}) starts={r['selected_starts']} "
            f"moments={r['distinct_moments']} pool={r['pool_size']} {r['latency_ms']:.0f}ms"
        )
    print()
    print(json.dumps(report["summary"], indent=2, sort_keys=True))
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
        print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
