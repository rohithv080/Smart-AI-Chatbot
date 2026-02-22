"""
services/vector_store/qdrant_service.py

ISOLATION GUARANTEE
-------------------
Every source gets its own Qdrant collection named  src_{source_id}.
The collection name is derived from the source_id, making it
structurally impossible to accidentally query another source's vectors.

All public methods require an explicit `collection_name` parameter —
there is NO default collection and NO global store.
"""
import logging
import uuid
from typing import Any

from qdrant_client import AsyncQdrantClient
from qdrant_client.http import models as qmodels
from qdrant_client.http.exceptions import UnexpectedResponse

from app.config import get_settings
from app.services.chunking.chunker import Chunk

logger = logging.getLogger(__name__)
settings = get_settings()


def _get_client() -> AsyncQdrantClient:
    """Return an async Qdrant client (module-level singleton pattern)."""
    if settings.QDRANT_API_KEY:
        return AsyncQdrantClient(
            host=settings.QDRANT_HOST,
            port=settings.QDRANT_PORT,
            api_key=settings.QDRANT_API_KEY,
            https=settings.QDRANT_HTTPS,
        )
    return AsyncQdrantClient(
        host=settings.QDRANT_HOST,
        port=settings.QDRANT_PORT,
    )


# Module-level client instance (re-used across requests)
_client: AsyncQdrantClient | None = None


def get_qdrant_client() -> AsyncQdrantClient:
    global _client
    if _client is None:
        _client = _get_client()
    return _client


# ── Collection lifecycle ──────────────────────────────────────────────────────

async def create_collection(collection_name: str) -> None:
    """
    Create a new Qdrant collection for one source.
    Idempotent: skips if already exists.
    """
    client = get_qdrant_client()
    dim = settings.embedding_dim

    try:
        await client.create_collection(
            collection_name=collection_name,
            vectors_config=qmodels.VectorParams(
                size=dim,
                distance=qmodels.Distance.COSINE,
            ),
            # Optimise for recall + speed trade-off
            hnsw_config=qmodels.HnswConfigDiff(
                m=16,
                ef_construct=100,
            ),
            # Enable on-disk payload storage for large deployments
            on_disk_payload=True,
        )
        logger.info("Created Qdrant collection: '%s' (dim=%d)", collection_name, dim)
    except UnexpectedResponse as exc:
        if "already exists" in str(exc).lower():
            logger.debug("Collection '%s' already exists — skipping create.", collection_name)
        else:
            raise


async def delete_collection(collection_name: str) -> bool:
    """
    Delete a source's Qdrant collection entirely.
    Called when a Source is deleted — ensures no vector orphans.
    Returns True if deleted, False if not found.
    """
    client = get_qdrant_client()
    try:
        result = await client.delete_collection(collection_name)
        logger.info("Deleted Qdrant collection: '%s'", collection_name)
        return bool(result)
    except UnexpectedResponse as exc:
        if "not found" in str(exc).lower():
            logger.warning("Collection '%s' not found, skipping delete.", collection_name)
            return False
        raise


async def collection_exists(collection_name: str) -> bool:
    client = get_qdrant_client()
    try:
        await client.get_collection(collection_name)
        return True
    except Exception:
        return False


# ── Upsert ────────────────────────────────────────────────────────────────────

async def upsert_chunks(
    collection_name: str,
    chunks: list[Chunk],
    embeddings: list[list[float]],
) -> int:
    """
    Store chunks + embeddings into the collection.

    Each point:
        id      = UUID derived from (source_id, chunk_index)
        vector  = embedding
        payload = {source_id, chunk_index, text, page, url, token_count}

    Returns the number of points upserted.
    """
    if len(chunks) != len(embeddings):
        raise ValueError(
            f"Mismatch: {len(chunks)} chunks vs {len(embeddings)} embeddings"
        )

    client = get_qdrant_client()
    points: list[qmodels.PointStruct] = []

    for chunk, vector in zip(chunks, embeddings):
        # Deterministic point ID: UUID v5 from (source_id + chunk_index)
        point_id = str(
            uuid.uuid5(uuid.UUID(chunk["source_id"]), str(chunk["chunk_index"]))
        )
        points.append(
            qmodels.PointStruct(
                id=point_id,
                vector=vector,
                payload={
                    "source_id": chunk["source_id"],
                    "chunk_index": chunk["chunk_index"],
                    "text": chunk["text"],
                    "token_count": chunk["token_count"],
                    "page": chunk["page"],
                    "url": chunk["url"],
                },
            )
        )

    # Batch upsert in groups of 100 to respect payload limits
    BATCH = 100
    for i in range(0, len(points), BATCH):
        await client.upsert(
            collection_name=collection_name,
            points=points[i : i + BATCH],
            wait=True,
        )

    logger.info(
        "Upserted %d points into collection '%s'", len(points), collection_name
    )
    return len(points)


# ── Search (ISOLATED retrieval) ───────────────────────────────────────────────

async def search(
    collection_name: str,
    query_vector: list[float],
    top_k: int = 6,
    score_threshold: float = 0.30,
    source_id_filter: str | None = None,
) -> list[dict[str, Any]]:
    """
    Search the collection for nearest neighbours.

    Parameters
    ----------
    collection_name  : MUST match src_{source_id} — enforced by ChatService
    query_vector     : embedded user question
    top_k            : number of results
    score_threshold  : minimum cosine similarity score
    source_id_filter : optional extra safety filter (redundant but defensive)

    Returns
    -------
    list of {"text", "score", "page", "url", "chunk_index"}
    """
    client = get_qdrant_client()

    # Optional metadata filter for extra isolation assurance
    query_filter = None
    if source_id_filter:
        query_filter = qmodels.Filter(
            must=[
                qmodels.FieldCondition(
                    key="source_id",
                    match=qmodels.MatchValue(value=source_id_filter),
                )
            ]
        )

    results = await client.search(
        collection_name=collection_name,
        query_vector=query_vector,
        limit=top_k,
        score_threshold=score_threshold,
        query_filter=query_filter,
        with_payload=True,
    )

    hits = []
    for r in results:
        payload = r.payload or {}
        hits.append(
            {
                "text": payload.get("text", ""),
                "score": round(r.score, 4),
                "page": payload.get("page"),
                "url": payload.get("url"),
                "chunk_index": payload.get("chunk_index"),
                "token_count": payload.get("token_count"),
            }
        )

    logger.debug(
        "Search in '%s': query→%d results (threshold=%.2f)",
        collection_name, len(hits), score_threshold,
    )
    return hits
