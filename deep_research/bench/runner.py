from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from ..agents.manager import ResearchManager
from ..models import ResearchState
from .dataset import load_cases
from .judge import LLMJudge, combine_with_judge
from .models import BenchCase, BenchResult
from .report import write_jsonl, write_markdown_report
from .scorer import score_case


class NullMemoryRetriever:
    def retrieve_context(self, query: str, *, limit: int = 5, max_item_chars: int = 1_200) -> list[str]:
        return []


async def run_benchmark(
    *,
    dataset_path: str | Path | None = None,
    suite: str = "researchbench",
    limit: int | None = None,
    breadth: int = 2,
    depth: int = 1,
    output_dir: str | Path = "bench/reports",
    results_path: str | Path | None = None,
    report_path: str | Path | None = None,
    include_state: bool = True,
    use_judge: bool = False,
    memory_mode: str = "on",
    manager_factory: Callable[[], ResearchManager] | None = None,
) -> list[BenchResult]:
    cases = load_cases(dataset_path, suite=suite, limit=limit)
    output_root = Path(output_dir)
    output_root.mkdir(parents=True, exist_ok=True)

    results: list[BenchResult] = []
    for case in cases:
        result = await run_case(
            case,
            breadth=breadth,
            depth=depth,
            output_dir=output_root,
            use_judge=use_judge,
            memory_mode=memory_mode,
            manager_factory=manager_factory,
        )
        results.append(result)

    write_jsonl(results, results_path or output_root / "eval_results.jsonl", include_state=include_state)
    write_markdown_report(results, report_path or output_root / "eval_report.md")
    return results


async def run_case(
    case: BenchCase,
    *,
    breadth: int,
    depth: int,
    output_dir: Path,
    use_judge: bool = False,
    memory_mode: str = "on",
    manager_factory: Callable[[], ResearchManager] | None = None,
) -> BenchResult:
    started = time.monotonic()
    manager = manager_factory() if manager_factory is not None else ResearchManager()
    if memory_mode == "off":
        manager.memory_retriever = NullMemoryRetriever()
    elif memory_mode != "on":
        raise ValueError("memory_mode must be 'on' or 'off'")
    output_path = output_dir / f"{case.id}.md"
    state: ResearchState | None = None
    output = ""
    error: str | None = None

    try:
        await manager.research(case.query, breadth=breadth, depth=depth)
        if manager.last_state is None:
            raise RuntimeError("Research manager did not produce a state.")
        state = manager.last_state
        output = await manager.write(state, mode="report", final_output_path=str(output_path))
        output_path.write_text(output, encoding="utf-8")
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"

    score = score_case(case, state, output)
    if use_judge and state is not None and output:
        try:
            judge = await LLMJudge(manager.report_writer.llm).judge(case, state, output)
            score = combine_with_judge(score, judge)
        except Exception as exc:
            error = f"{error}; judge={type(exc).__name__}: {exc}" if error else f"judge={type(exc).__name__}: {exc}"
    return BenchResult(
        case=case,
        score=score,
        run_id=state.run_id if state is not None else None,
        output_path=str(output_path) if output else None,
        duration_seconds=time.monotonic() - started,
        state=state,
        error=error,
        memory_mode=memory_mode,
    )
