from __future__ import annotations

import copy
import json
from typing import Any

from ..json_repair import JSONRepairError, parse_json_object as _parse_json_object


RED_REVIEW_DEFAULT = {
    "score": 0.5,
    "passed": False,
    "issues": [
        {
            "type": "parse_error",
            "severity": "medium",
            "claim": "",
            "problem": "Reviewer output was not valid JSON.",
            "suggestedFix": "Run conservative review or retry JSON generation.",
        }
    ],
}


def parse_json_object(raw: str, *, default: dict[str, Any] | None = None) -> dict[str, Any]:
    """Parse model JSON with three fallback layers.

    Layer 1: strict JSON object.
    Layer 2: repaired/extracted JSON object from fenced or noisy model output.
    Layer 3: schema-safe default object.
    """
    fallback = copy.deepcopy(default or RED_REVIEW_DEFAULT)
    text = (raw or "").strip()
    try:
        value = json.loads(text)
        if isinstance(value, dict):
            return value
    except json.JSONDecodeError:
        pass
    try:
        return _parse_json_object(text, default=fallback)
    except JSONRepairError:
        return fallback


def parse_red_review_payload(raw: str) -> dict[str, Any]:
    data = parse_json_object(raw, default=RED_REVIEW_DEFAULT)
    score = _float(data.get("score"), 0.5)
    issues = data.get("issues")
    normalized_issues = []
    if isinstance(issues, list):
        for issue in issues:
            if not isinstance(issue, dict):
                continue
            severity = str(issue.get("severity") or "medium").lower()
            if severity not in {"low", "medium", "high"}:
                severity = "medium"
            normalized_issues.append(
                {
                    "type": str(issue.get("type") or "quality"),
                    "severity": severity,
                    "claim": str(issue.get("claim") or ""),
                    "problem": str(issue.get("problem") or issue.get("reason") or "Quality issue."),
                    "suggestedFix": str(
                        issue.get("suggestedFix")
                        or issue.get("suggested_fix")
                        or issue.get("fix")
                        or ""
                    ),
                }
            )
    if not normalized_issues and not bool(data.get("passed")):
        normalized_issues = copy.deepcopy(RED_REVIEW_DEFAULT["issues"])
    return {
        "score": max(0.0, min(1.0, score)),
        "passed": bool(data.get("passed")) and score >= 0.85,
        "issues": normalized_issues,
    }


def parse_blue_revision_payload(raw: str, *, fallback_report: str) -> dict[str, Any]:
    default = {
        "actions": [
            {
                "op": "VERIFY",
                "target": "draft",
                "reason": "Blue Agent output was not valid JSON.",
                "replacement": "",
            }
        ],
        "revisedReport": fallback_report,
    }
    data = parse_json_object(raw, default=default)
    revised = _first_text(
        data,
        [
            "revisedReport",
            "revised_report",
            "report",
            "finalReport",
            "final_report",
            "output",
            "content",
            "text",
            "markdown",
        ],
    ) or fallback_report
    actions = []
    raw_actions = data.get("actions")
    if isinstance(raw_actions, list):
        for action in raw_actions:
            if not isinstance(action, dict):
                continue
            op = str(action.get("op") or action.get("operation") or "VERIFY").upper()
            if op not in {"ADD", "DELETE", "MODIFY", "VERIFY"}:
                op = "VERIFY"
            actions.append(
                {
                    "op": op,
                    "target": str(action.get("target") or ""),
                    "reason": str(action.get("reason") or ""),
                    "replacement": str(action.get("replacement") or ""),
                }
            )
    if not actions:
        actions = default["actions"]
    return {"actions": actions, "revisedReport": revised}


def _float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _first_text(data: dict[str, Any], keys: list[str]) -> str | None:
    for key in keys:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value
    for value in data.values():
        if isinstance(value, str) and value.strip():
            return value
    return None
