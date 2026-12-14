"""Tests that select_sample.py refuses a failed write cleanly, on synthetic data.

A write that fails exits 1 with one line on standard error, and leaves no output
file behind. No record and no network. These tests fail on the code before the
atomic write and pass with it.
"""

from ml.corpus import select_sample as sel

MANIFEST = "id,client\nx-1,a\nx-2,a\ny-1,b\n"
OUTPUT_FILES = ("selection.csv", "selection_header.json")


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


def refuse_write_text(*args, **kwargs):
    """Raise OSError, as a full disk does on the header write."""
    raise OSError(28, "No space left on device")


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
    monkeypatch.setattr(sel.Path, "write_text", refuse_write_text)
    assert sel.main(select_argv(manifest, out)) == 1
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
    monkeypatch.setattr(sel.Path, "write_text", refuse_write_text)
    assert sel.main(select_argv(manifest, out)) == 1
    assert list(out.iterdir()) == []
    assert_one_line_refusal(capsys.readouterr().err)


# Fails before the change: selection.csv kept when the header rename fails.
def test_a_failed_second_rename_leaves_no_selection(tmp_path, monkeypatch, capsys):
    """Check that a failure on the second rename removes the renamed selection."""
    manifest = write_manifest(tmp_path / "manifest.csv")
    out = tmp_path / "out"
    real_replace = sel.os.replace
    calls = []

    def replace_once(src, dst):
        """Rename the first file; refuse the second, as a locked file does."""
        calls.append(dst)
        if len(calls) == 2:
            raise PermissionError(13, "Permission denied")
        return real_replace(src, dst)

    monkeypatch.setattr(sel.os, "replace", replace_once)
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
