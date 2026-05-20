from __future__ import annotations


def build_fts_query(query: str) -> str:
    terms = []
    for raw in query.replace('"', " ").replace("'", " ").split():
        term = "".join(ch for ch in raw if ch.isalnum() or ch in {"_", "-"})
        if term:
            terms.append(term)
    return " OR ".join(terms[:8])
