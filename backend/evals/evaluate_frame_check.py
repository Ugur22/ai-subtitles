"""Does the frame check (ADR 0006) pick better screenshots than CLIP alone, and say "not found"
when the thing isn't there?

For each case it runs the chat's screenshot retrieval (`_retrieve_visual_context`) twice:
first every case with the check off (the CLIP baseline: CLIP, stored captions, fusion and the
diversity step), then every case with the check on (the full path: the same, plus neutral
captions from leftover budget and the yes/no check). Baselines run first so captions written
by a checked run can't help a later baseline. It reports per case:
  - hits and precision@k (hits / k, so dropping frames never raises it by itself);
  - whether absent cases come back "not found in the checked frames", and any present case
    that wrongly does (a false not-found);
  - the vision calls made, their tokens and their cost at the prices you pass;
  - how many correct frames sit at selection ranks 5-10, which the check never looks at.
and a PASS/FAIL line per rule of the pass bar.

NOT read-only: the checked runs spend the case owner's saved key (at most 4 vision calls per
case), write rows to chat_vision_usage (counted in the owner's 300 per 24 hours) and may store
neutral captions. Requires migration 031.

Usage (run from backend/):
    python evals/evaluate_frame_check.py --allow-remote --spend-key --cases <cases.json> \\
        --price-in <USD per million input tokens> --price-out <USD per million output tokens> \\
        --out frame_check.json

Cases use the format of evaluate_visual_retrieval.py (evals/README.md, "Visual retrieval");
absent cases have category insufficient_evidence and expected_windows [].
"""

import argparse
import asyncio
import json
import statistics
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals.evaluate_visual_retrieval import load_cases, validate_case, window_hits  # noqa: E402

DEFAULT_TOP_K = 6
DEFAULT_TOLERANCE_SECONDS = 10.0
NOT_FOUND = "not_found_in_checked"
CHECKED_RANKS = 4
REPORTED_RANKS = 10
DEFAULT_MUST_IMPROVE = ("P2", "P4")
DEFAULT_MUST_NOT_WORSEN = ("P1", "S1", "R1")


def case_code(case: Dict[str, Any]) -> str:
    """The short id a case name starts with ("P2 people in red jumpsuits" -> "P2")."""
    return str(case["name"]).split()[0]


def frame_hits(starts: List[float], windows: List[List[float]], tolerance: float) -> int:
    return sum(1 for s in starts if any(window_hits([s], windows, tolerance)))


def score_run(case: Dict[str, Any], vis: Dict[str, Any], top_k: int, tolerance: float) -> Dict[str, Any]:
    """One retrieval of one case, measured against its expected windows."""
    windows = case["expected_windows"]
    starts = [float(s.get("start") or 0.0) for s in vis.get("visual_sources") or []][:top_k]
    diag = vis.get("visual_diagnostics")
    check = dict(getattr(diag, "frame_check", None) or {})
    ranked = list(getattr(diag, "selection_rank_starts", None) or [])
    hits = frame_hits(starts, windows, tolerance) if windows else None
    return {
        "starts": [round(s, 1) for s in starts],
        "hits": hits,
        "precision": (hits / top_k) if hits is not None else None,
        "not_found": vis.get("visual_evidence") == NOT_FOUND,
        "check": check,
        "correct_at_ranks_5_10": (
            frame_hits(ranked[CHECKED_RANKS:REPORTED_RANKS], windows, tolerance) if windows and ranked else None
        ),
    }


def cost(check: Dict[str, Any], price_in: Optional[float], price_out: Optional[float]) -> Optional[float]:
    if price_in is None or price_out is None:
        return None
    return (check.get("input_tokens", 0) * price_in + check.get("output_tokens", 0) * price_out) / 1_000_000


def compare(
    cases: List[Dict[str, Any]],
    baseline: List[Dict[str, Any]],
    checked: List[Dict[str, Any]],
    price_in: Optional[float] = None,
    price_out: Optional[float] = None,
) -> List[Dict[str, Any]]:
    rows = []
    for case, base, full in zip(cases, baseline, checked):
        rows.append({
            "name": case["name"],
            "code": case_code(case),
            "category": case["category"],
            "absent": not case["expected_windows"],
            "baseline": base,
            "checked": full,
            "calls": full["check"].get("checks", 0) + full["check"].get("captions_claimed", 0),
            "cost_usd": cost(full["check"], price_in, price_out),
        })
    return rows


def pass_bar(
    rows: List[Dict[str, Any]],
    must_improve=DEFAULT_MUST_IMPROVE,
    must_not_worsen=DEFAULT_MUST_NOT_WORSEN,
) -> List[Dict[str, Any]]:
    """The pass bar from the frame-check brief; a rule with no matching case is n/a, not a pass."""
    by_code = {r["code"]: r for r in rows}
    results = []

    def rule(name: str, members: List[Dict[str, Any]], ok: Callable[[Dict[str, Any]], bool]) -> None:
        if not members:
            results.append({"rule": name, "status": "n/a", "failing": []})
            return
        failing = [m["name"] for m in members if not ok(m)]
        results.append({"rule": name, "status": "FAIL" if failing else "PASS", "failing": failing})

    rule("two-thing cases improve", [by_code[c] for c in must_improve if c in by_code and not by_code[c]["absent"]],
         lambda r: (r["checked"]["hits"] or 0) > (r["baseline"]["hits"] or 0))
    rule("absent cases come back not found", [r for r in rows if r["absent"]],
         lambda r: r["checked"]["not_found"])
    rule("one-thing cases are not worse", [by_code[c] for c in must_not_worsen if c in by_code],
         lambda r: (r["checked"]["hits"] or 0) >= (r["baseline"]["hits"] or 0))
    rule("no false not-found on present cases", [r for r in rows if not r["absent"]],
         lambda r: not r["checked"]["not_found"])
    return results


def summarize(rows: List[Dict[str, Any]], top_k: int) -> Dict[str, Any]:
    present = [r for r in rows if not r["absent"]]
    costs = [r["cost_usd"] for r in rows if r["cost_usd"] is not None]

    def mean(values):
        values = [v for v in values if v is not None]
        return statistics.mean(values) if values else None

    return {
        "precision_at_k_baseline": mean(r["baseline"]["precision"] for r in present),
        "precision_at_k_checked": mean(r["checked"]["precision"] for r in present),
        "top_k": top_k,
        "absent_not_found": sum(1 for r in rows if r["absent"] and r["checked"]["not_found"]),
        "absent_cases": sum(1 for r in rows if r["absent"]),
        "false_not_found": sum(1 for r in present if r["checked"]["not_found"]),
        "vision_calls": sum(r["calls"] for r in rows),
        "mean_vision_calls": mean(r["calls"] for r in rows),
        "cost_usd_total": sum(costs) if costs else None,
        "cost_usd_per_question": mean(costs),
        "check_seconds_max": max((r["checked"]["check"].get("elapsed_ms", 0) for r in rows), default=0) / 1000.0,
        "correct_at_ranks_5_10": sum(r["checked"]["correct_at_ranks_5_10"] or 0 for r in present),
    }


def run(
    cases: List[Dict[str, Any]],
    retrieve: Callable[[Dict[str, Any]], Dict[str, Any]],
    top_k: int,
    tolerance: float,
    price_in: Optional[float] = None,
    price_out: Optional[float] = None,
    must_improve=DEFAULT_MUST_IMPROVE,
    must_not_worsen=DEFAULT_MUST_NOT_WORSEN,
) -> Dict[str, Any]:
    """retrieve(case) returns _retrieve_visual_context's result for the case under the current
    CHAT_FRAME_CHECK_ENABLED setting; run() switches it off for the baselines, then on."""
    from config import settings

    saved = settings.CHAT_FRAME_CHECK_ENABLED
    try:
        settings.CHAT_FRAME_CHECK_ENABLED = False
        baseline = [score_run(c, retrieve(c), top_k, tolerance) for c in cases]
        settings.CHAT_FRAME_CHECK_ENABLED = True
        checked = [score_run(c, retrieve(c), top_k, tolerance) for c in cases]
    finally:
        settings.CHAT_FRAME_CHECK_ENABLED = saved
    rows = compare(cases, baseline, checked, price_in, price_out)
    return {
        "summary": summarize(rows, top_k),
        "pass_bar": pass_bar(rows, must_improve, must_not_worsen),
        "cases": rows,
    }


def _retrieve_case(case: Dict[str, Any]) -> Dict[str, Any]:
    from evals.evaluate_visual_retrieval import _retrieve

    return asyncio.run(_retrieve(case))


def _fmt(value, digits: int = 2) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def print_report(report: Dict[str, Any]) -> None:
    for r in report["cases"]:
        base, full = r["baseline"], r["checked"]
        check = full["check"]
        print(
            f"  {r['name'][:32]:<32} hits {base['hits']} -> {full['hits']}  "
            f"not_found={'yes' if full['not_found'] else 'no'}{' (absent)' if r['absent'] else ''}  "
            f"check={check.get('status')}/{check.get('reason') or '-'} yes={check.get('yes', 0)} "
            f"no={check.get('no', 0)} unclear={check.get('unclear', 0)}  calls={r['calls']} "
            f"cost=${_fmt(r['cost_usd'], 4)}  ranks5-10={full['correct_at_ranks_5_10']}"
        )
    s = report["summary"]
    print(
        f"\n  precision@{s['top_k']}: {_fmt(s['precision_at_k_baseline'])} -> {_fmt(s['precision_at_k_checked'])}"
        f"  absent not found: {s['absent_not_found']}/{s['absent_cases']}  false not-found: {s['false_not_found']}"
        f"\n  vision calls: {s['vision_calls']} (mean {_fmt(s['mean_vision_calls'], 1)})  cost: "
        f"${_fmt(s['cost_usd_total'], 4)} total, ${_fmt(s['cost_usd_per_question'], 4)} per question  "
        f"slowest check: {s['check_seconds_max']:.1f} s  correct frames at ranks 5-10: {s['correct_at_ranks_5_10']}"
    )
    for rule in report["pass_bar"]:
        failing = f"  ({', '.join(rule['failing'])})" if rule["failing"] else ""
        print(f"  [{rule['status']}] {rule['rule']}{failing}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cases", required=True)
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--tolerance-seconds", type=float, default=DEFAULT_TOLERANCE_SECONDS)
    parser.add_argument("--price-in", type=float, help="USD per million input tokens of the caption model")
    parser.add_argument("--price-out", type=float, help="USD per million output tokens of the caption model")
    parser.add_argument("--must-improve", nargs="*", default=list(DEFAULT_MUST_IMPROVE))
    parser.add_argument("--must-not-worsen", nargs="*", default=list(DEFAULT_MUST_NOT_WORSEN))
    parser.add_argument("--out", help="Write the full report to this JSON file")
    parser.add_argument("--allow-remote", action="store_true",
                        help="Required: uses the Supabase project named in the environment")
    parser.add_argument("--spend-key", action="store_true",
                        help="Required: spends the case owner's saved caption key and writes usage rows and captions")
    args = parser.parse_args()
    from evals.safety import require_remote_opt_in
    require_remote_opt_in(args.allow_remote, "frame-check evaluation (spends the owner's key)")
    if not args.spend_key:
        print("Refusing to run without --spend-key: the checked runs make paid vision calls.", file=sys.stderr)
        return 2

    cases = load_cases(Path(args.cases))
    problems = [f"{c.get('name', i)}: {p}" for i, c in enumerate(cases) for p in validate_case(c)]
    if problems:
        print("Invalid cases:\n  - " + "\n  - ".join(problems))
        return 1
    report = run(
        cases, _retrieve_case, args.top_k, args.tolerance_seconds, args.price_in, args.price_out,
        args.must_improve, args.must_not_worsen,
    )
    print_report(report)
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
        print(f"\nWrote {args.out}")
    return 0 if all(r["status"] != "FAIL" for r in report["pass_bar"]) else 1


if __name__ == "__main__":
    sys.exit(main())
