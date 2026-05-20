from __future__ import annotations

import argparse
import sys

from .retriever import MemoryRetriever
from .store import MemoryStore


def add_memory_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--memory-search", help="Search saved memory/evidence and exit.")
    parser.add_argument(
        "--memory-runs",
        type=int,
        metavar="N",
        help="List the N most recent saved research runs and exit.",
    )
    parser.add_argument("--memory-show", help="Show one saved research run by run id and exit.")
    parser.add_argument("--memory-core", action="store_true", help="Print .memory/MEMORY.md and exit.")
    parser.add_argument(
        "--memory-reindex",
        action="store_true",
        help="Rebuild FTS and embedding indexes for saved memory and exit.",
    )


def handle_memory_command(args: argparse.Namespace) -> bool:
    if not any(
        [
            args.memory_search,
            args.memory_runs,
            args.memory_show,
            args.memory_core,
            args.memory_reindex,
        ]
    ):
        return False

    store = MemoryStore()
    if args.memory_reindex:
        store.rebuild_fts()
        store.rebuild_embeddings()
        print("Rebuilt memory FTS and embedding indexes.")

    if args.memory_core:
        print(store.load_core(max_lines=200, max_chars=20_000))

    if args.memory_runs:
        _print_recent_runs(store, limit=args.memory_runs)

    if args.memory_show:
        _print_run(store, args.memory_show)

    if args.memory_search:
        _print_memory_search(store, args.memory_search)

    return True


def _print_recent_runs(store: MemoryStore, *, limit: int) -> None:
    for row in store.recent_runs(limit=limit):
        print(
            f"{row['updated_at']} {row['id']} [{row['status']}] "
            f"{row['user_query']} -> {row['final_output_path'] or '-'}"
        )


def _print_run(store: MemoryStore, run_id: str) -> None:
    row = store.get_run(run_id)
    if row is None:
        print(f"No run found: {run_id}", file=sys.stderr)
        return
    print(f"Run: {row['id']}")
    print(f"Status: {row['status']}")
    print(f"Query: {row['user_query']}")
    print(f"Output: {row['final_output_path'] or '-'}")
    print(f"Updated: {row['updated_at']}")
    print("\nEvidence:")
    for evidence in store.evidence_for_run(row["id"], limit=20):
        print(
            f"- [{evidence['source_type'] or 'unknown'}:{evidence['source_quality']}] "
            f"{evidence['claim']}\n  {evidence['url'] or '-'}"
        )
    failures = store.failures_for_run(row["id"], limit=20)
    if failures:
        print("\nFailures:")
        for failure in failures:
            print(f"- {failure['query']} -> {failure['error']} retries={failure['retry_count']}")


def _print_memory_search(store: MemoryStore, query: str) -> None:
    for item in MemoryRetriever(store).retrieve_context(query, limit=8):
        print(item)
        print()
