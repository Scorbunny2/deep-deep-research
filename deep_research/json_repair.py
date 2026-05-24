from __future__ import annotations

import json
import re
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


class JSONRepairError(ValueError):
    pass


def parse_json_object(raw: str, *, default: dict[str, Any] | None = None) -> dict[str, Any]:
    value = parse_json_value(raw)
    if isinstance(value, dict):
        return value
    if default is not None:
        return default
    raise JSONRepairError("Model output did not contain a JSON object.")


def parse_json_value(raw: str) -> Any:
    text = raw.strip()
    candidates = [text]
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        candidates.append(fenced.group(1).strip())

    extracted = _extract_balanced_json(text)
    if extracted:
        candidates.append(extracted)

    for candidate in candidates:
        for repaired in _repair_candidates(candidate):
            try:
                return json.loads(repaired)
            except json.JSONDecodeError:
                continue
    raise JSONRepairError("Could not parse valid JSON from model output.")


def validate_json_model(raw: str, schema: type[T]) -> T:
    value = parse_json_value(raw)
    try:
        return schema.model_validate(value)
    except ValidationError:
        return schema.model_validate(_coerce_schema_value(value, schema))


def _coerce_schema_value(value: Any, schema: type[BaseModel]) -> Any:
    schema_name = schema.__name__
    if schema_name == "SerpQueries":
        return _coerce_serp_queries(value)
    if schema_name == "FinalReport":
        return _coerce_final_report(value)
    if schema_name == "FinalAnswer":
        return _coerce_final_answer(value)
    return value


def _coerce_serp_queries(value: Any) -> Any:
    if isinstance(value, list):
        value = {"queries": value}
    if not isinstance(value, dict):
        return value
    queries = value.get("queries")
    if not isinstance(queries, list):
        return value

    normalized = []
    for item in queries:
        if isinstance(item, str):
            normalized.append({"query": item, "researchGoal": item})
            continue
        if not isinstance(item, dict):
            continue
        query = item.get("query") or item.get("q") or item.get("keyword") or item.get("searchQuery")
        goal = (
            item.get("researchGoal")
            or item.get("research_goal")
            or item.get("queryGoal")
            or item.get("goal")
            or item.get("purpose")
            or item.get("rationale")
            or query
        )
        if query:
            normalized.append({"query": str(query), "researchGoal": str(goal)})
    return {"queries": normalized}


def _coerce_final_report(value: Any) -> Any:
    if isinstance(value, str):
        return {"reportMarkdown": value}
    if not isinstance(value, dict):
        return value
    markdown = _first_text_value(
        value,
        [
            "reportMarkdown",
            "report_markdown",
            "markdown",
            "report",
            "finalReport",
            "final_report",
            "output",
            "content",
            "text",
        ],
    )
    return {"reportMarkdown": markdown} if markdown is not None else value


def _coerce_final_answer(value: Any) -> Any:
    if isinstance(value, str):
        return {"exactAnswer": value}
    if not isinstance(value, dict):
        return value
    answer = _first_text_value(
        value,
        [
            "exactAnswer",
            "exact_answer",
            "answer",
            "finalAnswer",
            "final_answer",
            "output",
            "content",
            "text",
            "markdown",
            "reportMarkdown",
        ],
    )
    return {"exactAnswer": answer} if answer is not None else value


def _first_text_value(value: dict[str, Any], keys: list[str]) -> str | None:
    for key in keys:
        item = value.get(key)
        if isinstance(item, str) and item.strip():
            return item
    for item in value.values():
        if isinstance(item, str) and item.strip():
            return item
    return None


def _repair_candidates(text: str) -> list[str]:
    normalized = (
        text.strip()
        .replace("\ufeff", "")
        .replace("“", '"')
        .replace("”", '"')
        .replace("’", "'")
    )
    without_trailing_commas = re.sub(r",\s*([}\]])", r"\1", normalized)
    candidates = [normalized]
    if without_trailing_commas != normalized:
        candidates.append(without_trailing_commas)
    return candidates


def _extract_balanced_json(text: str) -> str | None:
    starts = [index for index, char in enumerate(text) if char in "{["]
    for start in starts:
        opening = text[start]
        closing = "}" if opening == "{" else "]"
        depth = 0
        in_string = False
        escaped = False
        for index in range(start, len(text)):
            char = text[index]
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    in_string = False
                continue
            if char == '"':
                in_string = True
            elif char == opening:
                depth += 1
            elif char == closing:
                depth -= 1
                if depth == 0:
                    return text[start : index + 1]
    return None
