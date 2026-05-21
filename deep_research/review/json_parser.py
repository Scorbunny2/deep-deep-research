from __future__ import annotations

from typing import Any

from ..json_repair import JSONRepairError, parse_json_object as _parse_json_object


def parse_json_object(raw: str) -> dict[str, Any]:
    """Parse model JSON with three fallback layers."""
    default = {
        "score": 0.5,
        "passed": False,
        "issues": [
            {
                "type": "parse_error",
                "severity": "medium",
                "claim": "",
                "problem": "Reviewer output was not valid JSON.",
                "suggested_fix": "Run conservative review or retry JSON generation.",
            }
        ],
    }
    try:
        return _parse_json_object(raw, default=default)
    except JSONRepairError:
        return default
