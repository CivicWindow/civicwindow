"""Tests of the start script of the relevance commands."""

import subprocess
import sys
from pathlib import Path

import pytest

from ml.evaluation import run_relevance

ML_DIR = Path(__file__).resolve().parents[1]


# Fails on: a command that cannot import the package ml when it starts in ml.
def test_a_command_runs_from_the_ml_folder():
    """Check one command in a process of its own; -I takes no path from outside."""
    script = str(ML_DIR / "evaluation" / "run_relevance.py")
    example = "datasets/relevance/examples/valid.jsonl"
    done = subprocess.run(
        [sys.executable, "-I", "-B", script, "judgments", example],
        cwd=ML_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("OK: ")


# Fails on: a step in the list whose module is missing or has no main().
@pytest.mark.parametrize("step", run_relevance.STEPS)
def test_every_step_has_a_command(step, monkeypatch, capsys):
    """Check that each step prints its help."""
    monkeypatch.setattr(sys, "path", list(sys.path))
    with pytest.raises(SystemExit) as stopped:
        run_relevance.main([step, "--help"])
    assert stopped.value.code == 0
    assert "usage:" in capsys.readouterr().out


# Fails on: an unknown step that ends in a traceback.
def test_an_unknown_step_is_refused(capsys):
    """Check the exit code and the message."""
    assert run_relevance.main(["other"]) == 1
    assert "one of top_list" in capsys.readouterr().err
