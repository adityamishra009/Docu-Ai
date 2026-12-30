from typing import Any

from pydantic import BaseModel, Field


class Health(BaseModel):
    """Health check response."""

    status: str = "ok"
    documents_indexed: int = 0
    embedding_model: str
    llm_model: str


class DocumentInfo(BaseModel):
    """Summary of an indexed document."""

    source: str
    chunks: int


class DocumentUploadResponse(BaseModel):
    """Response returned after ingesting a document."""

    source: str
    chunks_indexed: int
    characters: int


class DeleteDocumentResponse(BaseModel):
    """Response returned after deleting a document."""

    source: str
    deleted_chunks: int


class QueryRequest(BaseModel):
    """Request payload for RAG question answering."""

    question: str = Field(..., min_length=1)
    top_k: int | None = Field(default=None, ge=1, le=20)
    source_filter: str | None = None


class SourceChunk(BaseModel):
    """A single document chunk with its metadata and optional relevance score."""

    id: str | None = None
    chunk_index: int
    content: str
    score: float | None = None
    source: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class QueryResponse(BaseModel):
    """RAG answer paired with supporting source chunks and latency."""

    answer: str
    sources: list[SourceChunk] = Field(default_factory=list)
    refused: bool = False
    latency_ms: float
    retrieval_ms: float | None = None
    generation_ms: float | None = None
    model_used: str | None = None
    fallback_used: bool = False


class TestChunkRequest(BaseModel):
    """Request payload for testing the recursive text chunker."""

    text: str = Field(..., min_length=1)
    chunk_size: int | None = Field(default=None, gt=0)
    chunk_overlap: int | None = Field(default=None, ge=0)


class TestChunkResponse(BaseModel):
    """Response payload returning generated chunks for inspection."""

    total_chunks: int
    chunks: list[SourceChunk]
