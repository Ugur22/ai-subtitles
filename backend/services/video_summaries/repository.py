from typing import Any, Dict, NamedTuple, Optional

import httpx
from fastapi import Request
from postgrest.exceptions import APIError

from services.supabase_service import SupabaseService

AUTHENTICATED_READABLE_COLUMNS = "user_id,video_hash,status,source_fingerprint,provider,model,attempt_count,error_code,summary,updated_at"


class Claim(NamedTuple):
    token: Optional[str]
    status: Optional[str]
    summary: Optional[Dict[str, Any]]


def _rpc(name: str, params: Dict[str, Any]):
    return SupabaseService.get_client().rpc(name, params).execute().data


def claim(user_id: str, video_hash: str, fingerprint: str, provider: str, model: str, key_version: str) -> Claim:
    data = _rpc("claim_video_summary", {
        "p_user_id": user_id,
        "p_video_hash": video_hash,
        "p_fingerprint": fingerprint,
        "p_provider": provider,
        "p_model": model,
        "p_key_version": key_version,
    })
    row = (data[0] if isinstance(data, list) and data else data) or {}
    return Claim(row.get("claim_token"), row.get("status"), row.get("summary"))


def _fenced(name: str, user_id: str, video_hash: str, token: str, **extra: Any) -> bool:
    params = {"p_user_id": user_id, "p_video_hash": video_hash, "p_claim_token": token}
    params.update({f"p_{key}": value for key, value in extra.items()})
    return _rpc(name, params) is True


def save_step(user_id: str, video_hash: str, token: str, tree: Dict[str, Any], done: bool) -> bool:
    return _fenced("save_video_summary_step", user_id, video_hash, token, summary=tree, done=done)


def release(user_id: str, video_hash: str, token: str) -> bool:
    return _fenced("release_video_summary", user_id, video_hash, token)


def fail(user_id: str, video_hash: str, token: str, error_code: str, error: str) -> bool:
    return _fenced("fail_video_summary", user_id, video_hash, token, error_code=error_code, error=error[:500])


def request_access_token(request: Request) -> Optional[str]:
    from middleware.auth import _get_token_from_request

    refreshed = getattr(request.state, "refreshed_tokens", None) or {}
    return refreshed.get("access_token") or _get_token_from_request(request)


def read_own(user_id: str, video_hash: str, access_token: Optional[str]) -> Optional[Dict[str, Any]]:
    if not access_token:
        return None
    try:
        with SupabaseService.user_postgrest(access_token) as client:
            response = (
                client.from_("video_summaries")
                .select(AUTHENTICATED_READABLE_COLUMNS)
                .eq("user_id", user_id)
                .eq("video_hash", video_hash)
                .limit(1)
                .execute()
            )
    except (APIError, httpx.HTTPError, RuntimeError) as e:
        print(f"[VideoSummaries] RLS read unavailable: {type(e).__name__}")
        return None
    rows = response.data or []
    return rows[0] if rows else None
