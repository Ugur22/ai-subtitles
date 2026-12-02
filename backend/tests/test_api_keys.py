import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from routers import keys
from services.key_validator import KeyCheck
from user_api_keys_fake import install_keys_router


def _setup(monkeypatch, rows, verdict):
    return install_keys_router(monkeypatch, keys, rows, verdict)


def _add(provider, api_key):
    request = SimpleNamespace(state=SimpleNamespace(user={"id": "user-1"}))
    body = keys.AddKeyRequest(provider=provider, api_key=api_key)
    return asyncio.run(keys.add_key.__wrapped__(request, body))


def test_invalid_key_is_rejected_and_not_saved(monkeypatch):
    table = _setup(monkeypatch, [], KeyCheck(False, "Invalid API key"))

    with pytest.raises(HTTPException) as excinfo:
        _add("openai", "sk-wrong")

    assert excinfo.value.status_code == 400
    assert "Invalid API key" in excinfo.value.detail
    assert table.rows == []
    assert table.writes == []


def test_valid_key_is_saved_as_valid(monkeypatch):
    table = _setup(monkeypatch, [], KeyCheck(True))

    _add("openai", "sk-good-1234")

    assert len(table.rows) == 1
    row = table.rows[0]
    assert row["is_valid"] is True
    assert row["encrypted_key"] == "enc:sk-good-1234"
    assert row["validated_at"]


def test_invalid_replacement_keeps_existing_working_key(monkeypatch):
    existing = {
        "id": "row-1",
        "user_id": "user-1",
        "provider": "xai",
        "encrypted_key": "enc:old-good",
        "is_valid": True,
    }
    table = _setup(monkeypatch, [existing], KeyCheck(False, "Invalid API key"))

    with pytest.raises(HTTPException):
        _add("xai", "xai-wrong")

    assert table.rows == [existing]
    assert existing["encrypted_key"] == "enc:old-good"
    assert table.writes == []
