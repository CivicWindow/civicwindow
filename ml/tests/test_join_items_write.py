"""Tests that join_items.py writes its outputs all or none, on synthetic data.

A failed write exits 2 with one line and leaves no output; an output that
appears after the out check is kept; a file system without hard links exits 1.
No record and no network.
"""

from __future__ import annotations

import errno
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

SOURCE_FILE = Path(__file__).resolve().parents[1] / "labelling" / "join_items.py"
PLACEHOLDER = b"synthetic placeholder"
NO_LINK_LINE = (
    "join_items: cannot write the outputs: "
    "the out folder's file system cannot make hard links\n"
)


def _load(name, path):
    # ml/ has no package setting for pytest, so the module is loaded from its path.
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


join_items = _load("civicwindow_ml_labelling_join_items_write", SOURCE_FILE)


@pytest.fixture(autouse=True)
def local_root(tmp_path, monkeypatch):
    """Point join_items.LOCAL_ROOT at this test's handoff/local/."""
    # raising=False so this fixture also loads on a join_items without LOCAL_ROOT.
    monkeypatch.setattr(
        join_items, "LOCAL_ROOT", tmp_path / "handoff" / "local", raising=False
    )


def write_jsonl(path, rows):
    """Write `rows` as UTF-8 JSONL; return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), "utf-8")
    return path


def make_inputs(root):
    """Write one synthetic weak row and its corpus row."""
    weak_row = {
        "id": "synthalpha-1",
        "client": "synthalpha",
        "labels": ["housing"],
        "fired": ["t_kw"],
        "queue_reason": "keyword_only",
    }
    corpus_row = {"id": "synthalpha-1", "client": "synthalpha", "title": "Synthetic"}
    weak = write_jsonl(root / "in" / "weak_labels.jsonl", [weak_row])
    corpus = write_jsonl(root / "in" / "corpus.jsonl", [corpus_row])
    return weak, corpus


def run_join(weak, corpus, out):
    """Run one join; return its exit code."""
    return join_items.main(
        ["join", "--weak", str(weak), "--corpus", str(corpus), "--out", str(out)]
    )


def assert_one_line_refusal(err):
    """Check that `err` is one line from the command, with no traceback."""
    assert err.startswith("join_items: ")
    assert err.count("\n") == 1 and err.endswith("\n")
    assert "Traceback" not in err


def no_fallback(src, dst):
    """Fail loudly if anything tries to rename instead of linking."""
    raise AssertionError("no fallback rename is allowed")


# Fails before the change: no temp and no link, so both files are written (exit 0).
def test_a_failed_second_link_exits_2_and_leaves_no_items(
    tmp_path, monkeypatch, capsys
):
    """Check that a failure on the second link removes the linked items file."""
    weak, corpus = make_inputs(tmp_path)
    out = tmp_path / "handoff" / "local" / "out"
    real_link = os.link
    calls = []

    def link_once(src, dst):
        """Link the first file; refuse the second, as a locked file does."""
        calls.append(Path(dst).name)
        if len(calls) == 2:
            raise PermissionError(13, "Permission denied")
        return real_link(src, dst)

    monkeypatch.setattr(os, "link", link_once)
    assert run_join(weak, corpus, out) == 2
    assert calls == ["items.jsonl", "join_header.json"]
    assert not out.exists()
    err = capsys.readouterr().err
    assert err == "join_items: cannot write the outputs: PermissionError\n"


# Fails before the change: an output that appears after check_out is overwritten.
def test_an_output_that_appears_after_the_check_is_not_overwritten(
    tmp_path, monkeypatch, capsys
):
    """Check that a file made after check_out is kept and the run exits 2."""
    weak, corpus = make_inputs(tmp_path)
    out = tmp_path / "handoff" / "local" / "out"
    real_check_out = join_items.check_out

    def check_then_race(path):
        """Pass the check, then let a second run put items.jsonl in place."""
        checked = real_check_out(path)
        out.mkdir(parents=True)
        (out / "items.jsonl").write_bytes(PLACEHOLDER)
        return checked

    monkeypatch.setattr(join_items, "check_out", check_then_race)
    assert run_join(weak, corpus, out) == 2
    assert (out / "items.jsonl").read_bytes() == PLACEHOLDER
    assert sorted(p.name for p in out.iterdir()) == ["items.jsonl"]
    err = capsys.readouterr().err
    assert_one_line_refusal(err)
    assert err == "join_items: cannot write the outputs: FileExistsError\n"


# Fails on: a temporary file left next to the outputs after a good run.
def test_a_good_run_leaves_only_the_two_outputs(tmp_path):
    """Check that a good run leaves exactly the two outputs, no temporary file."""
    weak, corpus = make_inputs(tmp_path)
    out = tmp_path / "handoff" / "local" / "out"
    assert run_join(weak, corpus, out) == 0
    assert sorted(p.name for p in out.iterdir()) == sorted(join_items.OUTPUT_FILES)


# Fails before the change: no link is made, so the run writes both files (exit 0).
def test_no_hard_links_exits_1_with_one_line_and_leaves_nothing(
    tmp_path, monkeypatch, capsys
):
    """Check exit 1, exactly one stderr line, and an empty out folder."""
    weak, corpus = make_inputs(tmp_path)
    out = tmp_path / "handoff" / "local" / "out"
    out.mkdir(parents=True)

    def no_links(src, dst):
        """Refuse every link, as a file system without hard links does."""
        raise OSError(errno.EPERM, "synthetic: no hard links")

    monkeypatch.setattr(os, "link", no_links)
    monkeypatch.setattr(os, "replace", no_fallback)
    monkeypatch.setattr(os, "rename", no_fallback)
    assert run_join(weak, corpus, out) == 1
    assert list(out.iterdir()) == []
    err = capsys.readouterr().err
    assert err.count("\n") == 1
    assert err == NO_LINK_LINE
