import json

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException

from api.routes.users import test_current_user_provider_route as check_provider_route
from api.services import provider_checks, security


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["openai", "gemini", "ollama", "anthropic"])
async def test_saved_provider_sends_one_bounded_request(monkeypatch: pytest.MonkeyPatch, provider: str) -> None:
    monkeypatch.setattr(security.settings, "provider_key_encryption_key", Fernet.generate_key().decode())
    requests: list[httpx.Request] = []
    client_type = httpx.AsyncClient

    async def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        payload = {"content": [{"type": "text", "text": "OK"}]} if provider == "anthropic" else {"choices": [{"message": {"content": "OK"}}]}
        return httpx.Response(200, json=payload)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client_type(transport=httpx.MockTransport(respond), **kwargs))
    user = {"extraction_provider": provider, "extraction_model": "saved-model", f"{provider}_api_key_encrypted": security.encrypt_provider_key("secret-key")}
    result = await provider_checks.check_saved_provider(user)

    assert len(requests) == 1
    payload = json.loads(requests[0].content)
    assert payload["max_tokens"] == 16
    assert payload["model"] == "saved-model"
    assert payload["messages"] == [{"role": "user", "content": "Reply OK."}]
    assert result["provider"] == provider
    assert result["model"] == "saved-model"
    assert result["latency_ms"] >= 0
    assert "secret-key" not in json.dumps(result)


@pytest.mark.asyncio
@pytest.mark.parametrize(("upstream", "expected"), [(401, 422), (403, 422), (429, 503), (404, 502), (500, 502), (200, 502)])
async def test_provider_failure_does_not_expose_upstream_secrets(monkeypatch: pytest.MonkeyPatch, upstream: int, expected: int) -> None:
    client_type = httpx.AsyncClient
    monkeypatch.setattr(security.settings, "openai_api_key", "secret-key")
    monkeypatch.setattr(security.settings, "engram_service_key", "")

    async def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(upstream, text="secret-key upstream diagnostic")

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client_type(transport=httpx.MockTransport(respond), **kwargs))
    with pytest.raises(HTTPException) as failure:
        await provider_checks.check_saved_provider({"extraction_provider": "openai", "extraction_model": "model"})

    assert failure.value.status_code == expected
    assert "secret-key" not in failure.value.detail


@pytest.mark.asyncio
async def test_members_cannot_spend_workspace_provider_credits() -> None:
    with pytest.raises(HTTPException) as failure:
        await check_provider_route({"role": "member"})
    assert failure.value.status_code == 403


@pytest.mark.asyncio
async def test_provider_timeout_is_reported_without_retrying(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(security.settings, "openai_api_key", "secret-key")
    monkeypatch.setattr(security.settings, "engram_service_key", "")
    attempts = 0

    async def timeout(*args: object) -> None:
        nonlocal attempts
        attempts += 1
        raise TimeoutError

    monkeypatch.setattr(provider_checks, "forward_to_provider", timeout)
    with pytest.raises(HTTPException) as failure:
        await provider_checks.check_saved_provider({"extraction_provider": "openai", "extraction_model": "model"})
    assert failure.value.status_code == 504
    assert attempts == 1
