# Enforcement: pytest runs this file in the training environment (form F-T3 in
# docs/ai-ml/L116a-training-env.md); Ruff checks it in the python-checks job of CI.
"""Tests for ml/training/checkpoint_reference.json.

They check what the repository alone can show: the keys, the hash of the settings file
and the values that the settings fix. The values taken from the run's score.json,
which is not in the repository, stand here in a form of our own.
"""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from pathlib import Path

TRAINING_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = TRAINING_DIR.parents[1]
REFERENCE = json.loads(
    (TRAINING_DIR / "checkpoint_reference.json").read_text(encoding="ascii")
)
KEYS = {
    "about",
    "code_commit",
    "settings_file",
    "data",
    "data_file_sha256",
    "command",
    "weights",
    "checkpoint_bytes",
    "checkpoint_files",
    "config_sha256",
    "data_digest",
    "model_identity",
    "seeds",
    "threshold",
    "train_rows",
    "versions",
}


def settings_bytes() -> bytes:
    """Return the named settings file with LF line ends."""
    path = REPO_ROOT / REFERENCE["settings_file"]
    return path.read_bytes().replace(b"\r\n", b"\n")


def test_reference_has_these_keys_only() -> None:
    """Check the keys: no record id, no score and no count of a topic."""
    assert set(REFERENCE) == KEYS


def test_settings_file_is_the_one_of_the_run() -> None:
    """Check its hash with LF and with CRLF, the line ends of a Windows checkout."""
    lf = settings_bytes()
    crlf = lf.replace(b"\n", b"\r\n")
    hashes = {hashlib.sha256(raw).hexdigest() for raw in (lf, crlf)}
    assert REFERENCE["config_sha256"] in hashes


def test_values_that_the_settings_fix() -> None:
    """Check the seeds, the threads, the threshold and the model's name."""
    config = tomllib.loads(settings_bytes().decode("utf-8"))
    seeds = REFERENCE["seeds"]
    assert seeds["seed"] == config["train"]["seed"]
    assert seeds["data_seed"] == config["data"]["seed"]
    assert seeds["threads"] == config["train"]["threads"]
    assert REFERENCE["threshold"] == config["score"]["threshold"]
    assert REFERENCE["model_identity"]["id"] == config["model"]["id"]
    assert REFERENCE["model_identity"]["weights_loaded"] is True


def test_every_hash_is_whole() -> None:
    """Check that no hash was cut, no name stands twice and the model file is listed."""
    checkpoint = REFERENCE["checkpoint_files"]
    source = REFERENCE["model_identity"]["source_files"]
    for files in (checkpoint, source):
        names = [entry["file"] for entry in files]
        assert len(names) == len(set(names))
    assert "model.safetensors" in [entry["file"] for entry in checkpoint]
    hashes = [
        REFERENCE["config_sha256"],
        REFERENCE["data_digest"],
        REFERENCE["data_file_sha256"],
        *[entry["sha256"] for entry in checkpoint + source],
    ]
    assert all(re.fullmatch(r"[0-9a-f]{64}", value) for value in hashes)
    assert re.fullmatch(r"[0-9a-f]{40}", REFERENCE["code_commit"])
