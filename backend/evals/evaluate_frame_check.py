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

Frames are scored as selected, before their URLs are signed, so it runs with user ADC too.
Before any paid call, a preflight checks that the first case's selection isn't empty and that
one screenshot downloads. The check gets --check-timeout seconds per case (default 30; a
laptop downloads screenshots slower than Cloud Run), and the report shows download and
vision-call time apart. It stops with exit 3 when most checks return no answer (checked after
the first two cases, then at the end), instead of printing a pass bar from failed calls.

NOT read-only: the checked runs spend the case owner's saved key (at most 4 vision calls per
case), write rows to chat_vision_usage (counted in the owner's 300 per 24 hours) and may store
neutral captions on videos with captions on. Requires migration 031.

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
from services.chat.frame_check import NOT_FOUND, TURN_CALLS  # noqa: E402
from services.chat.visual_retrieval import _SELECTION_RANKS_REPORTED  # noqa: E402

DEFAULT_TOP_K = 6
DEFAULT_TOLERANCE_SECONDS = 10.0
DEFAULT_MUST_IMPROVE = ("P2", "P4")
DEFAULT_MUST_NOT_WORSEN = ("P1", "S1", "R1")
DEFAULT_CHECK_TIMEOUT_SECONDS = 30.0
FRAME_PROMPT_SYSTEM = (
    "You look at one still frame from a video and say whether it shows what a viewer is looking "
    "for. Ignore words about time or order such as \"when\", \"show me\" or \"find\": judge only "
    "whether the thing described is visible in this frame. One clear instance is enough, even if "
    "the request uses a plural. Do not identify real people. Answer with one word: yes or no."
)
STRICT_PROMPT_SYSTEM = (
    "You check one frame of a private, user-owned video against a viewer's request. Answer "
    "with one word: yes if everything the request asks to see is visible in this frame, no "
    "if any part of it is missing. Judge only what is visible; do not identify real people."
)


def strict_prompt(question: str) -> str:
    return (
        f'The viewer asked: "{question.strip()[:300]}"\n'
        "Does this frame show what the viewer asks to see? Answer yes or no."
    )


ABORT_AFTER_CASES = 2


class EvalAborted(Exception):
    pass


def case_code(case: Dict[str, Any]) -> str:
    return str(case["name"]).split()[0]


def frame_hits(starts: List[float], windows: List[List[float]], tolerance: float) -> int:
    return sum(1 for s in starts if any(window_hits([s], windows, tolerance)))


def score_run(case: Dict[str, Any], vis: Dict[str, Any], top_k: int, tolerance: float) -> Dict[str, Any]:
    windows = case["expected_windows"]
    diag = vis.get("visual_diagnostics")
    chosen = getattr(diag, "_chosen", None)
    if chosen is None:
        chosen = vis.get("visual_sources") or []
    starts = [float(c.get("shot", c.get("start")) or 0.0) for c in chosen][:top_k]
    check = dict(getattr(diag, "frame_check", None) or {})
    ranked = list(getattr(diag, "_selection_rank_shots", None) or [])
    calls = list(getattr(diag, "_frame_check_calls", None) or [])
    hits = frame_hits(starts, windows, tolerance) if windows else None
    return {
        "starts": [round(s, 1) for s in starts],
        "hits": hits,
        "precision": (hits / top_k) if hits is not None else None,
        "not_found": vis.get("visual_evidence") == NOT_FOUND,
        "check": check,
        "calls": calls,
        "correct_at_ranks_5_10": (
            frame_hits(ranked[TURN_CALLS:_SELECTION_RANKS_REPORTED], windows, tolerance) if windows and ranked else None
        ),
    }


def cost(check: Dict[str, Any], price_in: Optional[float], price_out: Optional[float]) -> Optional[float]:
    if price_in is None or price_out is None or check.get("calls_without_usage"):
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
        "download_seconds_max": max((r["checked"]["check"].get("download_ms_max", 0) for r in rows), default=0) / 1000.0,
        "vision_seconds_max": max((r["checked"]["check"].get("vision_ms_max", 0) for r in rows), default=0) / 1000.0,
        "checks": sum(r["checked"]["check"].get("checks", 0) for r in rows),
        "failed_checks": sum(r["checked"]["check"].get("failed", 0) for r in rows),
        "calls_without_usage": sum(r["checked"]["check"].get("calls_without_usage", 0) for r in rows),
        "usage_keys": sorted({k for r in rows for k in r["checked"]["check"].get("usage_keys", [])}),
        "correct_at_ranks_5_10": sum(r["checked"]["correct_at_ranks_5_10"] or 0 for r in present),
    }


def preflight(
    cases: List[Dict[str, Any]],
    retrieve: Callable[[Dict[str, Any]], Dict[str, Any]],
    download: Callable[[str, str, str], bool],
) -> Optional[str]:
    from config import settings

    saved = settings.CHAT_FRAME_CHECK_ENABLED
    try:
        settings.CHAT_FRAME_CHECK_ENABLED = False
        case = cases[0]
        chosen = getattr(retrieve(case).get("visual_diagnostics"), "_chosen", None) or []
    finally:
        settings.CHAT_FRAME_CHECK_ENABLED = saved
    if not chosen:
        return f"{case['name']}: the selection came back empty with the check off"
    if not download(str(chosen[0].get("reference") or ""), case["user_id"], case["video_hash"]):
        return f"{case['name']}: could not download the first selected screenshot"
    return None


def _check_failures(checked: List[Dict[str, Any]]) -> None:
    if not any(c["check"].get("status") in ("checked", NOT_FOUND, "failed") for c in checked):
        reasons = sorted({str(c["check"].get("reason")) for c in checked})
        raise EvalAborted(f"no case was checked ({', '.join(reasons)})")
    checks = sum(c["check"].get("checks", 0) for c in checked)
    failed = sum(c["check"].get("failed", 0) for c in checked)
    if checks and failed * 2 > checks:
        raise EvalAborted(f"{failed} of {checks} vision checks returned no answer")


def run(
    cases: List[Dict[str, Any]],
    retrieve: Callable[[Dict[str, Any]], Dict[str, Any]],
    top_k: int,
    tolerance: float,
    price_in: Optional[float] = None,
    price_out: Optional[float] = None,
    must_improve=DEFAULT_MUST_IMPROVE,
    must_not_worsen=DEFAULT_MUST_NOT_WORSEN,
    check_timeout: float = DEFAULT_CHECK_TIMEOUT_SECONDS,
) -> Dict[str, Any]:
    from config import settings

    saved = settings.CHAT_FRAME_CHECK_ENABLED, settings.CHAT_FRAME_CHECK_TIMEOUT_SECONDS
    try:
        settings.CHAT_FRAME_CHECK_ENABLED = False
        baseline = [score_run(c, retrieve(c), top_k, tolerance) for c in cases]
        settings.CHAT_FRAME_CHECK_ENABLED = True
        settings.CHAT_FRAME_CHECK_TIMEOUT_SECONDS = check_timeout
        checked = []
        for case in cases:
            checked.append(score_run(case, retrieve(case), top_k, tolerance))
            if len(checked) == ABORT_AFTER_CASES:
                _check_failures(checked)
        _check_failures(checked)
    finally:
        settings.CHAT_FRAME_CHECK_ENABLED, settings.CHAT_FRAME_CHECK_TIMEOUT_SECONDS = saved
    rows = compare(cases, baseline, checked, price_in, price_out)
    return {
        "summary": summarize(rows, top_k),
        "pass_bar": pass_bar(rows, must_improve, must_not_worsen),
        "cases": rows,
    }


def _retrieve_case(case: Dict[str, Any]) -> Dict[str, Any]:
    from evals.evaluate_visual_retrieval import _retrieve

    return asyncio.run(_retrieve(case))


def _download(reference: str, user_id: str, video_hash: str) -> bool:
    from services.chat import frame_check

    try:
        path = asyncio.run(frame_check._materialize({"frame_url": reference}, user_id, video_hash))
    except Exception as error:
        print(f"  download failed: {type(error).__name__}: {error}")
        return False
    frame_check._unlink(path)
    return bool(path)


def select_cases(cases: List[Dict[str, Any]], only: Optional[List[str]]) -> List[Dict[str, Any]]:
    if not only:
        return cases
    wanted = set(only)
    return [c for c in cases if case_code(c) in wanted]


def use_check_prompt(variant: str) -> None:
    import llm_providers
    from services.chat import frame_check

    if variant == "frame":
        llm_providers.FRAME_CHECK_SYSTEM_PROMPT = FRAME_PROMPT_SYSTEM
    elif variant == "strict":
        llm_providers.FRAME_CHECK_SYSTEM_PROMPT = STRICT_PROMPT_SYSTEM
        frame_check.check_prompt = strict_prompt


def print_calls(report: Dict[str, Any]) -> None:
    for r in report["cases"]:
        for call in r["checked"]["calls"]:
            if call.get("kind") != "check":
                continue
            print(
                f"    {r['code']} frame {call['image_id']} at {call.get('start')} s  "
                f"reference={call.get('reference')}  source={call.get('source_size')} "
                f"sent={call.get('sent_size')} ({call.get('sent_bytes', 0)} bytes)  "
                f"reply={call.get('reply')!r}  {call.get('vision_ms', '-')} ms"
            )
            print(f"      system: {call.get('system')}")
            print(f"      prompt: {call.get('prompt')!r}")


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
            f"no={check.get('no', 0)} unclear={check.get('unclear', 0)} failed={check.get('failed', 0)}  "
            f"calls={r['calls']} cost=${_fmt(r['cost_usd'], 4)}  ranks5-10={full['correct_at_ranks_5_10']}  "
            f"download={check.get('download_ms_max', 0) / 1000:.1f}s vision={check.get('vision_ms_max', 0) / 1000:.1f}s"
        )
    s = report["summary"]
    print(
        f"\n  precision@{s['top_k']}: {_fmt(s['precision_at_k_baseline'])} -> {_fmt(s['precision_at_k_checked'])}"
        f"  absent not found: {s['absent_not_found']}/{s['absent_cases']}  false not-found: {s['false_not_found']}"
        f"\n  vision calls: {s['vision_calls']} (mean {_fmt(s['mean_vision_calls'], 1)})  cost: "
        f"${_fmt(s['cost_usd_total'], 4)} total, ${_fmt(s['cost_usd_per_question'], 4)} per question  "
        f"slowest check: {s['check_seconds_max']:.1f} s (download {s['download_seconds_max']:.1f} s, "
        f"vision call {s['vision_seconds_max']:.1f} s)  correct frames at ranks 5-10: {s['correct_at_ranks_5_10']}"
        f"\n  checks: {s['checks']}, no answer: {s['failed_checks']}, answers without token usage: "
        f"{s['calls_without_usage']}, usage fields seen: {', '.join(s['usage_keys']) or 'none'}"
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
    parser.add_argument("--check-timeout", type=float, default=DEFAULT_CHECK_TIMEOUT_SECONDS,
                        help="Seconds the frame check may take per case (production: CHAT_FRAME_CHECK_TIMEOUT_SECONDS)")
    parser.add_argument("--only", nargs="*", help="Run only these case codes (the first word of the name), e.g. P2 R1")
    parser.add_argument("--check-prompt", choices=["current", "strict", "frame"], default="current",
                        help="current: production's wording; strict: the earlier wording (everything must be "
                             "visible, question verbatim); frame: lenient (one instance, named parts not required)")
    parser.add_argument("--debug", action="store_true",
                        help="Print every check: frame, image sizes, exact prompt and raw reply (also in --out)")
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
    cases = select_cases(cases, args.only)
    if not cases:
        print(f"No case matches --only {' '.join(args.only)}", file=sys.stderr)
        return 1
    use_check_prompt(args.check_prompt)
    print(f"{len(cases)} cases, at most {len(cases) * TURN_CALLS} vision calls, check prompt: {args.check_prompt}")
    problem = preflight(cases, _retrieve_case, _download)
    if problem:
        print(f"Preflight failed, no vision calls made: {problem}", file=sys.stderr)
        return 2
    print("Preflight passed: the selection survives and a screenshot downloads.")
    try:
        report = run(
            cases, _retrieve_case, args.top_k, args.tolerance_seconds, args.price_in, args.price_out,
            args.must_improve, args.must_not_worsen, args.check_timeout,
        )
    except EvalAborted as error:
        print(f"Stopped, results not usable: {error}", file=sys.stderr)
        return 3
    if args.debug:
        print_calls(report)
    print_report(report)
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
        print(f"\nWrote {args.out}")
    return 0 if all(r["status"] != "FAIL" for r in report["pass_bar"]) else 1


if __name__ == "__main__":
    sys.exit(main())
