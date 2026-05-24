from __future__ import annotations

import re

TOKEN_RE = re.compile(r"[\w\u4e00-\u9fff]+", flags=re.UNICODE)


def build_fts_query(query: str) -> str:
    terms = []
    for match in TOKEN_RE.finditer(query):
        term = match.group(0).strip("_")
        if term:
            terms.append(f'"{term}"')
    return " OR ".join(terms[:8])
