"""Tests that join_items.py refuses non-UTF-8 input cleanly, on synthetic data.

A non-UTF-8 input exits 2 with one line naming the file kind only. A failed write
is pinned as a strict xfail until the write is caught. Every title here is
written for this file. No test connects a socket.

An autouse fixture points join_items.LOCAL_ROOT at each test's own handoff/local/,
so these tests give the same results whether or not join_items checks that its
output is under handoff/local/.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

SOURCE_FILE = Path(__file__).resolve().parents[1] / "labelling" / "join_items.py"
SYNTH_TITLE = "Synthetic café title"


def _load(name, path):
    # ml/ has no package setting for pytest, so the module is loaded from its path.
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


join_items = _load("civicwindow_ml_labelling_join_items_encoding", SOURCE_FILE)


def weak_row(record_id, client):
    """Return a synthetic weak_labels.jsonl row with one non-ASCII rule id."""
    return {
        "id": record_id,
        "client": client,
        "labels": ["housing"],
        "fired": ["t_café"],
        "queue_reason": "keyword_only",
    }


def corpus_row(record_id, client, title):
    """Return a synthetic corpus.jsonl row."""
    return {"id": record_id, "client": client, "title": title, "MatterId": 1}


def write_jsonl(path, rows, encoding="utf-8"):
    """Write `rows` as JSONL in `encoding`, non-ASCII kept as is; return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(
        json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n" for row in rows
    )
    path.write_bytes(text.encode(encoding))
    return path


def make_inputs(root, bad=None):
    """Write the two inputs; the one named by `bad` is written in latin-1."""
    weak = write_jsonl(
        root / "in" / "weak_labels.jsonl",
        [weak_row("synthalpha-1", "synthalpha")],
        "latin-1" if bad == "weak" else "utf-8",
    )
    corpus = write_jsonl(
        root / "in" / "corpus.jsonl",
        [corpus_row("synthalpha-1", "synthalpha", SYNTH_TITLE)],
        "latin-1" if bad == "corpus" else "utf-8",
    )
    return weak, corpus


def local_out(root):
    """Return an out folder under handoff/local/ in `root`."""
    return root / "handoff" / "local" / "out"


@pytest.fixture(autouse=True)
def local_root(tmp_path, monkeypatch):
    """Point join_items.LOCAL_ROOT at this test's handoff/local/."""
    root = tmp_path / "handoff" / "local"
    # raising=False so this fixture also loads on a join_items without LOCAL_ROOT;
    # there the attribute is set but never read.
    monkeypatch.setattr(join_items, "LOCAL_ROOT", root, raising=False)
    return root


def run_join(weak, corpus, out):
    """Run one join; return its exit code."""
    argv = ["join", "--weak", str(weak), "--corpus", str(corpus), "--out", str(out)]
    return join_items.main(argv)


def assert_one_line_refusal(err):
    """Check that `err` is one line from the command, with no traceback."""
    assert err.startswith("join_items: ")
    assert err.endswith("\n")
    assert err.count("\n") == 1
    assert "Traceback" not in err


# Fails before the change: UnicodeDecodeError not caught (a traceback, exit 1, not 2).
@pytest.mark.parametrize("bad", ["weak", "corpus"])
def test_an_input_not_in_utf8_exits_2_with_one_line(bad, tmp_path, capsys):
    """Check that a latin-1 input exits 2, writes nothing, and names no text."""
    weak, corpus = make_inputs(tmp_path, bad)
    out = local_out(tmp_path)
    assert run_join(weak, corpus, out) == 2
    assert not out.exists()
    err = capsys.readouterr().err
    assert_one_line_refusal(err)
    assert "not UTF-8" in err
    assert "caf" not in err.casefold()
    assert "synthetic" not in err.casefold()


# Guard, passes before the fix too: fails on a fixture fault.
def test_the_utf8_control_joins(tmp_path):
    """Check that the same inputs in UTF-8 join with exit 0."""
    weak, corpus = make_inputs(tmp_path)
    out = local_out(tmp_path)
    assert run_join(weak, corpus, out) == 0
    assert sorted(p.name for p in out.iterdir()) == sorted(join_items.OUTPUT_FILES)


# Fails before the change: a failed write not caught, or items.jsonl left headerless.
@pytest.mark.xfail(
    strict=True,
    raises=OSError,
    reason="the output write is not caught yet",
)
def test_a_failed_write_exits_2_and_leaves_no_items(tmp_path, monkeypatch, capsys):
    """Check that a failure on the second output write exits 2, leaving no item."""
    weak, corpus = make_inputs(tmp_path)
    out = local_out(tmp_path)
    real_write_bytes = Path.write_bytes
    calls = []

    def fail_second(self, data):
        """Write the first output; refuse the second, as a full disk does."""
        calls.append(self.name)
        if len(calls) == 2:
            raise OSError(28, "No space left on device")
        return real_write_bytes(self, data)

    monkeypatch.setattr(Path, "write_bytes", fail_second)
    assert run_join(weak, corpus, out) == 2
    assert not (out / "items.jsonl").exists()
    assert_one_line_refusal(capsys.readouterr().err)
