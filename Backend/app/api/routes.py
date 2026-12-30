import io
import logging
import time
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from pypdf import PdfReader

from app.core.config import settings
from app.schemas.rag import (
    DeleteDocumentResponse,
    DocumentInfo,
    DocumentUploadResponse,
    Health,
    QueryRequest,
    QueryResponse,
    SourceChunk,
    TestChunkRequest,
    TestChunkResponse,
)
from app.services.chunking import chunk_text
from app.services.embeddings import embed_query, embed_texts
from app.services.llm import generate_answer
from app.services.vectorstore import (
    delete_document,
    list_documents,
    similarity_search,
    upsert_document,
)

router = APIRouter()
logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".txt", ".md", ".pdf"}
NO_CONTEXT_ANSWER = (
    "There is not enough information in the provided documents to answer this question."
)


def _extract_text(filename: str, raw_bytes: bytes) -> str:
    """Extract plain text from .txt, .md, or .pdf bytes."""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: .txt, .md, .pdf",
        )

    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    if ext in {".txt", ".md"}:
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(
                status_code=400,
                detail="Text file must be UTF-8 encoded.",
            ) from exc
    else:
        try:
            reader = PdfReader(io.BytesIO(raw_bytes))
            text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Could not read PDF file: {exc}",
            ) from exc

    if not text.strip():
        raise HTTPException(
            status_code=400,
            detail="No extractable text found in the uploaded document.",
        )
    return text


def _is_refusal(answer: str) -> bool:
    """Detect when the LLM explicitly refuses due to insufficient context."""
    lowered = answer.lower()
    return (
        "not enough information" in lowered
        or "do not have enough information" in lowered
        or "don't have enough information" in lowered
        or "cannot answer from the provided" in lowered
    )


@router.get("/health", response_model=Health, tags=["Health"])
def health_check() -> Health:
    """Return service health, indexed document count, and active models."""
    return Health(
        status="ok",
        documents_indexed=len(list_documents()),
        embedding_model=settings.EMBEDDING_MODEL,
        llm_model=settings.LLM_MODEL,
    )


@router.post("/documents/test-chunk", response_model=TestChunkResponse, tags=["Documents"])
def test_chunk_document(payload: TestChunkRequest) -> TestChunkResponse:
    """Split raw text into overlapping chunks for verification."""
    try:
        raw_chunks = chunk_text(
            text=payload.text,
            chunk_size=payload.chunk_size,
            chunk_overlap=payload.chunk_overlap,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    chunks = [SourceChunk(**item) for item in raw_chunks]
    return TestChunkResponse(total_chunks=len(chunks), chunks=chunks)


@router.post(
    "/documents/upload",
    response_model=DocumentUploadResponse,
    tags=["Documents"],
)
async def upload_document(file: UploadFile = File(...)) -> DocumentUploadResponse:
    """Extract text from .txt/.md/.pdf, chunk, embed, and upsert into ChromaDB."""
    filename = Path(file.filename or "").name
    if not filename:
        raise HTTPException(status_code=400, detail="Filename is required.")

    raw_bytes = await file.read()
    text = _extract_text(filename, raw_bytes)

    chunks = chunk_text(text)
    embeddings = embed_texts([c["content"] for c in chunks])
    chunks_indexed = upsert_document(source=filename, chunks=chunks, embeddings=embeddings)

    return DocumentUploadResponse(
        source=filename,
        chunks_indexed=chunks_indexed,
        characters=len(text),
    )


@router.get("/documents", response_model=list[DocumentInfo], tags=["Documents"])
def get_documents() -> list[DocumentInfo]:
    """List all indexed documents and their chunk counts."""
    return [DocumentInfo(**doc) for doc in list_documents()]


@router.delete(
    "/documents/{source}",
    response_model=DeleteDocumentResponse,
    tags=["Documents"],
)
def remove_document(source: str) -> DeleteDocumentResponse:
    """Delete all chunks for a given document source."""
    deleted = delete_document(source)
    if deleted == 0:
        raise HTTPException(status_code=404, detail=f"Document '{source}' not found.")
    return DeleteDocumentResponse(source=source, deleted_chunks=deleted)


@router.post("/query", response_model=QueryResponse, tags=["Query"])
async def query_documents(payload: QueryRequest) -> QueryResponse:
    """Retrieve relevant chunks and generate a grounded answer."""
    total_start = time.perf_counter()

    retrieval_start = time.perf_counter()
    query_embedding = embed_query(payload.question)
    hits = similarity_search(
        query_embedding=query_embedding,
        top_k=payload.top_k or settings.RETRIEVAL_TOP_K,
        min_score=settings.RELEVANCE_THRESHOLD,
        source_filter=payload.source_filter,
    )
    retrieval_ms = round((time.perf_counter() - retrieval_start) * 1000, 2)

    if not hits:
        total_ms = round((time.perf_counter() - total_start) * 1000, 2)
        logger.info(
            "Query refused (0 chunks >= %.2f): retrieval_ms=%.2f total_ms=%.2f",
            settings.RELEVANCE_THRESHOLD,
            retrieval_ms,
            total_ms,
        )
        return QueryResponse(
            answer=NO_CONTEXT_ANSWER,
            sources=[],
            refused=True,
            latency_ms=total_ms,
            retrieval_ms=retrieval_ms,
            generation_ms=0.0,
        )

    llm_result = await generate_answer(question=payload.question, chunks=hits)
    answer = llm_result["answer"]
    generation_ms = llm_result["generation_ms"]
    total_ms = round((time.perf_counter() - total_start) * 1000, 2)

    logger.info(
        "Query completed: hits=%d retrieval_ms=%.2f generation_ms=%.2f total_ms=%.2f model=%s fallback=%s",
        len(hits),
        retrieval_ms,
        generation_ms,
        total_ms,
        llm_result["model_used"],
        llm_result["fallback_used"],
    )

    sources = [
        SourceChunk(
            id=hit["id"],
            chunk_index=hit["chunk_index"],
            content=hit["text"],
            score=hit["score"],
            source=hit["source"],
            metadata=hit["metadata"],
        )
        for hit in hits
    ]

    return QueryResponse(
        answer=answer,
        sources=sources,
        refused=_is_refusal(answer),
        latency_ms=total_ms,
        retrieval_ms=retrieval_ms,
        generation_ms=generation_ms,
        model_used=llm_result["model_used"],
        fallback_used=llm_result["fallback_used"],
    )
