from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv

from .agents.manager import ResearchManager
from .core import ResearchProgress
from .feedback import generate_feedback
from .llm import LLM
from .memory.commands import add_memory_arguments, handle_memory_command


def _prompt(message: str, default: str | None = None) -> str:
    suffix = f" [{default}]" if default is not None else ""
    value = input(f"{message}{suffix}: ").strip()
    return value or (default or "")


def _progress(progress: ResearchProgress) -> None:
    print(
        "progress "
        f"depth={progress.current_depth}/{progress.total_depth} "
        f"breadth={progress.current_breadth}/{progress.total_breadth} "
        f"queries={progress.completed_queries}/{progress.total_queries} "
        f"current={progress.current_query or '-'}"
    )


async def run(args: argparse.Namespace) -> None:
    load_dotenv()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING)

    if handle_memory_command(args):
        return

    query = args.query or _prompt("What would you like to research?")
    breadth = args.breadth or int(_prompt("Enter research breadth", "4"))
    depth = args.depth or int(_prompt("Enter research depth", "2"))
    mode = args.mode or _prompt("Generate a long report or specific answer? (report/answer)", "report")
    is_report = mode != "answer"

    llm = LLM()
    combined_query = query

    if is_report and not args.no_feedback:
        print("Creating research plan...")
        questions = await generate_feedback(query, llm=llm)
        if questions:
            answers: list[str] = []
            print("\nTo better understand your research needs, answer these follow-up questions:")
            for question in questions:
                answers.append(_prompt(f"\n{question}\nYour answer"))
            qa = "\n".join(f"Q: {question}\nA: {answers[index]}" for index, question in enumerate(questions))
            combined_query = f"Initial Query: {query}\nFollow-up Questions and Answers:\n{qa}"

    print("\nStarting research...\n")
    manager = ResearchManager(llm=llm)
    result = await manager.research(
        combined_query,
        breadth=breadth,
        depth=depth,
        on_progress=_progress if args.progress else None,
    )

    print(f"\nLearnings ({len(result.learnings)}):")
    for learning in result.learnings:
        print(f"- {learning}")

    print(f"\nVisited URLs ({len(result.visited_urls)}):")
    for url in result.visited_urls:
        print(f"- {url}")

    if is_report:
        output_path = Path(args.output or "report.md")
        label = "Final Report"
    else:
        output_path = Path(args.output or "answer.md")
        label = "Final Answer"

    if manager.last_state is None:
        raise RuntimeError("Research manager did not produce a final state.")
    output = await manager.write(
        manager.last_state,
        mode="report" if is_report else "answer",
        final_output_path=str(output_path),
    )

    output_path.write_text(output, encoding="utf-8")
    print(f"\n{label}:\n\n{output}")
    print(f"\nSaved to {output_path}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run a compact Python deep research agent.")
    parser.add_argument("query", nargs="?", help="Research query. Omit for interactive mode.")
    parser.add_argument("--breadth", type=int, help="Search breadth, recommended 2-10.")
    parser.add_argument("--depth", type=int, help="Recursive depth, recommended 1-5.")
    parser.add_argument("--mode", choices=["report", "answer"], help="Output mode.")
    parser.add_argument("--output", help="Output Markdown path.")
    parser.add_argument("--no-feedback", action="store_true", help="Skip follow-up clarification.")
    parser.add_argument("--progress", action="store_true", help="Print progress updates.")
    parser.add_argument("--verbose", action="store_true", help="Enable verbose logs.")
    add_memory_arguments(parser)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    try:
        asyncio.run(run(args))
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
