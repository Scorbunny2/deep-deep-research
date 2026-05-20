from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

try:
    import numpy as np
except Exception:  # pragma: no cover - exercised when numpy is not installed
    np = None


DIMENSIONS = 256


@dataclass(frozen=True)
class VectorHit:
    target_type: str
    target_id: str
    score: float


class HashEmbeddingProvider:
    """Deterministic local embeddings.

    This is not as semantically rich as model embeddings, but it gives us a
    dependency-light v3 memory index that can be replaced later.
    """

    def embed(self, text: str) -> list[float]:
        vector = [0.0] * DIMENSIONS
        tokens = _tokens(text)
        if not tokens:
            return vector
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:2], "big") % DIMENSIONS
            sign = 1.0 if digest[2] % 2 == 0 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            return vector
        return [value / norm for value in vector]


class EmbeddingIndex:
    def __init__(self, root: str | Path, provider: HashEmbeddingProvider | None = None) -> None:
        self.root = Path(root)
        self.vector_path = self.root / "vectors.npy"
        self.fallback_path = self.root / "vectors.json"
        self.ids_path = self.root / "vector_ids.json"
        self.provider = provider or HashEmbeddingProvider()

    def upsert(self, *, target_type: str, target_id: str, text: str) -> None:
        existing = self._load_records()
        key = f"{target_type}:{target_id}"
        vector = self.provider.embed(text)
        existing[key] = {
            "target_type": target_type,
            "target_id": target_id,
            "vector": vector,
        }
        self._save_records(existing)

    def rebuild(self, records: list[tuple[str, str, str]]) -> None:
        data = {}
        for target_type, target_id, text in records:
            data[f"{target_type}:{target_id}"] = {
                "target_type": target_type,
                "target_id": target_id,
                "vector": self.provider.embed(text),
            }
        self._save_records(data)

    def search(self, query: str, *, limit: int = 5) -> list[VectorHit]:
        records = self._load_records()
        if not records:
            return []
        query_vector = self.provider.embed(query)
        hits: list[VectorHit] = []
        for record in records.values():
            score = _dot(query_vector, record["vector"])
            hits.append(
                VectorHit(
                    target_type=record["target_type"],
                    target_id=record["target_id"],
                    score=score,
                )
            )
        hits.sort(key=lambda hit: hit.score, reverse=True)
        return [hit for hit in hits[:limit] if hit.score > 0]

    def _load_records(self) -> dict:
        if not self.ids_path.exists():
            return {}
        ids = json.loads(self.ids_path.read_text(encoding="utf-8"))
        if np is not None and self.vector_path.exists():
            matrix = np.load(self.vector_path)
            records = {}
            for index, item in enumerate(ids):
                records[f"{item['target_type']}:{item['target_id']}"] = {
                    "target_type": item["target_type"],
                    "target_id": item["target_id"],
                    "vector": matrix[index].astype(float).tolist(),
                }
            return records
        if self.fallback_path.exists():
            vectors = json.loads(self.fallback_path.read_text(encoding="utf-8"))
            return {
                key: {
                    "target_type": value["target_type"],
                    "target_id": value["target_id"],
                    "vector": value["vector"],
                }
                for key, value in vectors.items()
            }
        return {}

    def _save_records(self, records: dict) -> None:
        ordered = list(records.values())
        self.ids_path.write_text(
            json.dumps(
                [
                    {"target_type": item["target_type"], "target_id": item["target_id"]}
                    for item in ordered
                ],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        if np is not None:
            matrix = np.array([item["vector"] for item in ordered], dtype="float32")
            np.save(self.vector_path, matrix)
            if self.fallback_path.exists():
                self.fallback_path.unlink()
        else:
            fallback = {
                f"{item['target_type']}:{item['target_id']}": item for item in ordered
            }
            self.fallback_path.write_text(json.dumps(fallback), encoding="utf-8")


def _tokens(text: str) -> list[str]:
    return [token.lower() for token in re.findall(r"[\w\u4e00-\u9fff]+", text)]


def _dot(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=False))
