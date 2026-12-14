"""Tests that weak_labels.py refuses non-UTF-8 input cleanly, on synthetic data.

Each of the four readers (rules, taxonomy, sums, matters) gets a non-UTF-8 input
and must exit with one line: 2, or 3 for the sums file. A failed write is pinned
as a strict xfail until the write is caught. Every text here is written for this
file. No test connects a socket.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

SOURCE_FILE = Path(__file__).resolve().parents[1] / "labelling" / "weak_labels.py"
SYNTH_TERM = "synthetic café"


def _load(name, path):
    # ml/ has no package setting for pytest, so the module is loaded from its path.
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


weak_labels = _load("civicwindow_ml_labelling_weak_labels_encoding", SOURCE_FILE)


def put(path, data):
    """Write `data` bytes to `path`, making its folder; return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def taxonomy_text():
    """Return a synthetic taxonomy listing the v0 ids, with one non-ASCII line."""
    lines = ["# Synthetic taxonomy", "", "| id | name |", "|---|---|"]
    lines += [f"| `{label}` | {label} |" for label in weak_labels.TAXONOMY_V0_IDS]
    lines += ["", f"Note: {SYNTH_TERM}."]
    return "\n".join(lines) + "\n"


def rules_text():
    """Return a one-rule synthetic rules file with a non-ASCII match term."""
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
    """Return one synthetic matter row whose name holds a non-ASCII term."""
    row = {
        "MatterId": 1,
        "MatterName": f"Synthetic housing item, {SYNTH_TERM}",
        "MatterTitle": None,
        "MatterBodyName": "Synthetic Other Body",
    }
    return json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"


def make_inputs(root, bad=None):
    """Write all four inputs; the one named by `bad` is not UTF-8."""

    def encoding(kind):
        return "latin-1" if kind == bad else "utf-8"

    rules = put(root / "rules.json", rules_text().encode(encoding("rules")))
    taxonomy = put(root / "taxonomy.md", taxonomy_text().encode(encoding("taxonomy")))
    copy = root / "copy_synthetic"
    matters = put(
        copy / "synthalpha" / "matters.jsonl",
        matters_text().encode(encoding("matters")),
    )
    # The sums file lists the real hash, so a latin-1 matters file passes the check
    # and reaches read_rows.
    digest = hashlib.sha256(matters.read_bytes()).hexdigest()
    sums_data = f"{digest}  synthalpha/matters.jsonl\n".encode("utf-8")
    if bad == "sums":
        sums_data += f"# {SYNTH_TERM}\n".encode("latin-1")
    sums = put(copy / "SHA256SUMS.txt", sums_data)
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


# Fails before the change: UnicodeDecodeError not caught (a traceback, exit 1).
@pytest.mark.parametrize(
    "bad, code",
    [("rules", 2), ("taxonomy", 2), ("sums", 3), ("matters", 2)],
    ids=["rules-2", "taxonomy-2", "sums-3", "matters-2"],
)
def test_an_input_not_in_utf8_exits_with_one_line(bad, code, tmp_path, capsys):
    """Check that a non-UTF-8 input exits with its code, one line, no text."""
    copy, sums, rules, taxonomy = make_inputs(tmp_path, bad)
    out = tmp_path / "out"
    assert weak_labels.main(run_args(copy, sums, out, rules, taxonomy)) == code
    assert not out.exists()
    err = capsys.readouterr().err
    assert_one_line_refusal(err)
    assert "not UTF-8" in err
    assert "caf" not in err.casefold()
    assert "synthetic" not in err.casefold()


# Fails on: a fixture fault that would make the cases above pass for another reason.
def test_the_utf8_control_runs(tmp_path):
    """Check that the same inputs in UTF-8 run with exit 0 and fire the rule."""
    copy, sums, rules, taxonomy = make_inputs(tmp_path)
    out = tmp_path / "out"
    assert weak_labels.main(run_args(copy, sums, out, rules, taxonomy)) == 0
    assert sorted(p.name for p in out.iterdir()) == sorted(weak_labels.OUTPUT_FILES)
    rows = (out / "weak_labels.jsonl").read_text("utf-8").splitlines()
    assert json.loads(rows[0])["fired"] == ["t_kw_housing"]


# Fails before the change: a failed write not caught, or outputs left behind.
@pytest.mark.xfail(
    strict=True,
    raises=OSError,
    reason="the output write is not caught yet",
)
def test_a_failed_write_exits_2_and_leaves_no_output(tmp_path, monkeypatch, capsys):
    """Check that a failure on the second output write exits 2, leaving nothing."""
    copy, sums, rules, taxonomy = make_inputs(tmp_path)
    out = tmp_path / "out"
    real_write_bytes = Path.write_bytes
    calls = []

    def fail_second(self, data):
        """Write the first output; refuse the second, as a full disk does."""
        calls.append(self.name)
        if len(calls) == 2:
            raise OSError(28, "No space left on device")
        return real_write_bytes(self, data)

    monkeypatch.setattr(Path, "write_bytes", fail_second)
    assert weak_labels.main(run_args(copy, sums, out, rules, taxonomy)) == 2
    assert not out.exists() or list(out.iterdir()) == []
    assert_one_line_refusal(capsys.readouterr().err)
