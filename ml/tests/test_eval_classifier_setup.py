"""The wrapper's settings, with a stand-in for torch, so that CI runs this test."""

import sys
import types

from ml.evaluation.models import classifier


def test_prepare_sets_torch_before_the_first_call_and_returns_its_report(
    monkeypatch,
) -> None:
    """Check the order of the three calls, and that the answer is torch's own."""
    calls = []
    fake = types.ModuleType("torch")
    fake.use_deterministic_algorithms = lambda on: calls.append(("deterministic", on))
    fake.set_num_threads = lambda count: calls.append(("threads", count))
    fake.zeros = lambda count: ("zeros", count)
    fake.exp = lambda value: calls.append(("exp", value))
    fake.get_num_threads = lambda: 3
    fake.are_deterministic_algorithms_enabled = lambda: False
    monkeypatch.setitem(sys.modules, "torch", fake)
    assert classifier.prepare(4) == {"threads": 3, "deterministic": False}
    assert calls == [("deterministic", True), ("threads", 4), ("exp", ("zeros", 1))]
