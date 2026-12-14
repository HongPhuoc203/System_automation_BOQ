from __future__ import annotations

import logging
from typing import Optional, Sequence

import httpx
import litellm

from app.core.config import settings

logger = logging.getLogger(__name__)


def _strip_ollama_prefix(model: str) -> Optional[str]:
    lower = model.lower()
    if lower.startswith("ollama/"):
        return model.split("/", 1)[1]
    if lower.startswith("ollama_chat/"):
        return model.split("/", 1)[1]
    return None


def _embed_via_ollama(
    model_name: str,
    texts: list[str],
    dimensions: int,
    api_base: str,
    timeout_sec: float = 120.0,
) -> list[list[float]]:
    url = f"{api_base.rstrip('/')}/api/embed"
    payload = {
        "model": model_name,
        "input": texts,
        "dimensions": dimensions,
    }
    with httpx.Client(timeout=timeout_sec) as client:
        resp = client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()

    vectors = data.get("embeddings")
    if not isinstance(vectors, list) or len(vectors) != len(texts):
        raise ValueError(
            f"Ollama /api/embed returned invalid embeddings count: expected {len(texts)}, got {len(vectors) if isinstance(vectors, list) else type(vectors)}"
        )

    out: list[list[float]] = []
    for vec in vectors:
        vec_list = [float(x) for x in vec]
        if len(vec_list) != dimensions:
            raise ValueError(
                f"Embedding dimension mismatch for {model_name}: expected {dimensions}, got {len(vec_list)}"
            )
        out.append(vec_list)
    return out


def generate_embeddings(
    texts: Sequence[str],
    *,
    batch_size: int = 32,
    timeout_sec: float = 120.0,
) -> list[list[float]]:
    """
    Generate dense vectors matching `settings.EMBEDDING_DIMENSION`.
    - For `ollama/*` models: calls Ollama's native `/api/embed` directly so
      Matryoshka `dimensions` (e.g. 1536 for qwen3-embedding:4b) is enforced.
    - For cloud providers: delegates to `litellm.embedding`.
    """
    if not texts:
        return []

    sanitized = [t.strip() if (t and t.strip()) else "item" for t in texts]
    model = settings.LITELLM_EMBEDDING_MODEL.strip()
    dim = settings.EMBEDDING_DIMENSION
    ollama_model = _strip_ollama_prefix(model)

    all_vectors: list[list[float]] = []
    for start in range(0, len(sanitized), batch_size):
        chunk = sanitized[start : start + batch_size]
        if ollama_model is not None:
            all_vectors.extend(
                _embed_via_ollama(
                    model_name=ollama_model,
                    texts=chunk,
                    dimensions=dim,
                    api_base=settings.OLLAMA_API_BASE,
                    timeout_sec=timeout_sec,
                )
            )
        else:
            try:
                resp = litellm.embedding(
                    model=model,
                    input=chunk,
                    dimensions=dim,
                )
            except litellm.UnsupportedParamsError:
                resp = litellm.embedding(
                    model=model,
                    input=chunk,
                )
            for item in resp.data:
                vec_list = [float(x) for x in item["embedding"]]
                if len(vec_list) != dim:
                    raise ValueError(
                        f"Embedding dimension mismatch for {model}: expected {dim}, got {len(vec_list)}"
                    )
                all_vectors.append(vec_list)
    return all_vectors


def embed_single_text(text: str, *, timeout_sec: float = 30.0) -> Optional[list[float]]:
    """Best-effort single-query embedding for Hybrid Search (returns None on failure)."""
    if not text or not text.strip():
        return None
    try:
        vectors = generate_embeddings([text], batch_size=1, timeout_sec=timeout_sec)
        return vectors[0] if vectors else None
    except Exception as exc:
        logger.debug("Embedding skipped/unavailable (%s); falling back to FTS.", exc)
        return None
