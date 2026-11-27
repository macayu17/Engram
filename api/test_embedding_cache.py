import pytest

from api.services import embedding


def test_repeated_queries_share_encoding_without_mutable_vectors(monkeypatch: pytest.MonkeyPatch) -> None:
    class Model:
        def __init__(self, value: float) -> None:
            self.calls = 0
            self.value = value

        def encode(self, sentences: str | list[str], normalize_embeddings: bool) -> list[float]:
            self.calls += 1
            return [self.value, 0.0]

    first_model = Model(1.0)
    monkeypatch.setattr(embedding, "_model", first_model)
    first = embedding.embed("Repeated query")
    first[0] = 99
    assert embedding.embed("Repeated query") == [1.0, 0.0]
    assert first_model.calls == 1
    second_model = Model(2.0)
    monkeypatch.setattr(embedding, "_model", second_model)
    assert embedding.embed("Repeated query") == [2.0, 0.0]
    assert second_model.calls == 1
    assert embedding._cached_embedding.cache_info().maxsize == 64
    embedding.embed("x" * 8193)
    embedding.embed("x" * 8193)
    assert second_model.calls == 3
