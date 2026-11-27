import asyncio
import json
from time import perf_counter

import asyncpg
from fastapi import HTTPException

from api.services.provider_keys import ProviderConfigError, resolve_user_provider
from api.services.providers.base import extract_chat_message_content, extract_text_content_parts
from api.services.proxy import forward_to_provider


async def check_saved_provider(user: asyncpg.Record | dict[str, object]) -> dict[str, object]:
    try:
        resolved = resolve_user_provider(user)
    except ProviderConfigError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    started = perf_counter()
    try:
        async with asyncio.timeout(20):
            response = await forward_to_provider({
                "model": resolved.model,
                "messages": [{"role": "user", "content": "Reply OK."}],
                "max_tokens": 16,
            }, resolved, {})
    except TimeoutError as error:
        raise HTTPException(status_code=504, detail="The provider test timed out. Try again when the provider is available.") from error
    except RuntimeError as error:
        raise HTTPException(status_code=502, detail="Could not connect to the saved provider. Check its address and try again.") from error
    if response.status_code in (401, 403):
        raise HTTPException(status_code=422, detail="The provider rejected the saved API key. Check the key and its permissions.")
    if response.status_code == 429:
        raise HTTPException(status_code=503, detail="The provider's quota or request limit was reached. Try again later.")
    if not 200 <= response.status_code < 300:
        raise HTTPException(status_code=502, detail=f"Provider test failed with HTTP {response.status_code}. Check the saved model and provider status.")
    try:
        payload = json.loads(response.content)
        content = extract_text_content_parts(payload.get("content")) if resolved.name == "anthropic" and isinstance(payload, dict) else extract_chat_message_content(payload)
        if not content.strip():
            raise ValueError("Empty response")
    except (ValueError, TypeError) as error:
        raise HTTPException(status_code=502, detail="The provider returned no usable text for the saved model.") from error
    return {"provider": resolved.name, "model": resolved.model, "latency_ms": round((perf_counter() - started) * 1000)}
