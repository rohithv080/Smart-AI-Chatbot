"""
services/embedding/embedder.py

Three-provider embedding service:
  - openai  → text-embedding-3-large (3072-dim) — best quality, paid
  - hf      → HuggingFace Inference API (384-dim) — FREE, instant, no GPU
  - bge     → BAAI/bge-small-en-v1.5 (384-dim) — free, LOCAL cpu (slower)
"""
import asyncio
import logging
from functools import lru_cache
from typing import Protocol

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


# ── Provider Protocol ─────────────────────────────────────────────────────────

class EmbedderProtocol(Protocol):
    async def embed_texts(self, texts: list[str]) -> list[list[float]]: ...
    async def embed_query(self, text: str) -> list[float]: ...


# ── OpenAI Provider ───────────────────────────────────────────────────────────

class OpenAIEmbedder:
    """
    Async OpenAI Embedding client with batching (max 2048 inputs per call).
    Uses text-embedding-3-large by default → 3072 dimensions.
    """

    _BATCH_SIZE = 256  # conservative to stay under rate limits

    def __init__(self) -> None:
        import openai
        self._client = openai.AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        self._model = settings.OPENAI_EMBEDDING_MODEL
        logger.info("OpenAI Embedder initialised: model=%s", self._model)

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a list of texts — batches automatically to avoid rate limits."""
        all_embeddings: list[list[float]] = []

        for i in range(0, len(texts), self._BATCH_SIZE):
            batch = texts[i : i + self._BATCH_SIZE]
            response = await self._client.embeddings.create(
                model=self._model,
                input=batch,
                encoding_format="float",
            )
            batch_embeddings = [item.embedding for item in response.data]
            all_embeddings.extend(batch_embeddings)

        return all_embeddings

    async def embed_query(self, text: str) -> list[float]:
        """Embed a single query string."""
        result = await self.embed_texts([text])
        return result[0]


# ── BGE Provider (open-source, local) ────────────────────────────────────────

class BGEEmbedder:
    """
    Local embedding using sentence-transformers + BAAI/bge-large-en-v1.5.
    Runs inference in a thread pool to keep the async event loop unblocked.
    """

    def __init__(self) -> None:
        from sentence_transformers import SentenceTransformer
        self._model = SentenceTransformer(settings.BGE_MODEL_NAME)
        # BGE models benefit from this instruction prefix on queries
        self._query_instruction = "Represent this sentence for searching relevant passages: "
        logger.info("BGE Embedder initialised: model=%s", settings.BGE_MODEL_NAME)

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        loop = asyncio.get_event_loop()
        embeddings = await loop.run_in_executor(
            None,
            lambda: self._model.encode(
                texts,
                normalize_embeddings=True,
                batch_size=64,        # process 64 texts at a time for better CPU throughput
                show_progress_bar=False,
                convert_to_numpy=True,
            ).tolist()
        )
        return embeddings

    async def embed_query(self, text: str) -> list[float]:
        # BGE uses a special instruction prefix for queries
        prefixed = f"{self._query_instruction}{text}"
        loop = asyncio.get_event_loop()
        embedding = await loop.run_in_executor(
            None,
            lambda: self._model.encode([prefixed], normalize_embeddings=True)[0].tolist(),
        )
        return embedding


# ── HuggingFace Inference API Provider (free, fast) ──────────────────────────

class HuggingFaceEmbedder:
    """
    Uses the HuggingFace Inference API via huggingface_hub.InferenceClient.
    Model: sentence-transformers/all-MiniLM-L6-v2 → 384 dims.
    Runs on HF servers — no local GPU/CPU compute needed.
    Free tier requires a HF token. Get one at https://huggingface.co/settings/tokens
    """

    _BATCH_SIZE = 64

    def __init__(self) -> None:
        from huggingface_hub import InferenceClient
        self._model = settings.HF_EMBEDDING_MODEL
        self._client = InferenceClient(
            model=self._model,
            token=settings.HF_API_TOKEN,
        )
        logger.info("HuggingFace Embedder initialised: model=%s", self._model)

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        loop = asyncio.get_event_loop()
        all_embeddings: list[list[float]] = []
        for i in range(0, len(texts), self._BATCH_SIZE):
            batch = texts[i : i + self._BATCH_SIZE]
            result = await loop.run_in_executor(
                None,
                lambda b=batch: self._client.feature_extraction(b),
            )
            import numpy as np
            arr = np.asarray(result)
            # shape can be (N, dim) or (N, 1, dim) depending on model — squeeze
            if arr.ndim == 3:
                arr = arr[:, 0, :]
            all_embeddings.extend(arr.tolist())
        return all_embeddings

    async def embed_query(self, text: str) -> list[float]:
        result = await self.embed_texts([text])
        return result[0]


# ── Factory ───────────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def get_embedder() -> EmbedderProtocol:
    """
    Return a cached embedder singleton.
    Provider is chosen by EMBEDDING_PROVIDER setting.
    """
    provider = settings.EMBEDDING_PROVIDER.lower()
    if provider == "openai":
        return OpenAIEmbedder()
    elif provider == "hf":
        return HuggingFaceEmbedder()
    elif provider == "bge":
        return BGEEmbedder()
    else:
        raise ValueError(f"Unknown EMBEDDING_PROVIDER: {provider!r}. Use 'openai', 'hf', or 'bge'.")


# ── Convenience functions ─────────────────────────────────────────────────────

async def embed_texts(texts: list[str]) -> list[list[float]]:
    return await get_embedder().embed_texts(texts)


async def embed_query(text: str) -> list[float]:
    return await get_embedder().embed_query(text)
