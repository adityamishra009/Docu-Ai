import asyncio
import logging
import random
import time
from typing import Any

import httpx
from fastapi import HTTPException

from app.core.config import settings

logger = logging.getLogger(__name__)

RETRIABLE_STATUS_CODES = {429, 503}

SYSTEM_PROMPT = (
    "You are a strict document-grounded assistant. "
    "Answer the user's question using ONLY the facts in the CONTEXT block below. "
    "Cite supporting sources inline using their bracketed numbers like [1], [2]. "
    "If the CONTEXT is empty or does not contain enough information to answer, "
    "clearly state that there is not enough information in the provided documents "
    "and do not guess or use outside knowledge."
)


class _TransientLLMError(Exception):
    """Internal error signaling a retriable timeout, 429, or 503 failure."""

    def __init__(self, detail: str, allow_fallback: bool = True) -> None:
        super().__init__(detail)
        self.detail = detail
        self.allow_fallback = allow_fallback


def format_context(chunks: list[dict[str, Any]]) -> str:
    """Format retrieved chunks as numbered `[1] ...` entries inside a CONTEXT block."""
    if not chunks:
        return "CONTEXT:\n(empty)"

    lines = ["CONTEXT:"]
    for idx, chunk in enumerate(chunks, start=1):
        source = chunk.get("source", "unknown")
        chunk_index = chunk.get("chunk_index", 0)
        text = chunk.get("text", "")
        lines.append(f"[{idx}] (source: {source}, chunk: {chunk_index})\n{text}")
    return "\n\n".join(lines)


def _coerce_content_to_text(content: Any) -> str:
    """Extract non-empty text from string, list of content parts, or dict."""
    if isinstance(content, str):
        return content.strip()

    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str) and item.strip():
                parts.append(item.strip())
            elif isinstance(item, dict):
                # Skip reasoning/thinking blocks; collect actual text/output parts.
                if item.get("type") in {"reasoning", "thinking"}:
                    continue
                part_text = item.get("text") or item.get("content")
                if isinstance(part_text, str) and part_text.strip():
                    parts.append(part_text.strip())
        return "\n".join(parts).strip()

    if isinstance(content, dict):
        nested = content.get("text") or content.get("content")
        if isinstance(nested, str):
            return nested.strip()

    return ""


def _extract_message_text(data: Any) -> str:
    """Safely extract text from OpenAI-compatible chat completion payloads."""
    if not isinstance(data, dict):
        raise HTTPException(
            status_code=503,
            detail=f"Unexpected LLM payload type: {type(data).__name__} (expected JSON object).",
        )

    if "error" in data and data["error"]:
        raise HTTPException(
            status_code=503,
            detail=f"LLM endpoint returned an error payload: {data['error']}",
        )

    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise HTTPException(
            status_code=503,
            detail=f"LLM payload missing non-empty 'choices' list (keys: {list(data.keys())}).",
        )

    choice = choices[0]
    if not isinstance(choice, dict):
        raise HTTPException(
            status_code=503,
            detail=f"Unexpected choice type: {type(choice).__name__} (expected object).",
        )

    message = choice.get("message")
    if not isinstance(message, dict):
        raise HTTPException(
            status_code=503,
            detail=f"LLM choice missing 'message' object (keys: {list(choice.keys())}).",
        )

    content = message.get("content")
    text = _coerce_content_to_text(content)
    if text:
        return text

    finish_reason = choice.get("finish_reason")
    raise HTTPException(
        status_code=503,
        detail=(
            f"LLM returned empty or unsupported message content "
            f"(type={type(content).__name__}, finish_reason={finish_reason!r}, "
            f"message_keys={list(message.keys())})."
        ),
    )


def _backoff_seconds(attempt: int) -> float:
    """Compute bounded exponential backoff with jitter."""
    base = min(0.5 * (2**attempt), 4.0)
    return base + random.uniform(0.0, 0.25)


async def _call_model_with_retries(
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str],
    model: str,
    messages: list[dict[str, str]],
) -> tuple[str, int]:
    """Call a single model with bounded retries on timeout, 429, and 503."""
    max_attempts = max(1, settings.LLM_MAX_RETRIES + 1)
    payload = {
        "model": model,
        "temperature": settings.LLM_TEMPERATURE,
        "max_tokens": settings.LLM_MAX_TOKENS,
        "messages": messages,
    }

    for attempt in range(max_attempts):
        attempt_start = time.perf_counter()
        try:
            response = await client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()
            text = _extract_message_text(data)
            elapsed_ms = round((time.perf_counter() - attempt_start) * 1000, 2)
            logger.info(
                "LLM call succeeded: model=%s attempt=%d/%d duration_ms=%.2f",
                model,
                attempt + 1,
                max_attempts,
                elapsed_ms,
            )
            return text, attempt + 1
        except httpx.TimeoutException as exc:
            detail = f"LLM model '{model}' timed out after {settings.LLM_TIMEOUT_SECONDS}s."
            logger.warning("%s (attempt %d/%d)", detail, attempt + 1, max_attempts)
            if attempt + 1 < max_attempts:
                await asyncio.sleep(_backoff_seconds(attempt))
                continue
            raise _TransientLLMError(detail, allow_fallback=True) from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            detail = f"LLM model '{model}' returned HTTP {status}."
            if status in RETRIABLE_STATUS_CODES:
                logger.warning("%s (attempt %d/%d)", detail, attempt + 1, max_attempts)
                if attempt + 1 < max_attempts:
                    await asyncio.sleep(_backoff_seconds(attempt))
                    continue
                raise _TransientLLMError(
                    detail, allow_fallback=(status == 503)
                ) from exc
            raise HTTPException(status_code=503, detail=detail) from exc
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=503,
                detail=f"LLM endpoint is unreachable: {exc}",
            ) from exc
        except ValueError as exc:
            raise HTTPException(
                status_code=503,
                detail="LLM endpoint returned invalid JSON.",
            ) from exc

    raise _TransientLLMError(f"LLM model '{model}' exhausted retries.")


async def generate_answer(question: str, chunks: list[dict[str, Any]]) -> dict[str, Any]:
    """Generate a grounded answer with retries and optional fallback model."""
    context_block = format_context(chunks)
    url = f"{settings.LLM_BASE_URL.rstrip('/')}/chat/completions"

    headers = {"Content-Type": "application/json"}
    if settings.LLM_API_KEY:
        headers["Authorization"] = f"Bearer {settings.LLM_API_KEY}"

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"{context_block}\n\nQUESTION:\n{question}"},
    ]

    gen_start = time.perf_counter()
    primary_model = settings.LLM_MODEL
    fallback_model = settings.LLM_FALLBACK_MODEL.strip()

    async with httpx.AsyncClient(timeout=settings.LLM_TIMEOUT_SECONDS) as client:
        try:
            answer, attempts = await _call_model_with_retries(
                client, url, headers, primary_model, messages
            )
            return {
                "answer": answer,
                "model_used": primary_model,
                "fallback_used": False,
                "attempts": attempts,
                "generation_ms": round((time.perf_counter() - gen_start) * 1000, 2),
            }
        except _TransientLLMError as primary_err:
            if (
                primary_err.allow_fallback
                and fallback_model
                and fallback_model != primary_model
            ):
                logger.warning(
                    "Primary model '%s' failed (%s); falling back to '%s'.",
                    primary_model,
                    primary_err.detail,
                    fallback_model,
                )
                try:
                    answer, fb_attempts = await _call_model_with_retries(
                        client, url, headers, fallback_model, messages
                    )
                    return {
                        "answer": answer,
                        "model_used": fallback_model,
                        "fallback_used": True,
                        "attempts": fb_attempts,
                        "generation_ms": round(
                            (time.perf_counter() - gen_start) * 1000, 2
                        ),
                    }
                except _TransientLLMError as fb_err:
                    raise HTTPException(
                        status_code=503,
                        detail=(
                            f"Primary model failed ({primary_err.detail}) and "
                            f"fallback model failed ({fb_err.detail})."
                        ),
                    ) from fb_err

            raise HTTPException(status_code=503, detail=primary_err.detail) from primary_err
