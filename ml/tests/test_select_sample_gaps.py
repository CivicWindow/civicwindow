"""Gap tests of L115b for select_sample.py, on synthetic data only.

The first tests pin the module note: every sort and tie uses Python code-point order.
The next check that a manifest not in UTF-8 exits 1. The last check that a manifest
path that cannot be opened for another reason (a directory, or permission denied)
exits 1 by the OSError branch. No record and no network.
"""

import random

import pytest

from ml.corpus import select_sample as sel


def write_manifest(path, text):
    """Write ``text`` to ``path`` as UTF-8 bytes; return the path."""
    path.write_bytes(text.encode("utf-8"))
    return path


def select_argv(manifest, out, n=1):
    """Return the command line for one run."""
    return ["select", "--manifest", str(manifest), "--n", str(n), "--out", str(out)]


def assert_one_line_refusal(err):
    """Check that ``err`` is one line from the command, with no traceback."""
    assert err.startswith("select_sample: ")
    assert err.endswith("\n")
    assert err.count("\n") == 1
    assert "Traceback" not in err


# Fails on: a quota tie broken by a locale or case-folded name order.
def test_g1_a_quota_tie_goes_to_the_upper_case_client_first():
    """Check that a "B"/"a" quota tie goes to "B", first by code point."""
    assert "B" < "a"
    assert sel.quotas({"a": 1, "B": 1}, 1) == {"B": 1, "a": 0}


# Fails on: a result sorted by locale or case-folded order.
def test_g1_the_selection_is_sorted_by_code_point():
    """Check that clients and ids come out in code-point order, not locale order."""
    manifest_rows = [
        {"id": "b-1", "client": "a"},
        {"id": "B-1", "client": "a"},
        {"id": "a-1", "client": "a"},
        {"id": "Z-1", "client": "B"},
        {"id": "z-1", "client": "B"},
    ]
    picked = sel.select_sample(manifest_rows, n=5, seed=115)
    assert picked == [
        ("B", "Z-1"),
        ("B", "z-1"),
        ("a", "B-1"),
        ("a", "a-1"),
        ("a", "b-1"),
    ]


# Fails on: the ids sorted by another order before the shuffle.
def test_g1_each_client_is_shuffled_from_its_code_point_sorted_ids():
    """Check a partial pick against Random(seed) on the code-point-sorted ids."""
    ids = ["b-1", "B-2", "a-3", "A-4", "_-5", "1-6"]
    manifest_rows = [{"id": record_id, "client": "c"} for record_id in ids]
    order = sorted(ids)
    assert order == ["1-6", "A-4", "B-2", "_-5", "a-3", "b-1"]
    random.Random(115).shuffle(order)
    picked = sel.select_sample(manifest_rows, n=3, seed=115)
    assert picked == sorted(("c", record_id) for record_id in order[:3])


# Fails on: a traceback, or an exit other than 1, for a manifest not in UTF-8.
@pytest.mark.parametrize(
    "data",
    [
        b"id,client,title\nx-1,a,synthetic caf\xe9 title\n",
        "id,client\nx-1,a\n".encode("utf-16"),
    ],
    ids=["latin-1", "utf-16"],
)
def test_g2_a_manifest_not_in_utf8_exits_1_with_one_line(data, tmp_path, capsys):
    """Check that a non-UTF-8 manifest exits 1, writes nothing, and names no title."""
    manifest = tmp_path / "manifest.csv"
    manifest.write_bytes(data)
    with pytest.raises(UnicodeDecodeError):
        sel.read_manifest(manifest)
    out = tmp_path / "out"
    assert sel.main(select_argv(manifest, out)) == 1
    assert not out.exists()
    err = capsys.readouterr().err
    assert_one_line_refusal(err)
    assert "codec can't decode" in err
    assert "synthetic" not in err


# Fails on: a traceback, or an exit other than 1, for a directory path.
def test_g3_a_directory_as_the_manifest_exits_1_with_one_line(tmp_path, capsys):
    """Check that a directory given as the manifest exits 1 and writes nothing."""
    folder = tmp_path / "manifest_dir"
    folder.mkdir()
    out = tmp_path / "out"
    assert sel.main(select_argv(folder, out)) == 1
    assert not out.exists()
    err = capsys.readouterr().err
    assert_one_line_refusal(err)
    # POSIX raises IsADirectoryError; Windows raises PermissionError.
    assert err in {
        "select_sample: cannot read the manifest (IsADirectoryError)\n",
        "select_sample: cannot read the manifest (PermissionError)\n",
    }


# Fails on: permission denied on a present manifest not exiting 1.
# open is patched in the module: chmod does not deny a read on Windows, and root
# ignores it on POSIX, so a real permission bit would not test the same thing.
def test_g3_permission_denied_on_the_manifest_exits_1_with_one_line(
    tmp_path, monkeypatch, capsys
):
    """Check that a PermissionError on open exits 1 with one line, writing nothing."""
    manifest = write_manifest(tmp_path / "manifest.csv", "id,client\nx-1,a\n")

    def refuse(*args, **kwargs):
        """Raise PermissionError, as opening an unreadable manifest does."""
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(sel, "open", refuse, raising=False)
    out = tmp_path / "out"
    assert sel.main(select_argv(manifest, out)) == 1
    assert not out.exists()
    err = capsys.readouterr().err
    assert err == "select_sample: cannot read the manifest (PermissionError)\n"
