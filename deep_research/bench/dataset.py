from __future__ import annotations

import json
from pathlib import Path

from .models import BenchCase


DEFAULT_DATASET = Path(__file__).parent / "datasets" / "researchbench_v1.jsonl"
HOTPOT_DATASET = Path(__file__).parent / "datasets" / "hotpot_research_v1.jsonl"
SUITES = {
    "researchbench": [DEFAULT_DATASET],
    "hotpot": [HOTPOT_DATASET],
    "all": [DEFAULT_DATASET, HOTPOT_DATASET],
}


def load_cases(
    path: str | Path | None = None,
    *,
    suite: str = "researchbench",
    limit: int | None = None,
) -> list[BenchCase]:
    dataset_paths = [Path(path)] if path is not None else suite_paths(suite)
    cases: list[BenchCase] = []
    for dataset_path in dataset_paths:
        cases.extend(_load_dataset(dataset_path, remaining=None if limit is None else limit - len(cases)))
        if limit is not None and len(cases) >= limit:
            break
    return cases[:limit] if limit is not None else cases


def suite_paths(suite: str) -> list[Path]:
    try:
        return SUITES[suite]
    except KeyError as exc:
        names = ", ".join(sorted(SUITES))
        raise ValueError(f"Unknown benchmark suite: {suite}. Expected one of: {names}") from exc


def _load_dataset(dataset_path: Path, *, remaining: int | None = None) -> list[BenchCase]:
    cases: list[BenchCase] = []
    with dataset_path.open(encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            cases.append(BenchCase.from_dict(json.loads(stripped)))
            if remaining is not None and len(cases) >= remaining:
                break
    return cases
