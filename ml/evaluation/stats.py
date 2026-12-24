"""Statistics: Wilson, Kish n_eff, the label-error estimate and the record bootstrap.

No decision threshold is defined here: the round file gives it, since it is chosen for
each round. ``Z_975`` is a method constant.
"""

import math
import random
import statistics
from collections.abc import Callable, Sequence

from ml.evaluation.constants import Z_975


def wilson_interval(errors: float, n: float, z: float = Z_975) -> tuple[float, float]:
    """Wilson score interval for ``errors`` out of ``n``.

    ``n`` may be an effective n.
    """
    if n <= 0:
        raise ValueError("n must be positive")
    p_hat = errors / n
    denominator = 1 + z * z / n
    centre = (p_hat + z * z / (2 * n)) / denominator
    half = z * math.sqrt(p_hat * (1 - p_hat) / n + z * z / (4 * n * n)) / denominator
    return max(0.0, centre - half), min(1.0, centre + half)


def wilson_half_width(errors: float, n: float, z: float = Z_975) -> float:
    """Half the width of the Wilson interval."""
    low, high = wilson_interval(errors, n, z)
    return (high - low) / 2


def kish_n_eff(weights: Sequence[float]) -> float:
    """Kish effective sample size (sum w)^2 / sum w^2; known before any review."""
    total = sum(weights)
    squares = sum(w * w for w in weights)
    if squares == 0:
        raise ValueError("weights must not be all zero")
    return total * total / squares


def stratified_error(strata: Sequence[dict]) -> dict:
    """Share-weighted error rate with its 95% Wilson interval (Kish n_eff).

    Each stratum is
    ``{"name", "n" (reviewed), "errors", "share" (its share of the set)}``.
    The label error is reported with its 95% Wilson interval.
    """
    if not strata:
        raise ValueError("no strata")
    total_share = sum(s["share"] for s in strata)
    rate = sum(s["share"] / total_share * s["errors"] / s["n"] for s in strata)
    weights = []
    for stratum in strata:
        weights.extend([stratum["share"] / total_share / stratum["n"]] * stratum["n"])
    n_eff = kish_n_eff(weights)
    low, upper = wilson_interval(rate * n_eff, n_eff)
    return {
        "rate": rate,
        "n_eff": n_eff,
        "low": low,
        "upper": upper,
        "half_width": wilson_half_width(rate * n_eff, n_eff),
    }


def _percentile(sorted_values: Sequence[float], fraction: float) -> float:
    index = min(len(sorted_values) - 1, max(0, int(fraction * len(sorted_values))))
    return sorted_values[index]


def record_bootstrap(
    n_records: int,
    figures_of: Callable[[Sequence[int]], dict[str, float]],
    resamples: int,
    seed: int,
) -> dict[str, tuple[float, float]]:
    """Return a 95% interval per figure by drawing whole records again.

    ``figures_of(indices)`` returns the named figures on those records.
    """
    if n_records <= 0 or resamples <= 0:
        raise ValueError("n_records and resamples must be positive")
    rng = random.Random(seed)
    draws: dict[str, list[float]] = {}
    for _ in range(resamples):
        indices = [rng.randrange(n_records) for _ in range(n_records)]
        for name, value in figures_of(indices).items():
            draws.setdefault(name, []).append(value)
    intervals = {}
    for name, values in draws.items():
        values.sort()
        intervals[name] = (_percentile(values, 0.025), _percentile(values, 0.975))
    return intervals


def spread(values: Sequence[float]) -> dict:
    """Return the spread of one figure over the seeds' checkpoints."""
    return {
        "mean": statistics.fmean(values),
        "sd": statistics.stdev(values) if len(values) > 1 else 0.0,
        "min": min(values),
        "max": max(values),
        "n": len(values),
    }
