"""The model wrapper: needs torch and a local checkpoint, so it is skipped in CI.

Offline, on a local checkpoint named by an environment variable.
"""

import os

import pytest

torch = pytest.importorskip(
    "torch", reason="needs torch, which the environment of ml/training has"
)

CHECKPOINT = os.environ.get("CIVICWINDOW_EVAL_TEST_CHECKPOINT", "")

pytestmark = pytest.mark.skipif(
    not CHECKPOINT,
    reason="set CIVICWINDOW_EVAL_TEST_CHECKPOINT to a local checkpoint folder",
)


def test_the_wrapper_loads_offline_and_gives_one_row_per_text() -> None:
    """Check the shape and range of the probabilities, and the offline switch."""
    from ml.evaluation.models import classifier

    settings = {
        "precision": "fp32",
        "max_length": 16,
        "batch_size": 2,
        "device": "cpu",
    }
    texts = ["a budget hearing", "a zoning vote", "a school board meeting"]
    probs = classifier.predict(CHECKPOINT, texts, settings)
    assert len(probs) == 3
    assert len({len(row) for row in probs}) == 1
    assert all(0.0 <= p <= 1.0 for row in probs for p in row)
    assert os.environ["HF_HUB_OFFLINE"] == "1"
    assert torch.__version__
