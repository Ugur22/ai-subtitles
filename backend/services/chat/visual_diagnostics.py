"""Per-request diagnostics for screenshot retrieval.

Collected while `_retrieve_visual_context` runs, logged as one `[visual-diag]` JSON line
and returned to in-process callers (the visual retrieval eval). The log line holds counts,
scores and timings only: no frame ids, URLs or captions. Frame ids stay on the object for
the eval, which needs them to measure repeats; nothing in the chat API returns them.
"""
import functools
import json
import time
from dataclasses import dataclass, field
from typing import Optional

# Selected frames closer together than this count as one moment of the video.
CLUSTER_GAP_SECONDS = 15.0


def _start(result: dict) -> float:
    return float((result.get("metadata") or {}).get("start") or 0.0)


def _frame_id(result: dict) -> Optional[str]:
    image_id = (result.get("metadata") or {}).get("image_embedding_id")
    return str(image_id) if image_id else None


def _round(value) -> Optional[float]:
    return round(float(value), 4) if isinstance(value, (int, float)) else None


def _never_raises(method):
    """Diagnostics must never change retrieval: a failure only marks the record incomplete."""
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except Exception as error:
            self.incomplete = f"{method.__name__}: {type(error).__name__}"
            return None
    return wrapper


def time_clusters(starts: list[float], gap: float = CLUSTER_GAP_SECONDS) -> int:
    """How many distinct moments the starts cover: neighbours within `gap` seconds merge."""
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
    rounds: int = 1
    vision_calls: int = 0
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
    def caption_merge(self, strategy: str, caption_results: list[dict], added: int, min_similarity: float) -> None:
        below = sum(1 for r in caption_results if float(r.get("similarity") or 0.0) < min_similarity)
        self.strategy(strategy, len(caption_results), added)
        self.exclude("caption_below_min_similarity", below)
        self.exclude("caption_already_in_pool", len(caption_results) - below - added)

    def log_dict(self) -> dict:
        return {
            "eligible_frames": self.eligible_frames,
            "path": self.path,
            "rounds": self.rounds,
            "vision_calls": self.vision_calls,
            "strategies": self.strategies,
            "pool": self.pool,
            "excluded": self.excluded,
            "selected": self.selected,
            "temporal": self.temporal,
            "timings_ms": {**self.timings_ms, "total": round((time.monotonic() - self._started) * 1000.0, 1)},
            "error": self.error,
            "incomplete": self.incomplete,
        }

    @_never_raises
    def log(self) -> None:
        print(f"[visual-diag] {json.dumps(self.log_dict(), sort_keys=True)}")
