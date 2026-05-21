from __future__ import annotations

import json
from pathlib import Path

from .models import BenchResult
from .stats import bootstrap_mean_ci


def write_jsonl(results: list[BenchResult], path: str | Path, *, include_state: bool = True) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        for result in results:
            handle.write(json.dumps(result.to_dict(include_state=include_state), ensure_ascii=False) + "\n")


def write_markdown_report(results: list[BenchResult], path: str | Path) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    summary = bootstrap_mean_ci([result.score.overall for result in results])
    lines = [
        "# DeepResearch Bench Report",
        "",
        f"- Cases: {summary.count}",
        f"- Overall mean: {summary.mean:.3f}",
        f"- Bootstrap 95% CI: [{summary.ci_low:.3f}, {summary.ci_high:.3f}]",
        "",
        "| Case | Domain | Difficulty | Score | Citations | Evidence | Failures |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for result in results:
        details = result.score.details
        lines.append(
            "| "
            f"{result.case.id} | "
            f"{result.case.domain} | "
            f"{result.case.difficulty} | "
            f"{result.score.overall:.3f} | "
            f"{result.score.citation_coverage:.3f} | "
            f"{details.get('evidence_count', 0)} | "
            f"{details.get('failed_query_count', 0)} |"
        )

    failures = [result for result in results if result.error]
    if failures:
        lines.extend(["", "## Errors", ""])
        for result in failures:
            lines.append(f"- `{result.case.id}`: {result.error}")

    judged = [result for result in results if "llm_judge" in result.score.details]
    if judged:
        lines.extend(["", "## LLM-as-Judge", ""])
        for result in judged:
            judge = result.score.details["llm_judge"]
            lines.append(
                f"- `{result.case.id}`: overall={judge['overall']:.3f}, "
                f"correctness={judge['correctness']}, groundedness={judge['groundedness']}, "
                f"coverage={judge['coverage']}, reasoning_depth={judge['reasoning_depth']}, "
                f"usefulness={judge['usefulness']}"
            )

    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
