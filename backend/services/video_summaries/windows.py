"""Pure windowing: transcript segments -> scenes -> acts, and the source fingerprint."""
import hashlib
import json
from typing import Dict, List

from services.chat.segments import _format_segment_time, _segment_bounds, _segment_text

SCENE_SECONDS = 150.0
SCENES_PER_ACT = 4
MAX_SCENE_CHARS = 8000
_FILLER = {"", "[no speech]", "[music]", "..."}


def _is_filler(text: str) -> bool:
    return text.strip().lower() in _FILLER


def build_scenes(segments: List[Dict], target_seconds: float = SCENE_SECONDS) -> List[Dict]:
    """Cut the transcript into ~target_seconds windows on segment boundaries.

    Each scene is {"start", "end", "lines"}; filler segments ("[No speech]") are dropped,
    and a window with only filler produces no scene.
    """
    scenes: List[Dict] = []
    current: Dict | None = None
    for segment in segments or []:
        text = _segment_text(segment)
        if _is_filler(text):
            continue
        start, end, _, _ = _segment_bounds(segment)
        if current is None or start - current["start"] >= target_seconds:
            current = {"start": start, "end": end, "lines": []}
            scenes.append(current)
        speaker = segment.get("speaker") or "SPEAKER_00"
        current["lines"].append(f"[{_format_segment_time(start)}] {speaker}: {text}")
        current["end"] = max(current["end"], end)
    return scenes


def scene_text(scene: Dict, max_chars: int = MAX_SCENE_CHARS) -> str:
    text = "\n".join(scene["lines"])
    return text if len(text) <= max_chars else text[:max_chars] + "\n[...]"


def act_ranges(scene_count: int, per_act: int = SCENES_PER_ACT) -> List[range]:
    return [range(i, min(i + per_act, scene_count)) for i in range(0, scene_count, per_act)]


def fingerprint(segments: List[Dict]) -> str:
    """Changes when timing, text or speaker labels change (a speaker rename regenerates)."""
    rows = []
    for segment in segments or []:
        start, end, _, _ = _segment_bounds(segment)
        rows.append([round(start, 3), round(end, 3), segment.get("speaker") or "", _segment_text(segment)])
    payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
