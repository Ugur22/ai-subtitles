import functools
import json
import time
from dataclasses import asdict, dataclass, field
from typing import Optional

CLUSTER_GAP_SECONDS = 15.0


def _start(result: dict) -> float:
    return float((result.get("metadata") or {}).get("start") or 0.0)


def _shot_time(result: dict) -> float:
    reference = str(result.get("screenshot_url") or result.get("screenshot_path") or "")
    stem = reference.split("?", 1)[0].rsplit("/", 1)[-1].rsplit(".", 1)[0]
    try:
        return float(stem)
    except ValueError:
        return _start(result)


def _frame_id(result: dict) -> Optional[str]:
    image_id = (result.get("metadata") or {}).get("image_embedding_id")
    return str(image_id) if image_id else None


def _round(value) -> Optional[float]:
    return round(float(value), 4) if isinstance(value, (int, float)) else None


def _never_raises(method):
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except Exception as error:
            self.incomplete = f"{method.__name__}: {type(error).__name__}"
            return None
    return wrapper


def time_clusters(starts: list[float], gap: float = CLUSTER_GAP_SECONDS) -> int:
    clusters = 0
    previous = None
    for start in sorted(starts):
        if previous is None or start - previous > gap:
            clusters += 1
        previous = start
    return clusters


def temporal_spread(starts: list[float]) -> dict:
    ordered = sorted(starts)
    gaps = [b - a for a, b in zip(ordered, ordered[1:])]
    return {
        "clusters": time_clusters(ordered),
        "span_seconds": round(ordered[-1] - ordered[0], 2) if ordered else 0.0,
        "min_gap_seconds": round(min(gaps), 2) if gaps else None,
    }


@dataclass
class VisualDiagnostics:
    eligible_frames: Optional[int] = None
    path: str = "search"
    strategies: dict = field(default_factory=dict)
    excluded: dict = field(default_factory=dict)
    timings_ms: dict = field(default_factory=dict)
    pool: dict = field(default_factory=dict)
    selected: list = field(default_factory=list)
    temporal: dict = field(default_factory=dict)
    error: Optional[str] = None
    incomplete: Optional[str] = None
    pool_ids: list = field(default_factory=list)
    selected_ids: list = field(default_factory=list)
    frame_check: Optional[dict] = None
    _selection_rank_starts: list = field(default_factory=list)
    _selection_rank_shots: list = field(default_factory=list)
    _chosen: list = field(default_factory=list)
    _frame_check_calls: list = field(default_factory=list)
    _started: float = field(default_factory=time.monotonic)

    @_never_raises
    def strategy(self, name: str, returned: int, added: int) -> None:
        entry = self.strategies.setdefault(name, {"returned": 0, "added": 0, "calls": 0})
        entry["returned"] += returned
        entry["added"] += added
        entry["calls"] += 1

    @_never_raises
    def exclude(self, reason: str, count: int) -> None:
        if count > 0:
            self.excluded[reason] = self.excluded.get(reason, 0) + count

    @_never_raises
    def timed(self, stage: str, started: float) -> None:
        elapsed = (time.monotonic() - started) * 1000.0
        self.timings_ms[stage] = round(self.timings_ms.get(stage, 0.0) + elapsed, 1)

    @_never_raises
    def record_timings(self, prefix: str, timings_ms: dict) -> None:
        for step, elapsed in timings_ms.items():
            key = f"{prefix}.{step}"
            self.timings_ms[key] = round(self.timings_ms.get(key, 0.0) + elapsed, 1)

    @_never_raises
    def record_pool(self, candidates: list[dict]) -> None:
        by_source: dict[str, int] = {}
        for result in candidates:
            source = result.get("source") or "clip"
            by_source[source] = by_source.get(source, 0) + 1
        self.pool = {
            "size": len(candidates),
            "with_caption": sum(1 for r in candidates if r.get("caption")),
            "by_source": by_source,
        }
        self.pool_ids = [i for i in (_frame_id(r) for r in candidates) if i]

    @_never_raises
    def record_selection(self, selected: list[dict]) -> None:
        self.selected = [
            {
                "source": result.get("source") or "clip",
                "has_caption": bool(result.get("caption")),
                "clip": _round(result.get("similarity")),
                "caption": _round(result.get("caption_similarity")),
                "hybrid": _round(result.get("hybrid_score")),
                "face": _round(result.get("face_score")),
            }
            for result in selected
        ]
        self.selected_ids = [i for i in (_frame_id(r) for r in selected) if i]
        self.temporal = temporal_spread([_start(r) for r in selected])

    @_never_raises
    def record_chosen(self, chosen: list[dict]) -> None:
        self._chosen = [
            {
                "start": round(_start(r), 2),
                "shot": round(_shot_time(r), 2),
                "reference": r.get("screenshot_url") or r.get("screenshot_path"),
            }
            for r in chosen
        ]

    @_never_raises
    def record_selection_ranks(self, ranked: list[dict]) -> None:
        self._selection_rank_starts = [round(_start(r), 2) for r in ranked]
        self._selection_rank_shots = [round(_shot_time(r), 2) for r in ranked]

    def log_dict(self) -> dict:
        logged = {
            name: value for name, value in asdict(self).items()
            if not name.startswith("_") and not name.endswith("_ids")
        }
        logged["timings_ms"]["total"] = round((time.monotonic() - self._started) * 1000.0, 1)
        return logged

    @_never_raises
    def log(self) -> None:
        print(f"[visual-diag] {json.dumps(self.log_dict(), sort_keys=True)}")
