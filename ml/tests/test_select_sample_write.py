"""Tests that select_sample.py refuses a failed write cleanly, on synthetic data.

A write that fails exits 1 with one line on standard error, and leaves no output
file behind. A rerun into the same folder is refused and changes no byte, and a
file system without hard links exits 1. No record and no network. These tests
fail on the code before the atomic write and pass with it.
"""

import errno
import os

from ml.corpus import select_sample as sel

MANIFEST = "id,client\nx-1,a\nx-2,a\ny-1,b\n"
OUTPUT_FILES = ("selection.csv", "selection_header.json")
NO_LINK_LINE = (
    "select_sample: cannot write the selection "
    "(the out folder's file system cannot make hard links)\n"
)


def write_manifest(path, text=MANIFEST):
    """Write ``text`` to ``path`` as UTF-8 bytes; return the path."""
    path.write_bytes(text.encode("utf-8"))
    return path


def select_argv(manifest, out, n=2):
    """Return the command line for one run."""
    return ["select", "--manifest", str(manifest), "--n", str(n), "--out", str(out)]


def assert_one_line_refusal(err):
    """Check that ``err`` is one line from the command, with no traceback."""
    assert err.startswith("select_sample: ")
    assert err.endswith("\n")
    assert err.count("\n") == 1
    assert "Traceback" not in err


def refuse_second_write_bytes(monkeypatch):
    """Make the 2nd Path.write_bytes (the header temp) raise OSError(28)."""
    real_write_bytes = sel.Path.write_bytes
    calls = []

    def write_bytes(self, data):
        """Write the first temp; refuse the second, as a full disk does."""
        calls.append(self.name)
        if len(calls) == 2:
            raise OSError(28, "No space left on device")
        return real_write_bytes(self, data)

    monkeypatch.setattr(sel.Path, "write_bytes", write_bytes)
    return calls


def no_fallback(src, dst):
    """Fail loudly if anything tries to rename instead of linking."""
    raise AssertionError("no fallback rename is allowed")


# Fails before the change: the write outside the try (a traceback, not exit 1).
def test_an_out_path_that_is_a_file_exits_1_with_one_line(tmp_path, capsys):
    """Check that an --out that is a file exits 1, one line, file unchanged."""
    manifest = write_manifest(tmp_path / "manifest.csv")
    out = tmp_path / "out"
    out.write_bytes(b"synthetic placeholder\n")
    assert sel.main(select_argv(manifest, out)) == 1
    assert out.read_bytes() == b"synthetic placeholder\n"
    err = capsys.readouterr().err
    assert_one_line_refusal(err)
    assert err.startswith("select_sample: cannot write the selection (")


# Fails before the change: selection.csv left behind when the header write fails.
def test_a_failed_header_write_exits_1_and_leaves_no_output(
    tmp_path, monkeypatch, capsys
):
    """Check that a failed header write exits 1 and removes the new folder."""
    manifest = write_manifest(tmp_path / "manifest.csv")
    out = tmp_path / "out"
    calls = refuse_second_write_bytes(monkeypatch)
    assert sel.main(select_argv(manifest, out)) == 1
    assert calls == [".selection.csv.tmp", ".selection_header.json.tmp"]
    assert not out.exists()
    err = capsys.readouterr().err
    assert err == "select_sample: cannot write the selection (OSError)\n"


# Fails before the change: a partial file left in a folder that existed before the run.
def test_a_failed_write_into_an_empty_out_folder_leaves_it_empty(
    tmp_path, monkeypatch, capsys
):
    """Check that a failed write leaves an existing empty folder empty."""
    manifest = write_manifest(tmp_path / "manifest.csv")
    out = tmp_path / "out"
    out.mkdir()
    refuse_second_write_bytes(monkeypatch)
    assert sel.main(select_argv(manifest, out)) == 1
    assert list(out.iterdir()) == []
    assert_one_line_refusal(capsys.readouterr().err)


# Fails before the change: selection.csv kept when the header link fails.
def test_a_failed_second_link_leaves_no_selection(tmp_path, monkeypatch, capsys):
    """Check that a failure on the second link removes the linked selection."""
    manifest = write_manifest(tmp_path / "manifest.csv")
    out = tmp_path / "out"
    real_link = os.link
    calls = []

    def link_once(src, dst):
        """Link the first file; refuse the second, as a locked file does."""
        calls.append(dst)
        if len(calls) == 2:
            raise PermissionError(13, "Permission denied")
        return real_link(src, dst)

    monkeypatch.setattr(os, "link", link_once)
    assert sel.main(select_argv(manifest, out)) == 1
    assert len(calls) == 2
    assert not out.exists()
    err = capsys.readouterr().err
    assert err == "select_sample: cannot write the selection (PermissionError)\n"


# Fails on: a temporary file left next to the outputs after a good run.
def test_a_good_run_leaves_only_the_two_outputs(tmp_path):
    """Check that a good run leaves exactly the two outputs, no temporary file."""
    manifest = write_manifest(tmp_path / "manifest.csv")
    out = tmp_path / "out"
    assert sel.main(select_argv(manifest, out)) == 0
    assert sorted(p.name for p in out.iterdir()) == sorted(OUTPUT_FILES)
    assert (out / "selection.csv").read_text("utf-8").startswith("client,id\n")


# Fails before the change: a rerun into the same --out replaces the first selection.
def test_a_rerun_into_the_same_out_is_refused_and_keeps_the_first(tmp_path, capsys):
    """Check that a second run into one folder exits 1 and changes no byte."""
    manifest = write_manifest(tmp_path / "manifest.csv")
    out = tmp_path / "out"
    assert sel.main(select_argv(manifest, out) + ["--seed", "1"]) == 0
    before = {p.name: p.read_bytes() for p in out.iterdir()}
    capsys.readouterr()
    assert sel.main(select_argv(manifest, out) + ["--seed", "2"]) == 1
    assert {p.name: p.read_bytes() for p in out.iterdir()} == before
    err = capsys.readouterr().err
    assert_one_line_refusal(err)
    assert err == "select_sample: cannot write the selection (FileExistsError)\n"


# Fails before the change: no link is made, so the run writes both files (exit 0).
def test_no_hard_links_exits_1_with_one_line_and_leaves_nothing(
    tmp_path, monkeypatch, capsys
):
    """Check exit 1, exactly one stderr line, and an empty out folder."""
    manifest = write_manifest(tmp_path / "manifest.csv")
    out = tmp_path / "out"
    out.mkdir()

    def no_links(src, dst):
        """Refuse every link, as a file system without hard links does."""
        raise OSError(errno.EPERM, "synthetic: no hard links")

    monkeypatch.setattr(os, "link", no_links)
    monkeypatch.setattr(os, "replace", no_fallback)
    monkeypatch.setattr(os, "rename", no_fallback)
    assert sel.main(select_argv(manifest, out)) == 1
    assert list(out.iterdir()) == []
    err = capsys.readouterr().err
    assert err.count("\n") == 1
    assert err == NO_LINK_LINE
