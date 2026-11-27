from contextlib import asynccontextmanager
from uuid import uuid4

import pytest

from api.services import proxy
from api.services.provider_keys import ResolvedProvider


@pytest.mark.parametrize("content", ["User prefers FastAPI", "用户喜欢茶 ☕"])
def test_memory_budget_includes_wrapper_and_preserves_complete_facts(content: str) -> None:
    memories = [{"content": content}, {"content": "A second fact"}]
    first_size = len(proxy.build_memory_context(memories[:1]).encode("utf-8"))
    full_size = len(proxy.build_memory_context(memories).encode("utf-8"))

    assert proxy.fit_memory_budget(memories, first_size) == memories[:1]
    assert proxy.fit_memory_budget(memories, first_size - 1) == []
    assert proxy.fit_memory_budget(memories, full_size) == memories
    assert proxy.fit_memory_budget(memories, 0) == []


@pytest.mark.asyncio
async def test_proxy_applies_budget_before_injection_and_logging(monkeypatch: pytest.MonkeyPatch) -> None:
    candidates = [{"id": uuid4(), "content": "First ranked fact", "score": 0.9}, {"id": uuid4(), "content": "Second ranked fact", "score": 0.8}]
    logged: list[dict[str, object]] = []

    class Database:
        @asynccontextmanager
        async def transaction(self):
            yield

    async def retrieve(*args: object, **kwargs: object) -> list[dict[str, object]]:
        return candidates

    async def log(user_id: object, org_id: object, conversation_id: str, query: str, memories: list[dict[str, object]], db: object, **kwargs: object) -> None:
        logged.extend(memories)
        assert kwargs["injected_count"] == 1

    async def context(*args: object) -> dict[str, object]:
        return {"extraction_provider": "openai"}

    monkeypatch.setattr(proxy, "retrieve_memories", retrieve)
    monkeypatch.setattr(proxy, "log_retrieval", log)
    monkeypatch.setattr(proxy, "get_workspace_provider_context", context)
    monkeypatch.setattr(proxy, "resolve_user_provider", lambda *args, **kwargs: ResolvedProvider("openai", "test", "https://provider.test", "model", "test"))
    budget = len(proxy.build_memory_context(candidates[:1]).encode("utf-8"))
    body = {"messages": [{"role": "user", "content": "My preferences?"}], "engram_memory_token_budget": budget}
    prepared = await proxy.prepare_proxy_request(uuid4(), uuid4(), "user", None, body, "openai", False, Database())

    assert prepared.injected_count == 1
    assert logged == candidates[:1]
    assert "First ranked fact" in prepared.body["messages"][0]["content"]
    assert "Second ranked fact" not in prepared.body["messages"][0]["content"]
    assert "engram_memory_token_budget" not in prepared.body
    assert len(body["messages"]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("budget", [-1, 32769, True, "100", 1.5])
async def test_proxy_rejects_invalid_memory_budget(budget: object) -> None:
    with pytest.raises(ValueError, match="engram_memory_token_budget"):
        await proxy.prepare_proxy_request(uuid4(), uuid4(), "user", None, {"engram_memory_token_budget": budget}, "openai", False, object())
