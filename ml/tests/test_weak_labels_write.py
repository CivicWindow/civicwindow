"""Tests that weak_labels.py writes its outputs all or none, on synthetic data.

An output that appears after the out check is kept, and the run exits 2. A
failed link removes every output already linked. A file system without hard
links exits 1. Every text here is written for this file. No test connects a
socket.
"""

from __future__ import annotations

import errno
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

SOURCE_FILE = Path(__file__).resolve().parents[1] / "labelling" / "weak_labels.py"
SYNTH_TERM = "synthetic café"
PLACEHOLDER = b"synthetic placeholder"
NO_LINK_LINE = (
    "weak_labels: cannot write the outputs: "
    "the out folder's file system cannot make hard links\n"
)


def _load(name, path):
    # ml/ has no package setting for pytest, so the module is loaded from its path.
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


weak_labels = _load("civicwindow_ml_labelling_weak_labels_write", SOURCE_FILE)


def put(path, data):
    """Write `data` bytes to `path`, making its folder; return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def taxonomy_text():
    """Return a synthetic taxonomy listing the v0 ids."""
    lines = ["# Synthetic taxonomy", "", "| id | name |", "|---|---|"]
    lines += [f"| `{label}` | {label} |" for label in weak_labels.TAXONOMY_V0_IDS]
    lines += ["", f"Note: {SYNTH_TERM}."]
    return "\n".join(lines) + "\n"


def rules_text():
    """Return a one-rule synthetic rules file."""
    rule = {
        "rule_id": "t_kw_housing",
        "kind": "keyword",
        "field": "MatterName",
        "match": ["housing", SYNTH_TERM],
        "labels": ["housing"],
        "taxonomy_version": "v0",
    }
    return json.dumps({"rules": [rule]}, ensure_ascii=False)


def matters_text():
    """Return one synthetic matter row."""
    row = {
        "MatterId": 1,
        "MatterName": f"Synthetic housing item, {SYNTH_TERM}",
        "MatterTitle": None,
        "MatterBodyName": "Synthetic Other Body",
    }
    return json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"


def make_inputs(root):
    """Write all four inputs in UTF-8; return (copy, sums, rules, taxonomy)."""
    rules = put(root / "rules.json", rules_text().encode("utf-8"))
    taxonomy = put(root / "taxonomy.md", taxonomy_text().encode("utf-8"))
    copy = root / "copy_synthetic"
    matters = put(copy / "synthalpha" / "matters.jsonl", matters_text().encode("utf-8"))
    digest = hashlib.sha256(matters.read_bytes()).hexdigest()
    sums = put(
        copy / "SHA256SUMS.txt",
        f"{digest}  synthalpha/matters.jsonl\n".encode("utf-8"),
    )
    return copy, sums, rules, taxonomy


def run_args(copy, sums, out, rules, taxonomy):
    """Return the command line for one run."""
    return [
        "run",
        "--copy",
        str(copy),
        "--sums",
        str(sums),
        "--out",
        str(out),
        "--rules",
        str(rules),
        "--taxonomy",
        str(taxonomy),
    ]


def assert_one_line_refusal(err):
    """Check that `err` is one line from the command, with no traceback."""
    assert err.startswith("weak_labels: ")
    assert err.endswith("\n")
    assert err.count("\n") == 1
    assert "Traceback" not in err


def no_fallback(src, dst):
    """Fail loudly if anything tries to rename instead of linking."""
    raise AssertionError("no fallback rename is allowed")


# Fails before the change: an output that appears after the out check is overwritten.
def test_an_output_that_appears_after_the_check_is_not_overwritten(
    tmp_path, monkeypatch, capsys
):
    """Check that a file made after the out check is kept and the run exits 2."""
    copy, sums, rules, taxonomy = make_inputs(tmp_path)
    out = tmp_path / "out"
    real_render = weak_labels.render_outputs

    def render_then_race(rows, header):
        """Render, then let a second run put weak_labels.jsonl in place."""
        files = real_render(rows, header)
        out.mkdir()
        (out / "weak_labels.jsonl").write_bytes(PLACEHOLDER)
        return files

    monkeypatch.setattr(weak_labels, "render_outputs", render_then_race)
    assert weak_labels.main(run_args(copy, sums, out, rules, taxonomy)) == 2
    assert (out / "weak_labels.jsonl").read_bytes() == PLACEHOLDER
    assert sorted(p.name for p in out.iterdir()) == ["weak_labels.jsonl"]
    err = capsys.readouterr().err
    assert_one_line_refusal(err)
    assert err == "weak_labels: cannot write the outputs: FileExistsError\n"


# Fails before the change: no link is made, so the run exits 0.
def test_a_failed_third_link_leaves_no_output(tmp_path, monkeypatch, capsys):
    """Check that a failure on the last link removes the two linked outputs."""
    copy, sums, rules, taxonomy = make_inputs(tmp_path)
    out = tmp_path / "out"
    real_link = os.link
    calls = []

    def link_twice(src, dst):
        """Link two files; refuse the third, as a locked file does."""
        calls.append(Path(dst).name)
        if len(calls) == 3:
            raise PermissionError(13, "Permission denied")
        return real_link(src, dst)

    monkeypatch.setattr(os, "link", link_twice)
    assert weak_labels.main(run_args(copy, sums, out, rules, taxonomy)) == 2
    assert calls == list(weak_labels.OUTPUT_FILES)
    assert not out.exists()
    assert_one_line_refusal(capsys.readouterr().err)


# Fails on: a temporary file left next to the outputs after a good run.
def test_a_good_run_leaves_only_the_three_outputs(tmp_path):
    """Check that a good run leaves exactly the three outputs, no temporary file."""
    copy, sums, rules, taxonomy = make_inputs(tmp_path)
    out = tmp_path / "out"
    assert weak_labels.main(run_args(copy, sums, out, rules, taxonomy)) == 0
    assert sorted(p.name for p in out.iterdir()) == sorted(weak_labels.OUTPUT_FILES)


# Fails before the change: no link is made, so the run writes the outputs (exit 0).
def test_no_hard_links_exits_1_with_one_line_and_leaves_nothing(
    tmp_path, monkeypatch, capsys
):
    """Check exit 1, exactly one stderr line, and an empty out folder."""
    copy, sums, rules, taxonomy = make_inputs(tmp_path)
    out = tmp_path / "out"
    out.mkdir()

    def no_links(src, dst):
        """Refuse every link, as a file system without hard links does."""
        raise OSError(errno.EPERM, "synthetic: no hard links")

    monkeypatch.setattr(os, "link", no_links)
    monkeypatch.setattr(os, "replace", no_fallback)
    monkeypatch.setattr(os, "rename", no_fallback)
    assert weak_labels.main(run_args(copy, sums, out, rules, taxonomy)) == 1
    assert list(out.iterdir()) == []
    err = capsys.readouterr().err
    assert err.count("\n") == 1
    assert err == NO_LINK_LINE
