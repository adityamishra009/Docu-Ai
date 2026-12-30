from typing import Any

from app.core.config import settings

# Ordered from coarsest to finest boundary so semantic units stay intact.
DEFAULT_SEPARATORS: tuple[str, ...] = ("\n\n", "\n", ". ", "? ", "! ", " ", "")


def _split_recursive(
    text: str,
    separators: tuple[str, ...],
    chunk_size: int,
) -> list[str]:
    """Recursively split text into segments no larger than chunk_size."""
    if len(text) <= chunk_size:
        return [text]

    if not separators or separators[0] == "":
        return [text[i : i + chunk_size] for i in range(0, len(text), chunk_size)]

    sep = separators[0]
    if sep not in text:
        return _split_recursive(text, separators[1:], chunk_size)

    raw_parts = text.split(sep)
    segments: list[str] = []
    # Re-attach sentence punctuation to the preceding segment; drop whitespace-only seps.
    keep_punct = sep in (". ", "? ", "! ")

    for idx, part in enumerate(raw_parts):
        piece = f"{part}{sep.strip()}" if keep_punct and idx < len(raw_parts) - 1 else part
        if not piece:
            continue
        if len(piece) <= chunk_size:
            segments.append(piece)
        else:
            segments.extend(_split_recursive(piece, separators[1:], chunk_size))

    return segments


def chunk_text(
    text: str,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> list[dict[str, Any]]:
    """Split text into overlapping chunks and attach chunk_index metadata."""
    size = chunk_size if chunk_size is not None else settings.CHUNK_SIZE
    overlap = chunk_overlap if chunk_overlap is not None else settings.CHUNK_OVERLAP

    if size <= 0:
        raise ValueError("chunk_size must be greater than 0")
    if overlap < 0 or overlap >= size:
        raise ValueError("chunk_overlap must be >= 0 and smaller than chunk_size")

    cleaned = text.strip()
    if not cleaned:
        return []

    segments = _split_recursive(cleaned, DEFAULT_SEPARATORS, size)

    chunks: list[str] = []
    current = ""

    for seg in segments:
        candidate = f"{current} {seg}".strip() if current else seg
        if len(candidate) <= size:
            current = candidate
            continue

        if current:
            chunks.append(current)
            # Carry over up to `overlap` trailing characters to preserve context across boundaries.
            tail = current[-overlap:].lstrip() if overlap > 0 else ""
            current = f"{tail} {seg}".strip() if tail and len(f"{tail} {seg}".strip()) <= size else seg
        else:
            current = seg

    if current:
        chunks.append(current)

    return [
        {
            "chunk_index": idx,
            "content": chunk,
            "metadata": {"chunk_index": idx},
        }
        for idx, chunk in enumerate(chunks)
    ]
