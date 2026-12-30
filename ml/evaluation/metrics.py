"""Ranking, agreement and calibration metrics on lists. Standard library only.

The classifier's precision, recall and F1 are not here. Those of each topic and the two
F1 means come from ``score()`` of ``ml/training/score.py``; ``harness.py`` works out
precision and recall over all topics as ``threshold_table`` there does. So the
validation score and the held-out score have one definition.
"""

import math
from collections.abc import Sequence


def _ratio(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


def cohen_kappa(rater_a: Sequence[object], rater_b: Sequence[object]) -> float:
    """Cohen's kappa = (p_o - p_e) / (1 - p_e); 1.0 when all answers are one value."""
    if len(rater_a) != len(rater_b) or not rater_a:
        raise ValueError("raters must be non-empty and of equal length")
    n = len(rater_a)
    observed = sum(1 for a, b in zip(rater_a, rater_b, strict=True) if a == b) / n
    expected = sum(
        (rater_a.count(name) / n) * (rater_b.count(name) / n)
        for name in set(rater_a) | set(rater_b)
    )
    if expected == 1.0:
        return 1.0
    return (observed - expected) / (1 - expected)


def dcg_at_k(relevances: Sequence[float], k: int) -> float:
    """DCG@k = sum over i of (2^rel_i - 1) / log2(i + 1), i from 1."""
    return sum((2**rel - 1) / math.log2(i + 2) for i, rel in enumerate(relevances[:k]))


def ndcg_at_k(
    ranked_relevances: Sequence[float],
    k: int,
    all_relevances: Sequence[float] | None = None,
) -> float:
    """nDCG@k of a ranking; the ideal order comes from ``all_relevances`` if given."""
    pool = ranked_relevances if all_relevances is None else all_relevances
    ideal = dcg_at_k(sorted(pool, reverse=True), k)
    return _ratio(dcg_at_k(ranked_relevances, k), ideal)


def recall_at_k(
    ranked_ids: Sequence[object], relevant: Sequence[object], k: int
) -> float:
    """Share of the relevant items found in the top k."""
    relevant_set = set(relevant)
    return _ratio(len(relevant_set & set(ranked_ids[:k])), len(relevant_set))


def precision_at_k(
    ranked_ids: Sequence[object], relevant: Sequence[object], k: int
) -> float:
    """Share of the top k that is relevant (precision at K, SDD line 968)."""
    return _ratio(len(set(relevant) & set(ranked_ids[:k])), k)


def reciprocal_rank(ranked_ids: Sequence[object], relevant: Sequence[object]) -> float:
    """1 / rank of the first relevant item; 0.0 when none is ranked."""
    relevant_set = set(relevant)
    for position, item in enumerate(ranked_ids, start=1):
        if item in relevant_set:
            return 1.0 / position
    return 0.0


def mrr(
    rankings: Sequence[Sequence[object]], relevants: Sequence[Sequence[object]]
) -> float:
    """Mean reciprocal rank over queries."""
    values = [
        reciprocal_rank(r, rel) for r, rel in zip(rankings, relevants, strict=True)
    ]
    return sum(values) / len(values) if values else 0.0


def ece(confidences: Sequence[float], correct: Sequence[bool], bins: int = 15) -> float:
    """Return the calibration error over equal-width bins (B = 15 is a proposal)."""
    if len(confidences) != len(correct):
        raise ValueError("confidences and correct differ in length")
    n = len(confidences)
    if n == 0:
        return 0.0
    members: list[list[int]] = [[] for _ in range(bins)]
    for index, confidence in enumerate(confidences):
        members[min(int(confidence * bins), bins - 1)].append(index)
    total = 0.0
    for indices in members:
        if not indices:
            continue
        accuracy = sum(1 for i in indices if correct[i]) / len(indices)
        mean_confidence = sum(confidences[i] for i in indices) / len(indices)
        total += (len(indices) / n) * abs(accuracy - mean_confidence)
    return total


def brier(probabilities: Sequence[Sequence[float]], labels: Sequence[int]) -> float:
    """Brier = (1/n) sum_i sum_k (p_ik - y_ik)^2, labels as class indices."""
    if len(probabilities) != len(labels) or not labels:
        raise ValueError("probabilities and labels must be non-empty and equally long")
    total = 0.0
    for row, label in zip(probabilities, labels, strict=True):
        total += sum((p - (1.0 if k == label else 0.0)) ** 2 for k, p in enumerate(row))
    return total / len(labels)


def cosine(vector_a: Sequence[float], vector_b: Sequence[float]) -> float:
    """Cosine similarity; 0.0 if either vector is all zeros."""
    norm_a = math.sqrt(sum(x * x for x in vector_a))
    norm_b = math.sqrt(sum(x * x for x in vector_b))
    if not norm_a or not norm_b:
        return 0.0
    return sum(a * b for a, b in zip(vector_a, vector_b, strict=True)) / (
        norm_a * norm_b
    )


def max_abs(vector_a: Sequence[float], vector_b: Sequence[float]) -> float:
    """Return the largest absolute element-wise difference."""
    pairs = zip(vector_a, vector_b, strict=True)
    return max((abs(a - b) for a, b in pairs), default=0.0)
