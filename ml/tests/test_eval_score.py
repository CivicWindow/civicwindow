"""The harness's figures must equal those of ``score()``, on made-up rows."""

import random

import pytest

from ml.evaluation import harness
from ml.training import score as scoring

TOPICS = ["housing", "taxes", "schools"]
FOUR = ("micro_precision", "micro_recall", "share_below", "rows_without_topic")


def made_up_rows(count: int = 40, seed: int = 5) -> tuple[list, list]:
    """Return made-up 0/1 targets and probabilities."""
    rng = random.Random(seed)
    truth = [[rng.randrange(2) for _ in TOPICS] for _ in range(count)]
    probs = [[round(rng.random(), 3) for _ in TOPICS] for _ in range(count)]
    return truth, probs


@pytest.mark.parametrize("threshold", [0.1, 0.4, 0.9])
def test_the_figures_are_those_of_score(threshold) -> None:
    """Check each topic's figures and both F1 means against ``score()``."""
    truth, probs = made_up_rows()
    found = harness.figures(truth, probs, threshold, TOPICS)
    scored = scoring.score(truth, probs, threshold, labels=TOPICS)
    assert found["macro_f1"] == scored["macro_f1"]
    assert found["micro_f1"] == scored["micro_f1"]
    for topic in TOPICS:
        for name, value in scored["per_topic"][topic].items():
            assert found[f"{name}:{topic}"] == value
    assert len(found) == 4 + 3 * len(TOPICS) + len(FOUR)


def test_macro_precision_and_recall_are_means_over_every_topic() -> None:
    """Check them by hand; a topic that the model gives to no record counts as 0."""
    truth = [[1, 1, 0], [0, 1, 0], [1, 0, 1]]
    probs = [[0.9, 0.5, 0.1], [0.6, 0.4, 0.2], [0.7, 0.1, 0.3]]
    found = harness.figures(truth, probs, 0.5, TOPICS)
    assert found["macro_precision"] == pytest.approx(5 / 9)
    assert found["macro_recall"] == pytest.approx(1 / 2)
    assert found["micro_precision"] == pytest.approx(3 / 4)
    assert found["micro_recall"] == pytest.approx(3 / 5)


def test_the_four_figures_by_hand() -> None:
    """Check them on three rows; a probability equal to the threshold counts."""
    truth = [[1, 1], [0, 1], [0, 0]]
    probs = [[0.9, 0.5], [0.6, 0.4], [0.1, 0.2]]
    found = harness.overall(truth, probs, 0.5)
    assert found["micro_precision"] == pytest.approx(2 / 3)
    assert found["micro_recall"] == pytest.approx(2 / 3)
    assert found["share_below"] == pytest.approx(0.5)
    assert found["rows_without_topic"] == 1


def test_nothing_shown_divides_nothing_by_zero() -> None:
    """Check that no probability at the threshold gives zeros, not an error."""
    found = harness.overall([[0, 0]], [[0.1, 0.2]], 0.5)
    assert (found["micro_precision"], found["micro_recall"]) == (0.0, 0.0)
    assert (found["share_below"], found["rows_without_topic"]) == (1.0, 1)


def test_micro_precision_and_recall_agree_with_micro_f1() -> None:
    """Check that the harness's two figures give the micro F1 of ``score()``."""
    truth, probs = made_up_rows()
    found = harness.figures(truth, probs, 0.4, TOPICS)
    precision, recall = found["micro_precision"], found["micro_recall"]
    mean = 2 * precision * recall / (precision + recall)
    assert found["micro_f1"] == pytest.approx(mean)


def test_the_four_figures_match_the_threshold_table_once_score_has_it() -> None:
    """Compare with ``score.threshold_table`` when the base holds it."""
    if not hasattr(scoring, "threshold_table"):
        pytest.skip("score.py has no threshold_table yet")
    truth, probs = made_up_rows()
    entry = scoring.threshold_table(truth, probs, [0.4], TOPICS)[0]
    found = harness.figures(truth, probs, 0.4, TOPICS)
    for name in FOUR:
        assert found[name] == pytest.approx(entry[name])
