from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from dotenv import load_dotenv

from .dataset import DEFAULT_DATASET, SUITES, load_cases
from .experiments import EXPERIMENTS, get_experiment
from .runner import run_benchmark
from .stats import bootstrap_mean_ci, cohens_d


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run DeepResearch Bench for this agent.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="List benchmark cases.")
    list_parser.add_argument("--dataset", default=str(DEFAULT_DATASET))
    list_parser.add_argument("--suite", choices=sorted(SUITES), default="researchbench")
    list_parser.add_argument("--limit", type=int)

    run_parser = subparsers.add_parser("run", help="Run benchmark cases.")
    run_parser.add_argument("--dataset", default=str(DEFAULT_DATASET))
    run_parser.add_argument("--suite", choices=sorted(SUITES), default="researchbench")
    run_parser.add_argument("--limit", type=int)
    run_parser.add_argument("--breadth", type=int, default=2)
    run_parser.add_argument("--depth", type=int, default=1)
    run_parser.add_argument("--output-dir", default="bench/reports")
    run_parser.add_argument("--results")
    run_parser.add_argument("--report")
    run_parser.add_argument("--no-state", action="store_true", help="Do not store state snapshots in JSONL.")
    run_parser.add_argument("--judge", action="store_true", help="Enable LLM-as-Judge five-dimensional scoring.")
    run_parser.add_argument("--memory-mode", choices=["on", "off"], default="on")

    summarize_parser = subparsers.add_parser("summarize", help="Summarize a result JSONL file.")
    summarize_parser.add_argument("results")

    compare_parser = subparsers.add_parser("compare", help="Compare two result JSONL files.")
    compare_parser.add_argument("baseline")
    compare_parser.add_argument("candidate")

    experiment_parser = subparsers.add_parser("experiment", help="Run a preset benchmark experiment.")
    experiment_parser.add_argument("name", choices=sorted(EXPERIMENTS))
    experiment_parser.add_argument("--output-root", default="bench/experiments")
    experiment_parser.add_argument("--limit", type=int, help="Override preset case limit.")
    experiment_parser.add_argument("--breadth", type=int, help="Override preset breadth.")
    experiment_parser.add_argument("--depth", type=int, help="Override preset depth.")
    experiment_parser.add_argument("--judge", action="store_true", help="Force-enable LLM-as-Judge.")
    experiment_parser.add_argument("--no-judge", action="store_true", help="Force-disable LLM-as-Judge.")
    experiment_parser.add_argument("--memory-mode", choices=["on", "off"], help="Override memory mode.")

    return parser


async def run(args: argparse.Namespace) -> None:
    load_dotenv()
    if args.command == "list":
        dataset = None if args.dataset == str(DEFAULT_DATASET) else args.dataset
        for case in load_cases(dataset, suite=args.suite, limit=args.limit):
            print(f"{case.id}\t{case.domain}\t{case.difficulty}\t{case.query}")
        return

    if args.command == "run":
        results = await run_benchmark(
            dataset_path=None if args.dataset == str(DEFAULT_DATASET) else args.dataset,
            suite=args.suite,
            limit=args.limit,
            breadth=args.breadth,
            depth=args.depth,
            output_dir=args.output_dir,
            results_path=args.results,
            report_path=args.report,
            include_state=not args.no_state,
            use_judge=args.judge,
            memory_mode=args.memory_mode,
        )
        summary = bootstrap_mean_ci([result.score.overall for result in results])
        print(
            f"Completed {summary.count} cases. "
            f"mean={summary.mean:.3f} 95% CI=[{summary.ci_low:.3f}, {summary.ci_high:.3f}]"
        )
        print(f"Reports saved under {Path(args.output_dir)}")
        return

    if args.command == "summarize":
        scores = _load_scores(args.results)
        summary = bootstrap_mean_ci(scores)
        print(
            f"cases={summary.count} mean={summary.mean:.3f} "
            f"95% CI=[{summary.ci_low:.3f}, {summary.ci_high:.3f}]"
        )
        return

    if args.command == "compare":
        baseline = _load_scores(args.baseline)
        candidate = _load_scores(args.candidate)
        base_summary = bootstrap_mean_ci(baseline)
        cand_summary = bootstrap_mean_ci(candidate)
        print(f"baseline mean={base_summary.mean:.3f}")
        print(f"candidate mean={cand_summary.mean:.3f}")
        print(f"delta={cand_summary.mean - base_summary.mean:+.3f}")
        print(f"cohens_d={cohens_d(baseline, candidate):+.3f}")
        return

    if args.command == "experiment":
        preset = get_experiment(args.name)
        judge = preset.judge
        if args.judge:
            judge = True
        if args.no_judge:
            judge = False
        output_dir = preset.output_dir(args.output_root)
        limit = args.limit if args.limit is not None else preset.limit
        breadth = args.breadth if args.breadth is not None else preset.breadth
        depth = args.depth if args.depth is not None else preset.depth

        if preset.name == "memory_ab" and args.memory_mode is None:
            on_results = await run_benchmark(
                suite=preset.suite,
                limit=limit,
                breadth=breadth,
                depth=depth,
                output_dir=output_dir / "memory_on",
                include_state=True,
                use_judge=judge,
                memory_mode="on",
            )
            off_results = await run_benchmark(
                suite=preset.suite,
                limit=limit,
                breadth=breadth,
                depth=depth,
                output_dir=output_dir / "memory_off",
                include_state=True,
                use_judge=judge,
                memory_mode="off",
            )
            on_scores = [result.score.overall for result in on_results]
            off_scores = [result.score.overall for result in off_results]
            on_summary = bootstrap_mean_ci(on_scores)
            off_summary = bootstrap_mean_ci(off_scores)
            print(f"Experiment: {preset.name}")
            print(preset.description)
            print(f"memory_on mean={on_summary.mean:.3f}")
            print(f"memory_off mean={off_summary.mean:.3f}")
            print(f"delta_on_minus_off={on_summary.mean - off_summary.mean:+.3f}")
            print(f"cohens_d={cohens_d(off_scores, on_scores):+.3f}")
            print(f"Reports saved under {output_dir}")
            return

        memory_mode = args.memory_mode or "on"
        results = await run_benchmark(
            suite=preset.suite,
            limit=limit,
            breadth=breadth,
            depth=depth,
            output_dir=output_dir,
            include_state=True,
            use_judge=judge,
            memory_mode=memory_mode,
        )
        summary = bootstrap_mean_ci([result.score.overall for result in results])
        print(f"Experiment: {preset.name}")
        print(preset.description)
        print(
            f"Completed {summary.count} cases. "
            f"mean={summary.mean:.3f} 95% CI=[{summary.ci_low:.3f}, {summary.ci_high:.3f}]"
        )
        print(f"Reports saved under {output_dir}")
        return


def _load_scores(path: str | Path) -> list[float]:
    scores: list[float] = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                scores.append(float(json.loads(line)["score"]["overall"]))
    return scores


def main() -> None:
    asyncio.run(run(build_parser().parse_args()))


if __name__ == "__main__":
    main()
