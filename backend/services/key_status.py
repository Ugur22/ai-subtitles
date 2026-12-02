from datetime import datetime, timezone
from typing import Optional

from services.encryption import get_key_suffix
from services.supabase_service import SupabaseService


def mark_saved_key_unusable(
    user_id: Optional[str],
    provider: Optional[str],
    api_key: Optional[str],
    message: str,
    observed_at: datetime,
) -> bool:
    if not user_id or not provider or not api_key:
        return False
    try:
        response = (
            SupabaseService.get_client()
            .table("user_api_keys")
            .update({
                "is_valid": False,
                "validation_error": message,
                "validated_at": datetime.now(timezone.utc).isoformat(),
            })
            .eq("user_id", user_id)
            .eq("provider", provider)
            .eq("key_suffix", get_key_suffix(api_key))
            .eq("is_valid", True)
            .or_(f'validated_at.is.null,validated_at.lt."{observed_at.isoformat()}"')
            .execute()
        )
        changed = bool(response.data)
        if changed:
            print(f"[KeyStatus] Flagged saved {provider} key for user {user_id}: {message}")
        return changed
    except Exception as error:
        print(f"[KeyStatus] Could not flag saved {provider} key for user {user_id}: {error}")
        return False
