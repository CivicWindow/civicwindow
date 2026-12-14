"""Tests for select_sample.py's manifest hash and refusals, on synthetic data.

The header's manifest_sha256 is the hash of the bytes the selection used, even
if the file changes after the parse. A short row or a blank id exits 1 naming
the line number only. A csv.Error exits 1 with one line naming the line number.
The last test is a guard that passes before the fix too. No record, no network.
"""

import csv
import hashlib
import json

import pytest

from ml.corpus import select_sample as sel

MANIFEST = b"id,client\nx-1,a\nx-2,a\ny-1,b\n"


def select_argv(manifest, out, n=2):
    """Return the command line for one run."""
    return ["select", "--manifest", str(manifest), "--n", str(n), "--out", str(out)]


def read_header(out):
    """Return the parsed selection_header.json in `out`."""
    return json.loads((out / "selection_header.json").read_text("utf-8"))


def assert_one_line_refusal(err):
    """Check that `err` is one line from the command, with no traceback."""
    assert err.startswith("select_sample: ")
    assert err.endswith("\n")
    assert err.count("\n") == 1
    assert "Traceback" not in err


# Fails before the change: the manifest hashed by a second read after the parse.
def test_the_header_hashes_the_bytes_the_selection_used(tmp_path, monkeypatch):
    """Check that a manifest changed after the parse doesn't change the header."""
    manifest = tmp_path / "manifest.csv"
    manifest.write_bytes(MANIFEST)
    real_select = sel.select_sample

    def select_then_change(rows, n, seed):
        """Select as usual, then change the manifest on disk (the race)."""
        picked = real_select(rows, n, seed)
        manifest.write_bytes(MANIFEST + b"z-1,c\n")
        return picked

    monkeypatch.setattr(sel, "select_sample", select_then_change)
    out = tmp_path / "out"
    assert sel.main(select_argv(manifest, out)) == 0
    header = read_header(out)
    assert header["manifest_sha256"] == hashlib.sha256(MANIFEST).hexdigest()


# Fails before the change: a short row or blank id read as id or client "None" or "".
@pytest.mark.parametrize(
    "data",
    [b"id,client\nx-1,a\nx-2\n", b"id,client\nx-1,a\n,b\n"],
    ids=["short-row", "blank-id"],
)
def test_a_short_row_or_blank_id_exits_1_naming_the_line(data, tmp_path, capsys):
    """Check that the refusal is exit 1, one line, line 3, and no value."""
    manifest = tmp_path / "manifest.csv"
    manifest.write_bytes(data)
    out = tmp_path / "out"
    assert sel.main(select_argv(manifest, out, n=1)) == 1
    assert not out.exists()
    err = capsys.readouterr().err
    assert_one_line_refusal(err)
    assert err == "select_sample: manifest line 3: no id or client\n"


# Fails before the change: csv.Error escaping main as a traceback.
def test_a_csv_error_exits_1_naming_the_line(tmp_path, capsys):
    """Check that a field over the csv limit exits 1 with one line, no text."""
    manifest = tmp_path / "manifest.csv"
    manifest.write_bytes(b"id,client\nx-1," + b"s" * 100 + b"\n")
    out = tmp_path / "out"
    old_limit = csv.field_size_limit(64)
    try:
        code = sel.main(select_argv(manifest, out, n=1))
    finally:
        csv.field_size_limit(old_limit)
    assert code == 1
    assert not out.exists()
    err = capsys.readouterr().err
    assert_one_line_refusal(err)
    assert err == "select_sample: manifest line 2: not valid CSV\n"
    assert "sss" not in err


# Guard, passes before the fix too: the success bytes and hash are unchanged.
def test_an_untouched_run_is_byte_identical_and_hashes_the_file(tmp_path):
    """Check that two runs give the same bytes and the header hashes the file."""
    manifest = tmp_path / "manifest.csv"
    manifest.write_bytes(MANIFEST)
    outs = [tmp_path / "out1", tmp_path / "out2"]
    for out in outs:
        assert sel.main(select_argv(manifest, out)) == 0
    for name in ("selection.csv", "selection_header.json"):
        assert (outs[0] / name).read_bytes() == (outs[1] / name).read_bytes()
    header = read_header(outs[0])
    assert header["manifest_sha256"] == hashlib.sha256(MANIFEST).hexdigest()
