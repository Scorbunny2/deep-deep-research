from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ExperimentPreset:
    name: str
    suite: str
    limit: int | None
    breadth: int
    depth: int
    judge: bool
    description: str

    def output_dir(self, root: str | Path = "bench/experiments") -> Path:
        return Path(root) / self.name


EXPERIMENTS: dict[str, ExperimentPreset] = {
    "smoke": ExperimentPreset(
        name="smoke",
        suite="researchbench",
        limit=2,
        breadth=2,
        depth=1,
        judge=False,
        description="Fast integration check on two ResearchBench cases.",
    ),
    "full": ExperimentPreset(
        name="full",
        suite="researchbench",
        limit=None,
        breadth=2,
        depth=1,
        judge=False,
        description="Run all 35 ResearchBench cases.",
    ),
    "hotpot": ExperimentPreset(
        name="hotpot",
        suite="hotpot",
        limit=None,
        breadth=2,
        depth=1,
        judge=False,
        description="Run the 12-case multi-hop evidence-chain suite.",
    ),
    "memory_ab": ExperimentPreset(
        name="memory_ab",
        suite="researchbench",
        limit=6,
        breadth=2,
        depth=1,
        judge=False,
        description="Small fixed subset for comparing memory variants.",
    ),
    "regression": ExperimentPreset(
        name="regression",
        suite="researchbench",
        limit=10,
        breadth=2,
        depth=1,
        judge=True,
        description="Higher-signal regression run with LLM-as-Judge.",
    ),
    "stress": ExperimentPreset(
        name="stress",
        suite="all",
        limit=8,
        breadth=4,
        depth=2,
        judge=True,
        description="Expensive stress run across ResearchBench and Hotpot cases.",
    ),
}


def get_experiment(name: str) -> ExperimentPreset:
    try:
        return EXPERIMENTS[name]
    except KeyError as exc:
        names = ", ".join(sorted(EXPERIMENTS))
        raise ValueError(f"Unknown experiment: {name}. Expected one of: {names}") from exc
