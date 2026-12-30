"""The classifier's two loads, with stand-ins for torch and transformers."""

import sys
import types

import pytest

from ml.evaluation.models import classifier


class StopAfterLoadError(Exception):
    """Raised by the stand-in model once it has its arguments."""


# Fails on: a load that leaves running a checkpoint's own code to the library's choice.
def test_the_checkpoint_loads_offline_and_without_its_own_code(monkeypatch) -> None:
    """Check the arguments of the tokenizer's load and of the model's."""
    given = {}

    def tokenizer(folder, **kwargs):
        given["tokenizer"] = kwargs

    def model(folder, **kwargs):
        given["model"] = kwargs
        raise StopAfterLoadError

    loader = types.SimpleNamespace(from_pretrained=model)
    transformers = types.SimpleNamespace(
        AutoTokenizer=types.SimpleNamespace(from_pretrained=tokenizer),
        AutoModelForSequenceClassification=loader,
    )
    monkeypatch.setitem(sys.modules, "torch", types.SimpleNamespace(device=str))
    monkeypatch.setitem(sys.modules, "transformers", transformers)
    # predict sets these two; monkeypatch puts the old values back.
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    with pytest.raises(StopAfterLoadError):
        classifier.predict("made-up-folder", ["a made-up line"], {"device": "cpu"})
    wanted = {"local_files_only": True, "trust_remote_code": False}
    assert given == {"tokenizer": wanted, "model": wanted}
