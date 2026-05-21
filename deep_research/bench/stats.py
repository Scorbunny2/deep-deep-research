from __future__ import annotations

import random
import statistics
from dataclasses import dataclass


@dataclass(frozen=True)
class ScoreSummary:
    count: int
    mean: float
    ci_low: float
    ci_high: float


def bootstrap_mean_ci(
    scores: list[float],
    *,
    samples: int = 1000,
    confidence: float = 0.95,
    seed: int = 7,
) -> ScoreSummary:
    if not scores:
        return ScoreSummary(count=0, mean=0.0, ci_low=0.0, ci_high=0.0)
    if len(scores) == 1:
        return ScoreSummary(count=1, mean=scores[0], ci_low=scores[0], ci_high=scores[0])

    rng = random.Random(seed)
    means = []
    for _ in range(samples):
        draw = [rng.choice(scores) for _ in scores]
        means.append(statistics.fmean(draw))
    means.sort()
    alpha = (1.0 - confidence) / 2.0
    low_index = int(alpha * (samples - 1))
    high_index = int((1.0 - alpha) * (samples - 1))
    return ScoreSummary(
        count=len(scores),
        mean=statistics.fmean(scores),
        ci_low=means[low_index],
        ci_high=means[high_index],
    )


def cohens_d(baseline: list[float], candidate: list[float]) -> float:
    if len(baseline) < 2 or len(candidate) < 2:
        return 0.0
    baseline_std = statistics.stdev(baseline)
    candidate_std = statistics.stdev(candidate)
    pooled = (
        ((len(baseline) - 1) * baseline_std**2 + (len(candidate) - 1) * candidate_std**2)
        / (len(baseline) + len(candidate) - 2)
    ) ** 0.5
    if pooled == 0:
        return 0.0
    return (statistics.fmean(candidate) - statistics.fmean(baseline)) / pooled
