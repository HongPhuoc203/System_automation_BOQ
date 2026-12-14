from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from app.core.config import settings
from app.services.embeddings import generate_embeddings


def test_ollama_embeddings_sends_matryoshka_dimensions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "LITELLM_EMBEDDING_MODEL", "ollama/qwen3-embedding:4b")
    monkeypatch.setattr(settings, "EMBEDDING_DIMENSION", 1536)
    monkeypatch.setattr(settings, "OLLAMA_API_BASE", "http://host.docker.internal:11434")

    captured: dict[str, Any] = {}

    class FakeResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return {"embeddings": [[0.1] * 1536, [0.2] * 1536]}

    class FakeClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> "FakeClient":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def post(self, url: str, json: dict[str, Any]) -> FakeResp:
            captured["url"] = url
            captured["json"] = json
            return FakeResp()

    with patch("app.services.embeddings.httpx.Client", FakeClient):
        vecs = generate_embeddings(["Ống đồng Ø15.9", "Dàn lạnh cassette 14kW"], batch_size=16)

    assert captured["url"] == "http://host.docker.internal:11434/api/embed"
    assert captured["json"]["model"] == "qwen3-embedding:4b"
    assert captured["json"]["dimensions"] == 1536
    assert len(vecs) == 2
    assert len(vecs[0]) == 1536


def test_ollama_embeddings_rejects_wrong_dimension(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "LITELLM_EMBEDDING_MODEL", "ollama/qwen3-embedding:4b")
    monkeypatch.setattr(settings, "EMBEDDING_DIMENSION", 1536)

    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    fake_resp.json.return_value = {"embeddings": [[0.1] * 2560]}

    fake_client = MagicMock()
    fake_client.__enter__.return_value.post.return_value = fake_resp

    with patch("app.services.embeddings.httpx.Client", return_value=fake_client):
        with pytest.raises(ValueError, match="dimension mismatch"):
            generate_embeddings(["test"])
