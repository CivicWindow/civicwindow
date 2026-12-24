"""Known-answer tests of the pure-Python metrics."""

import math

import pytest

from ml.evaluation import metrics


def test_kappa() -> None:
    """Check kappa on equal, independent and constant raters."""
    same = ["x", "y", "x", "y"]
    assert metrics.cohen_kappa(same, same) == 1.0
    # observed 0.5, expected 0.5 for independent balanced raters -> 0
    independent = metrics.cohen_kappa(["x", "x", "y", "y"], ["x", "y", "x", "y"])
    assert independent == pytest.approx(0.0)
    assert metrics.cohen_kappa(["x", "x"], ["x", "x"]) == 1.0


def test_ndcg() -> None:
    """Check nDCG on an ideal, an empty and a swapped ranking."""
    assert metrics.ndcg_at_k([3, 2, 1, 0], 4) == pytest.approx(1.0)
    assert metrics.ndcg_at_k([0, 0, 0], 3) == 0.0
    ideal = (2**3 - 1) / math.log2(2) + (2**1 - 1) / math.log2(3)
    swapped = (2**1 - 1) / math.log2(2) + (2**3 - 1) / math.log2(3)
    assert metrics.ndcg_at_k([1, 3], 2) == pytest.approx(swapped / ideal)


def test_recall_precision_mrr() -> None:
    """Check the ranking figures by hand."""
    ranked = ["d1", "d2", "d3", "d4"]
    assert metrics.recall_at_k(ranked, ["d2", "d9"], 2) == 0.5
    assert metrics.precision_at_k(ranked, ["d2", "d9"], 2) == 0.5
    assert metrics.reciprocal_rank(ranked, ["d3"]) == pytest.approx(1 / 3)
    assert metrics.reciprocal_rank(ranked, ["zzz"]) == 0.0
    assert metrics.mrr([ranked, ranked], [["d1"], ["d2"]]) == pytest.approx(0.75)


def test_ece_and_brier() -> None:
    """Check ECE and Brier at the two ends."""
    # all predictions at confidence 1.0 and all correct: ECE 0; all wrong: ECE 1.
    assert metrics.ece([1.0, 1.0], [True, True]) == 0.0
    assert metrics.ece([1.0, 1.0], [False, False]) == pytest.approx(1.0)
    assert metrics.ece([], []) == 0.0
    assert metrics.brier([[1.0, 0.0], [0.0, 1.0]], [0, 1]) == 0.0
    assert metrics.brier([[0.0, 1.0]], [0]) == pytest.approx(2.0)


def test_cosine_and_max_abs() -> None:
    """Check cosine similarity and the largest difference."""
    assert metrics.cosine([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert metrics.cosine([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert metrics.cosine([0.0, 0.0], [1.0, 0.0]) == 0.0
    assert metrics.max_abs([1.0, 2.0], [1.5, 1.0]) == pytest.approx(1.0)
