from __future__ import annotations

import json
import re
from typing import Any, TypeVar

from pydantic import BaseModel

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
    return schema.model_validate(parse_json_value(raw))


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
