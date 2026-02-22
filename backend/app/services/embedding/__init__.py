# services/embedding/__init__.py
from app.services.embedding.embedder import embed_texts, embed_query, get_embedder
__all__ = ["embed_texts", "embed_query", "get_embedder"]
