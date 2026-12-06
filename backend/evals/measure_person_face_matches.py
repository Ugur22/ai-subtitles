"""Compare person face matching with the old 500-match cut against reading every match.

Read-only. For one owner, video and tagged person it reports, for each approach: the face
matches, their earliest and latest times, matches per 10 minutes, the frames in the person's
padded scenes (what chat ranks by CLIP and caption), response size and time. With
--vectors it also downloads the CLIP and caption vectors of those scene frames the way
chat ranking does, to measure that stage's bytes and time.

    python evals/measure_person_face_matches.py --allow-remote \\
        --user-id <owner> --video-hash <hash> --person Bianca [--vectors] [--out result.json]

Sizes are the JSON size of the decoded rows, not wire bytes after compression.
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _clock(seconds: float) -> str:
    seconds = int(seconds)
    return f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


def _json_bytes(rows) -> int:
    return len(json.dumps(rows, separators=(",", ":"), default=str))


def _vector_download(client, user_id, video_hash, ids, columns) -> dict:
    started, size, requests = time.monotonic(), 0, 0
    for i in range(0, len(ids), 100):
        rows = (
            client.table("image_embeddings").select(columns)
            .eq("user_id", user_id).eq("video_hash", video_hash).in_("id", ids[i:i + 100])
            .execute().data or []
        )
        size += _json_bytes(rows)
        requests += 1
    return {"bytes": size, "requests": requests, "ms": round((time.monotonic() - started) * 1000)}


def _measure(name, fetch, frames, client, args) -> dict:
    from services.chat import visual_retrieval

    started = time.monotonic()
    rows, requests = fetch()
    elapsed = round((time.monotonic() - started) * 1000)
    images = {str(r["image_embedding_id"]) for r in rows}
    starts = sorted(float(r["start_time"] or 0) for r in rows)
    spans = visual_retrieval._person_scene_spans(
        {"p": [(float(r["start_time"] or 0), float(r["end_time"] or 0)) for r in rows]}
    )
    scene_ids = sorted(
        str(f["id"]) for f in frames
        if visual_retrieval._within_spans(float(f["start_time"] or 0), float(f["end_time"] or 0), spans)
    )
    per_10_min = [0] * (int(max((float(f["start_time"] or 0) for f in frames), default=0) // 600) + 1)
    for start in starts:
        per_10_min[min(int(start // 600), len(per_10_min) - 1)] += 1
    result = {
        "approach": name,
        "face_rows": len(rows),
        "images": len(images),
        "earliest": _clock(starts[0]) if starts else None,
        "latest": _clock(starts[-1]) if starts else None,
        "lowest_similarity": round(min((float(r["similarity"]) for r in rows), default=0), 3),
        "per_10_min": per_10_min,
        "scene_frames": len(scene_ids),
        "response_bytes": _json_bytes(rows),
        "requests": requests,
        "ms": elapsed,
    }
    if args.vectors:
        result["clip_vectors"] = _vector_download(client, args.user_id, args.video_hash, scene_ids, "id, embedding")
        result["caption_vectors"] = _vector_download(
            client, args.user_id, args.video_hash, scene_ids, "id, caption_embedding"
        )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--allow-remote", action="store_true")
    parser.add_argument("--user-id", required=True)
    parser.add_argument("--video-hash", required=True)
    parser.add_argument("--person", required=True)
    parser.add_argument("--vectors", action="store_true", help="also measure the scene frames' vector download")
    parser.add_argument("--out")
    args = parser.parse_args()

    from evals.safety import require_remote_opt_in
    require_remote_opt_in(args.allow_remote, "read-only face match measurement")

    from config import settings
    from services.chat import visual_retrieval
    from services.chat.context import _chat_user_id
    from services.chat.visual_refs import _load_speaker_reference_embedding
    from services.image_embedding_service import image_embedding_service
    from services.supabase_service import supabase

    token = _chat_user_id.set(args.user_id)
    try:
        reference = _load_speaker_reference_embedding(args.video_hash, args.person)
    finally:
        _chat_user_id.reset(token)
    if not reference:
        raise SystemExit(f"No face-tag reference embedding for {args.person!r} in this video.")
    client = supabase()
    threshold = settings.FACE_PRESENCE_SIMILARITY_THRESHOLD
    frames = image_embedding_service.frame_times(args.video_hash, args.user_id)

    def old():
        rows = client.rpc("match_faces_by_embedding", {
            "p_user_id": args.user_id, "target_video_hash": args.video_hash,
            "query_embedding": reference, "similarity_threshold": threshold,
        }).execute().data or []
        return rows, 1

    def new():
        calls = []

        class Counting:
            def rpc(self, *a, **kw):
                calls.append(1)
                return client.rpc(*a, **kw)

        rows = visual_retrieval._all_face_matches(Counting(), args.user_id, args.video_hash, reference, threshold)
        return rows, len(calls)

    report = {
        "video_frames": len(frames),
        "threshold": threshold,
        "results": [_measure(name, fetch, frames, client, args) for name, fetch in (("limit_500", old), ("all_pages", new))],
    }
    print(json.dumps(report, indent=2))
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
