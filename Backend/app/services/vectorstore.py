from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

import chromadb
from chromadb.api.models.Collection import Collection

from app.core.config import settings


@lru_cache(maxsize=1)
def _get_client() -> chromadb.PersistentClient:
    """Create and cache a persistent ChromaDB client."""
    return chromadb.PersistentClient(path=settings.CHROMA_PERSIST_DIRECTORY)


def _get_collection() -> Collection:
    """Return the configured cosine-similarity collection, recreating if space differs."""
    client = _get_client()
    collection = client.get_or_create_collection(
        name=settings.CHROMA_COLLECTION,
        metadata={"hnsw:space": "cosine"},
    )
    space = (collection.metadata or {}).get("hnsw:space")
    if space != "cosine":
        client.delete_collection(name=settings.CHROMA_COLLECTION)
        collection = client.create_collection(
            name=settings.CHROMA_COLLECTION,
            metadata={"hnsw:space": "cosine"},
        )
    return collection


def upsert_document(
    source: str,
    chunks: list[dict[str, Any]],
    embeddings: list[list[float]],
) -> int:
    """Replace existing chunks for `source` and store new chunks with embeddings."""
    if not chunks:
        return 0
    if len(chunks) != len(embeddings):
        raise ValueError("chunks and embeddings must have the same length")

    # Remove prior chunks for this source so re-uploads never leave stale data.
    delete_document(source)

    collection = _get_collection()
    ingested_at = datetime.now(timezone.utc).isoformat()

    ids = [f"{source}::{chunk['chunk_index']}" for chunk in chunks]
    documents = [chunk["content"] for chunk in chunks]
    metadatas = [
        {
            "source": source,
            "chunk_index": chunk["chunk_index"],
            "characters": len(chunk["content"]),
            "ingested_at": ingested_at,
        }
        for chunk in chunks
    ]

    collection.upsert(
        ids=ids,
        documents=documents,
        embeddings=embeddings,
        metadatas=metadatas,
    )
    return len(chunks)


def similarity_search(
    query_embedding: list[float],
    top_k: int,
    min_score: float,
    source_filter: str | None = None,
) -> list[dict[str, Any]]:
    """Search for chunks above `min_score`, sorted descending by cosine similarity."""
    collection = _get_collection()
    total = collection.count()
    if total == 0:
        return []

    query_kwargs: dict[str, Any] = {
        "query_embeddings": [query_embedding],
        "n_results": min(top_k, total),
        "include": ["documents", "metadatas", "distances"],
    }
    if source_filter:
        query_kwargs["where"] = {"source": source_filter}

    results = collection.query(**query_kwargs)

    ids = (results.get("ids") or [[]])[0]
    docs = (results.get("documents") or [[]])[0]
    metas = (results.get("metadatas") or [[]])[0]
    distances = (results.get("distances") or [[]])[0]

    hits: list[dict[str, Any]] = []
    for chunk_id, text, meta, distance in zip(ids, docs, metas, distances):
        score = 1.0 - float(distance)
        if score < min_score:
            continue
        meta_dict = dict(meta or {})
        hits.append(
            {
                "id": chunk_id,
                "text": text,
                "score": round(score, 4),
                "source": meta_dict.get("source", ""),
                "chunk_index": int(meta_dict.get("chunk_index", 0)),
                "metadata": meta_dict,
            }
        )

    hits.sort(key=lambda item: item["score"], reverse=True)
    return hits


def list_documents() -> list[dict[str, Any]]:
    """Return all indexed sources along with their chunk counts."""
    collection = _get_collection()
    if collection.count() == 0:
        return []

    records = collection.get(include=["metadatas"])
    counts: dict[str, int] = {}
    for meta in records.get("metadatas") or []:
        source = (meta or {}).get("source")
        if source:
            counts[source] = counts.get(source, 0) + 1

    return [{"source": source, "chunks": count} for source, count in sorted(counts.items())]


def delete_document(source: str) -> int:
    """Delete all chunks belonging to `source` and return the number deleted."""
    collection = _get_collection()
    existing = collection.get(where={"source": source}, include=[])
    ids = existing.get("ids") or []
    if not ids:
        return 0
    collection.delete(ids=ids)
    return len(ids)
