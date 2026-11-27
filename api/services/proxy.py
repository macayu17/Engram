import copy
import logging
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from uuid import UUID, uuid4

import asyncpg
import httpx

from api.config import settings
from api.services.providers.base import build_chat_completions_url, stringify_message_content
from api.services.provider_keys import ProviderConfigError, ResolvedProvider, resolve_user_provider
from api.services.retrieval import get_retrieval_query, log_retrieval, retrieve_memories
from api.services.users import get_workspace_provider_context


logger = logging.getLogger(__name__)
MEMORY_CONTEXT_PREFIX = "[MEMORY CONTEXT]\nThe following facts are known about this user from previous conversations:\n"
MEMORY_CONTEXT_SUFFIX = "\n[END MEMORY CONTEXT]"


@dataclass
class ProviderResponse:
    content: bytes
    status_code: int
    media_type: str


@dataclass
class ProxyResult:
    content: bytes
    status_code: int
    media_type: str
    conversation_id: UUID
    injected_count: int


@dataclass
class PreparedProxyRequest:
    body: dict[str, object]
    resolved: ResolvedProvider
    conversation_id: UUID
    injected_count: int


class ProviderStream:
    def __init__(self, client: httpx.AsyncClient, response: httpx.Response) -> None:
        self.client = client
        self.response = response
        self.status_code = response.status_code
        self.media_type = get_response_media_type(response)

    async def aiter_bytes(self) -> AsyncIterator[bytes]:
        async for chunk in self.response.aiter_bytes():
            yield chunk

    async def aread(self) -> bytes:
        return await self.response.aread()

    async def aclose(self) -> None:
        await self.response.aclose()
        await self.client.aclose()


async def prepare_proxy_request(
    user_id: UUID,
    org_id: UUID,
    external_id: str,
    requested_external_id: str | None,
    request_body: dict[str, object],
    provider: str,
    disable_injection: bool,
    db: asyncpg.Connection,
    max_memories_injected: int | None = None,
    retrieval_threshold: float | None = None,
    override_provider: str | None = None,
    override_provider_key: str | None = None,
    namespace: str = "default",
    max_memory_tokens: int | None = None,
) -> PreparedProxyRequest:
    if requested_external_id is not None and external_id != requested_external_id:
        raise PermissionError("X-Engram-User-ID does not match the authenticated user")
    conversation_id = uuid4()
    body = copy.deepcopy(request_body)
    include_personal = body.pop("engram_include_personal", False) is True
    memory_budget = body.pop("engram_memory_token_budget", max_memory_tokens)
    if memory_budget is None:
        memory_budget = settings.max_memory_tokens
    if type(memory_budget) is not int or not 0 <= memory_budget <= 32768:
        raise ValueError("engram_memory_token_budget must be an integer between 0 and 32768")
    injected_count = 0
    query = get_retrieval_query(body)
    if not disable_injection:
        try:
            async with db.transaction():
                memories = await retrieve_memories(user_id, org_id, query, db, max_memories_injected, retrieval_threshold, namespace=namespace, include_personal=include_personal, focused=True) if memory_budget else []
            memories = fit_memory_budget(memories, memory_budget)
            injected_count = len(memories)
            body = inject_memories(body, memories)
        except Exception as error:
            injected_count = 0
            logger.warning("Retrieval failed, proceeding without memories: %s", error)
        else:
            try:
                async with db.transaction():
                    await log_retrieval(user_id, org_id, str(conversation_id), query, memories, db, namespace=namespace, injected_count=injected_count, retrieval_mode="hybrid")
            except Exception as error:
                logger.warning("Failed to log retrieval: %s", error)
    user_row = await get_workspace_provider_context(user_id, org_id, db)
    if user_row is None:
        raise PermissionError("Authenticated user no longer exists")
    try:
        resolved = resolve_user_provider(
            user_row,
            override_provider=override_provider or provider,
            override_key=override_provider_key,
        )
    except ProviderConfigError as error:
        raise RuntimeError(str(error)) from error
    return PreparedProxyRequest(body, resolved, conversation_id, injected_count)


async def build_proxy_passthrough_result(
    external_id: str,
    requested_external_id: str | None,
    request_body: dict[str, object],
    provider: str,
    incoming_headers: Mapping[str, str],
) -> ProxyResult:
    if requested_external_id is not None and external_id != requested_external_id:
        raise PermissionError("X-Engram-User-ID does not match the authenticated user")
    conversation_id = uuid4()
    fallback_row = {
        "id": None,
        "external_id": external_id,
        "extraction_provider": settings.extraction_provider,
        "extraction_model": settings.extraction_model,
        "openai_api_key_encrypted": None,
        "gemini_api_key_encrypted": None,
        "anthropic_api_key_encrypted": None,
    }
    resolved = resolve_user_provider(fallback_row, override_provider=provider)
    body = copy.deepcopy(request_body)
    body.pop("engram_include_personal", None)
    body.pop("engram_memory_token_budget", None)
    provider_response = await forward_to_provider(body, resolved, incoming_headers)
    return ProxyResult(
        provider_response.content,
        provider_response.status_code,
        provider_response.media_type,
        conversation_id,
        0,
    )


def build_memory_context(memories: list[dict[str, object]]) -> str:
    if not memories:
        return ""
    facts = "\n".join(f"- {memory['content']}" for memory in memories)
    return f"{MEMORY_CONTEXT_PREFIX}{facts}{MEMORY_CONTEXT_SUFFIX}"


def fit_memory_budget(memories: list[dict[str, object]], budget: int) -> list[dict[str, object]]:
    used = len(MEMORY_CONTEXT_PREFIX.encode("utf-8")) + len(MEMORY_CONTEXT_SUFFIX.encode("utf-8"))
    for index, memory in enumerate(memories):
        used += len(str(memory["content"]).encode("utf-8")) + 2 + (1 if index else 0)
        if used > budget:
            return memories[:index]
    return memories


def inject_memories(body: dict[str, object], memories: list[dict[str, object]]) -> dict[str, object]:
    if not memories:
        return body
    memory_block = build_memory_context(memories)
    raw_messages = body.get("messages")
    messages = raw_messages if isinstance(raw_messages, list) else []
    existing_system = find_system_message(messages)
    if existing_system is not None:
        current_content = existing_system.get("content")
        existing_system["content"] = f"{memory_block}\n\n{current_content}" if isinstance(current_content, str) else memory_block
    else:
        messages.insert(0, {"role": "system", "content": memory_block})
    body["messages"] = messages
    return body


def find_system_message(messages: list[object]) -> dict[str, object] | None:
    for message in messages:
        if isinstance(message, dict) and message.get("role") == "system":
            return message
    return None


async def forward_to_provider(
    body: dict[str, object],
    resolved: ResolvedProvider,
    incoming_headers: Mapping[str, str],
) -> ProviderResponse:
    if resolved.name == "anthropic":
        return await forward_to_anthropic(body, resolved, incoming_headers)
    url = build_chat_completions_url(resolved.base_url)
    headers = build_provider_headers(resolved, incoming_headers)
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(url, headers=headers, json=body)
    except httpx.HTTPError as error:
        raise RuntimeError(f"Provider request failed: {error}") from error
    return ProviderResponse(response.content, response.status_code, get_response_media_type(response))


async def forward_to_anthropic(body: dict[str, object], resolved: ResolvedProvider, incoming_headers: Mapping[str, str]) -> ProviderResponse:
    if not resolved.api_key:
        raise RuntimeError("Anthropic API key is required for Anthropic proxy requests")
    headers = sanitize_passthrough_headers(incoming_headers)
    headers["x-api-key"] = resolved.api_key
    headers["anthropic-version"] = "2023-06-01"
    headers["content-type"] = "application/json"
    payload = convert_openai_body_to_anthropic(body)
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(f"{settings.anthropic_base_url.rstrip('/')}/messages", headers=headers, json=payload)
    except httpx.HTTPError as error:
        raise RuntimeError(f"Provider request failed: {error}") from error
    return ProviderResponse(response.content, response.status_code, get_response_media_type(response))


async def open_provider_stream(
    body: dict[str, object],
    resolved: ResolvedProvider,
    incoming_headers: Mapping[str, str],
) -> ProviderStream:
    payload = copy.deepcopy(body)
    payload["stream"] = True
    if resolved.name == "anthropic":
        if not resolved.api_key:
            raise RuntimeError("Anthropic API key is required for Anthropic proxy requests")
        url = f"{settings.anthropic_base_url.rstrip('/')}/messages"
        headers = sanitize_passthrough_headers(incoming_headers)
        headers["x-api-key"] = resolved.api_key
        headers["anthropic-version"] = "2023-06-01"
        headers["content-type"] = "application/json"
        payload = convert_openai_body_to_anthropic(payload)
        payload["stream"] = True
    else:
        url = build_chat_completions_url(resolved.base_url)
        headers = build_provider_headers(resolved, incoming_headers)
    client = httpx.AsyncClient(timeout=120)
    try:
        request = client.build_request("POST", url, headers=headers, json=payload)
        response = await client.send(request, stream=True)
    except httpx.HTTPError as error:
        await client.aclose()
        raise RuntimeError(f"Provider request failed: {error}") from error
    return ProviderStream(client, response)


def build_provider_headers(resolved: ResolvedProvider, incoming_headers: Mapping[str, str]) -> dict[str, str]:
    headers = sanitize_passthrough_headers(incoming_headers)
    headers["content-type"] = "application/json"
    if resolved.name in {"openai", "gemini"}:
        if not resolved.api_key:
            raise RuntimeError(f"{resolved.name} API key is required for proxy requests")
        headers["authorization"] = f"Bearer {resolved.api_key}"
    return headers


def sanitize_passthrough_headers(incoming_headers: Mapping[str, str]) -> dict[str, str]:
    blocked = {
        "host",
        "content-length",
        "accept-encoding",
        "connection",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
        "authorization",
        "x-api-key",
    }
    return {
        key.lower(): value
        for key, value in incoming_headers.items()
        if key.lower() not in blocked and not key.lower().startswith("x-engram-")
    }


def convert_openai_body_to_anthropic(body: dict[str, object]) -> dict[str, object]:
    messages = body.get("messages")
    anthropic_messages: list[dict[str, str]] = []
    system_parts: list[str] = []
    if isinstance(messages, list):
        for message in messages:
            if not isinstance(message, dict):
                continue
            role = message.get("role")
            content = stringify_message_content(message.get("content"))
            if not content:
                continue
            if role == "system":
                system_parts.append(content)
            elif role in {"user", "assistant"}:
                anthropic_messages.append({"role": str(role), "content": content})
    payload: dict[str, object] = {
        "model": str(body.get("model", "claude-3-5-haiku-latest")),
        "messages": anthropic_messages,
        "max_tokens": int(body.get("max_tokens", 1024)) if isinstance(body.get("max_tokens", 1024), int) else 1024,
    }
    if system_parts:
        payload["system"] = "\n\n".join(system_parts)
    temperature = body.get("temperature")
    if isinstance(temperature, int | float):
        payload["temperature"] = temperature
    return payload


def get_response_media_type(response: httpx.Response) -> str:
    content_type = response.headers.get("content-type", "application/json")
    return content_type.split(";")[0]
