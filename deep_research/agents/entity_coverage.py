from __future__ import annotations

import re
from collections.abc import Iterable, Iterator

from ..models import PlannedQuery


CONNECTOR_WORDS = {"and", "or", "vs", "versus", "with", "for", "in", "of", "the"}
CHINESE_STOPWORDS = {
    "比较",
    "分析",
    "研究",
    "重点",
    "系统",
    "方案",
    "差异",
    "关系",
    "优缺点",
    "发展趋势",
    "技术选型",
    "适用场景",
}
TECH_PATTERNS = [
    r"\b[A-Z][A-Za-z0-9]*(?:[A-Z][A-Za-z0-9]+)+\b",
    r"\b[A-Z][A-Za-z0-9]+(?:[- ][A-Z][A-Za-z0-9]+)+\b",
    r"\b[A-Z][A-Za-z0-9]+(?:\.[A-Za-z0-9]+)+\b",
    r"\b[A-Za-z]+AI\b",
    r"\bvLLM\b",
    r"\bpgvector\b",
    r"\bllama\.cpp\b",
]
QUOTE_PATTERNS = [
    r"《([^》]{2,40})》",
    r"“([^”]{2,40})”",
    r"\"([^\"]{2,40})\"",
    r"'([^']{2,40})'",
]
ENUM_SPLIT_RE = re.compile(r"\s*(?:、|,|，|/| 和 | 与 |及)\s*")
SEGMENT_SPLIT_RE = re.compile(r"[。！？；;\n]")
ENUM_MARKER_RE = re.compile(r"[、/,，]| 和 | 与 |及")
ENUM_TAIL_RE = re.compile(r"(在|从|到|中|上|下|方面|维度|上的).*$")
INTRO_MARKERS = (
    "重点比较",
    "重点分析",
    "比较",
    "分析",
    "研究",
    "追踪",
    "包括",
    "覆盖",
)
LEADING_ACTION_RE = re.compile(
    r"^(比较|分析|研究|重点比较|重点分析|追踪|设计|解释)"
)


def extract_named_entities(text: str) -> list[str]:
    return _dedupe_clean(
        _extract_technical_terms(text),
        _extract_quoted_entities(text),
        _extract_year_ranges(text),
        _extract_chinese_enumerations(text),
    )


def _dedupe_clean(*groups: Iterable[str]) -> list[str]:
    entities: list[str] = []
    seen: set[str] = set()
    for candidate in _flatten(groups):
        entity = _clean_entity(candidate)
        if not entity or entity.casefold() in CONNECTOR_WORDS:
            continue
        key = entity.casefold()
        if key in seen:
            continue
        seen.add(key)
        entities.append(entity)
    return entities


def ensure_entity_coverage(
    query: str,
    planned_queries: list[PlannedQuery],
    *,
    breadth: int,
) -> list[PlannedQuery]:
    entities = extract_named_entities(query)
    if not entities:
        return planned_queries[:breadth]

    covered_text = " ".join(item.query for item in planned_queries).casefold()
    missing = [entity for entity in entities if entity.casefold() not in covered_text]
    if not missing:
        return planned_queries[:breadth]

    combined_query = _combined_query(query, entities)
    supplemented = list(planned_queries)
    if supplemented:
        first = supplemented[0]
        if not all(entity.casefold() in first.query.casefold() for entity in missing):
            supplemented[0] = PlannedQuery(
                query=combined_query,
                research_goal=_coverage_goal(query),
                priority=first.priority,
            )
    else:
        supplemented.append(
            PlannedQuery(
                query=combined_query,
                research_goal=_coverage_goal(query),
                priority=0,
            )
        )

    if len(supplemented) < breadth:
        for entity in missing:
            supplemented.append(
                PlannedQuery(
                    query=f"{entity} {query}",
                    research_goal=_missing_entity_goal(entity, query),
                    priority=len(supplemented),
                )
            )
            if len(supplemented) >= breadth:
                break
    return supplemented[:breadth]


def _combined_query(query: str, entities: list[str]) -> str:
    entity_text = " vs ".join(entities)
    compact_goal = re.sub(r"\s+", " ", query).strip()
    if _contains_cjk(compact_goal):
        return f"{entity_text} 对比 {compact_goal}"
    return f"{entity_text} comparison {compact_goal}"


def _coverage_goal(query: str) -> str:
    if _contains_cjk(query):
        return "检索所有明确提到的对象，建立完整比较清单。"
    return "Search all named targets and build a complete comparison list."


def _missing_entity_goal(entity: str, query: str) -> str:
    if _contains_cjk(query):
        return f"补充检索 {entity}，避免遗漏关键对象。"
    return f"Search {entity} to fill missing coverage."


def _clean_entity(candidate: str) -> str:
    candidate = candidate.strip(" ,.;:()[]{}")
    candidate = candidate.strip("，。；：、（）【】《》“”‘’\"'")
    candidate = re.sub(r"\s+", " ", candidate)
    candidate = LEADING_ACTION_RE.sub("", candidate).strip()
    candidate = re.sub(r"(这几类方案|这几类|等)$", "", candidate).strip()
    if not candidate or candidate in CHINESE_STOPWORDS:
        return ""
    if _contains_cjk(candidate) and len(candidate) > 18:
        return ""
    return candidate


def _extract_technical_terms(text: str) -> Iterator[str]:
    for pattern in TECH_PATTERNS:
        yield from (match.group(0).strip() for match in re.finditer(pattern, text))


def _extract_quoted_entities(text: str) -> list[str]:
    candidates = []
    for pattern in QUOTE_PATTERNS:
        candidates.extend(match.group(1).strip() for match in re.finditer(pattern, text))
    return candidates


def _extract_year_ranges(text: str) -> list[str]:
    ranges = re.findall(r"\b(20\d{2})\s*[-—–到至]\s*(20\d{2})\s*年?", text)
    return [f"{start}-{end} 年" for start, end in ranges]


def _extract_chinese_enumerations(text: str) -> list[str]:
    candidates: list[str] = []
    for segment in SEGMENT_SPLIT_RE.split(text):
        if not ENUM_MARKER_RE.search(segment):
            continue
        segment = _strip_intro(segment)
        segment = ENUM_TAIL_RE.sub("", segment)
        for part in ENUM_SPLIT_RE.split(segment):
            part = _strip_modifier(part)
            if _looks_like_entity(part):
                candidates.append(part)
    return candidates


def _strip_intro(text: str) -> str:
    matches = [(text.find(marker), marker) for marker in INTRO_MARKERS if marker in text]
    if not matches:
        return text
    index, marker = max(matches)
    return text[index + len(marker) :]


def _strip_modifier(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^(重点|现代|传统|主流|成熟|自建|现有|完整)", "", text)
    text = re.sub(r"(机制|体系|方案|模式|方式|方法)$", "", text)
    return text.strip()


def _looks_like_entity(text: str) -> bool:
    text = _clean_entity(text)
    if not text:
        return False
    if re.search(r"[A-Za-z0-9]", text):
        return True
    return _contains_cjk(text) and 2 <= len(text) <= 12 and text not in CHINESE_STOPWORDS


def _contains_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text))


def _flatten(groups: Iterable[Iterable[str]]) -> Iterator[str]:
    for group in groups:
        yield from group
