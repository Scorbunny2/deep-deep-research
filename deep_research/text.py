from __future__ import annotations

MIN_CHUNK_SIZE = 140


def trim_prompt(text: str, context_size: int = 128_000) -> str:
    """A dependency-light prompt trimmer.

    The original project counts tokens with js-tiktoken. This refactor keeps the
    implementation small by using a conservative character estimate.
    """
    if not text:
        return ""

    max_chars = max(MIN_CHUNK_SIZE, context_size * 3)
    if len(text) <= max_chars:
        return text

    boundary = text.rfind("\n\n", 0, max_chars)
    if boundary < MIN_CHUNK_SIZE:
        boundary = text.rfind("\n", 0, max_chars)
    if boundary < MIN_CHUNK_SIZE:
        boundary = max_chars
    return text[:boundary]


def unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        normalized = value.strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return result
