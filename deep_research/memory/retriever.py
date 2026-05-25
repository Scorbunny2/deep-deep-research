from __future__ import annotations

from .compressor import MemoryCompressor
from .store import MemoryStore


class MemoryRetriever:
    def __init__(
        self,
        store: MemoryStore | None = None,
        compressor: MemoryCompressor | None = None,
    ) -> None:
        self.store = store or MemoryStore()
        self.compressor = compressor or MemoryCompressor()

    def retrieve_context(
        self,
        query: str,
        *,
        limit: int = 5,
        max_item_chars: int = 1_200,
    ) -> list[str]:
        context: list[str] = []
        seen: set[str] = set()
        core = self.store.load_core(max_lines=80, max_chars=6_000)
        if core:
            context.append("[core]\n" + self.compressor.compress(query, core, max_chars=max_item_chars))

        for row in self.store.search_summaries(query, limit=limit):
            key = f"summary:{row['id']}"
            if key in seen:
                continue
            seen.add(key)
            text = self.compressor.compress(query, row["content"], max_chars=max_item_chars)
            context.append(f"[summary:{row['importance']}:fts] {text}")

        for row in self.store.search_insights(query, limit=limit):
            key = f"insight:{row['id']}"
            if key in seen:
                continue
            seen.add(key)
            text = self.compressor.compress(query, row["content"], max_chars=max_item_chars)
            context.append(f"[insight:{row['importance']}:fts] {text}")

        vector_limit = limit * 4 if self.store.user_id is not None else limit
        for hit in self.store.vector_search(query, limit=vector_limit):
            key = f"{hit.target_type}:{hit.target_id}"
            if key in seen:
                continue
            seen.add(key)
            if hit.target_type == "memory":
                row = self.store.get_memory(hit.target_id)
                if row is not None:
                    text = self.compressor.compress(query, row["content"], max_chars=max_item_chars)
                    context.append(f"[{row['type']}:vector:{hit.score:.2f}] {text}")
            elif hit.target_type == "evidence":
                row = self.store.get_evidence(hit.target_id)
                if row is not None:
                    text = self.compressor.compress(query, row["claim"], max_chars=max_item_chars)
                    context.append(
                        f"[evidence:{row['source_type'] or 'unknown'}:"
                        f"{row['source_quality']}:vector:{hit.score:.2f}] "
                        f"{text} Title: {row['title'] or 'unknown'} "
                        f"Source: {row['url'] or 'unknown'}"
                    )
            elif hit.target_type == "summary":
                row = self.store.get_summary(hit.target_id)
                if row is not None:
                    text = self.compressor.compress(query, row["content"], max_chars=max_item_chars)
                    context.append(f"[summary:{row['importance']}:vector:{hit.score:.2f}] {text}")
            elif hit.target_type == "insight":
                row = self.store.get_insight(hit.target_id)
                if row is not None:
                    text = self.compressor.compress(query, row["content"], max_chars=max_item_chars)
                    context.append(f"[insight:{row['importance']}:vector:{hit.score:.2f}] {text}")

        for row in self.store.search_memories(query, limit=limit):
            key = f"memory:{row['id']}"
            if key in seen:
                continue
            seen.add(key)
            text = self.compressor.compress(query, row["content"], max_chars=max_item_chars)
            context.append(f"[{row['type']}:fts] {text}")
        for row in self.store.search_evidence(query, limit=limit):
            key = f"evidence:{row['id']}"
            if key in seen:
                continue
            seen.add(key)
            text = self.compressor.compress(query, row["claim"], max_chars=max_item_chars)
            context.append(
                f"[evidence:{row['source_type'] or 'unknown'}:{row['source_quality']}] "
                f"{text} Title: {row['title'] or 'unknown'} "
                f"Source: {row['url'] or 'unknown'}"
            )
        return context[: max(1, limit)]
