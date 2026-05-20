from __future__ import annotations

import re


class MemoryCompressor:
    def compress(self, query: str, text: str, *, max_chars: int = 1_200) -> str:
        if len(text) <= max_chars:
            return text
        query_terms = set(_terms(query))
        sentences = _sentences(text)
        if not sentences:
            return text[:max_chars]

        scored: list[tuple[float, int, str]] = []
        for index, sentence in enumerate(sentences):
            terms = set(_terms(sentence))
            overlap = len(query_terms & terms)
            density = overlap / max(1, len(terms))
            length_bonus = min(len(sentence), 240) / 240
            scored.append((overlap + density + length_bonus * 0.2, index, sentence))

        selected = sorted(scored, key=lambda item: item[0], reverse=True)
        output: list[tuple[int, str]] = []
        total = 0
        for _, index, sentence in selected:
            if total + len(sentence) + 1 > max_chars:
                continue
            output.append((index, sentence))
            total += len(sentence) + 1
            if total >= max_chars * 0.8:
                break
        if not output:
            return text[:max_chars]
        return " ".join(sentence for _, sentence in sorted(output))


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[。！？.!?])\s+|\n+", text)
    return [part.strip() for part in parts if part.strip()]


def _terms(text: str) -> list[str]:
    return [term.lower() for term in re.findall(r"[\w\u4e00-\u9fff]+", text)]
