"""Tests that join_items.py hashes the bytes it joined, on synthetic data.

The header's weak_labels_sha256 and corpus_sha256 are the hashes of the bytes
that were joined, even if a file changes after it was read. The last test is a
guard that passes before the fix too. An autouse fixture points LOCAL_ROOT at each
test's own handoff/local/, so the results are the same whether or not join_items
checks that its output is under handoff/local/. Every title here is written for this
file. No test connects a socket.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

SOURCE_FILE = Path(__file__).resolve().parents[1] / "labelling" / "join_items.py"


def _load(name, path):
    # ml/ has no package setting for pytest, so the module is loaded from its path.
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


join_items = _load("civicwindow_ml_labelling_join_items_same_bytes", SOURCE_FILE)


def jsonl(rows):
    """Return `rows` as JSONL bytes."""
    return "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows).encode()


WEAK = jsonl(
    [
        {
            "id": "synthalpha-1",
            "client": "synthalpha",
            "labels": ["housing"],
            "fired": ["t_housing"],
            "queue_reason": "keyword_only",
        }
    ]
)
CORPUS = jsonl(
    [{"id": "synthalpha-1", "client": "synthalpha", "title": "Synthetic title"}]
)


@pytest.fixture(autouse=True)
def local_root(tmp_path, monkeypatch):
    """Point join_items.LOCAL_ROOT at this test's handoff/local/."""
    root = tmp_path / "handoff" / "local"
    # raising=False so this fixture also loads on a join_items without LOCAL_ROOT;
    # there the attribute is set but never read.
    monkeypatch.setattr(join_items, "LOCAL_ROOT", root, raising=False)
    return root


def make_inputs(root):
    """Write the two synthetic inputs; return their paths."""
    folder = root / "in"
    folder.mkdir(parents=True, exist_ok=True)
    weak, corpus = folder / "weak_labels.jsonl", folder / "corpus.jsonl"
    weak.write_bytes(WEAK)
    corpus.write_bytes(CORPUS)
    return weak, corpus


def run_join(weak, corpus, out):
    """Run one join; return its exit code."""
    argv = ["join", "--weak", str(weak), "--corpus", str(corpus), "--out", str(out)]
    return join_items.main(argv)


def read_header(out):
    """Return the parsed join_header.json in `out`."""
    return json.loads((out / "join_header.json").read_text("utf-8"))


# Fails before the change: the two inputs are hashed by a second read after the join.
def test_the_header_hashes_the_bytes_that_were_joined(tmp_path, monkeypatch):
    """Check that inputs changed after the read don't change the header hashes."""
    weak, corpus = make_inputs(tmp_path)
    real_join = join_items.join

    def join_then_change(*args, **kwargs):
        """Join as usual, then change both inputs on disk (the race)."""
        result = real_join(*args, **kwargs)
        weak.write_bytes(WEAK + b"\n")
        corpus.write_bytes(CORPUS + b"\n")
        return result

    monkeypatch.setattr(join_items, "join", join_then_change)
    out = tmp_path / "handoff" / "local" / "out"
    assert run_join(weak, corpus, out) == 0
    header = read_header(out)
    assert header["weak_labels_sha256"] == hashlib.sha256(WEAK).hexdigest()
    assert header["corpus_sha256"] == hashlib.sha256(CORPUS).hexdigest()


# Guard, passes before the fix too: the success bytes and hashes are unchanged.
def test_an_untouched_join_is_byte_identical_and_hashes_the_files(tmp_path):
    """Check that two joins give the same bytes and the header hashes the files."""
    weak, corpus = make_inputs(tmp_path)
    outs = [tmp_path / "handoff" / "local" / name for name in ("out1", "out2")]
    for out in outs:
        assert run_join(weak, corpus, out) == 0
    for name in join_items.OUTPUT_FILES:
        assert (outs[0] / name).read_bytes() == (outs[1] / name).read_bytes()
    header = read_header(outs[0])
    assert header["weak_labels_sha256"] == hashlib.sha256(WEAK).hexdigest()
    assert header["corpus_sha256"] == hashlib.sha256(CORPUS).hexdigest()
