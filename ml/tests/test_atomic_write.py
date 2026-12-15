"""Tests for ml/labelling/_atomic_write.py, on synthetic bytes only."""

from __future__ import annotations

import errno
import importlib.util
import os
import sys
from pathlib import Path

import pytest

SOURCE_FILE = Path(__file__).resolve().parents[1] / "labelling" / "_atomic_write.py"
FILES = {"first.txt": b"synthetic first", "second.txt": b"synthetic second"}
PLACEHOLDER = b"synthetic placeholder"


def _load(name, path):
    # ml/ has no package setting for pytest, so the module is loaded from its path.
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


atomic_write = _load("civicwindow_ml_labelling_atomic_write_tests", SOURCE_FILE)


def names_in(folder):
    """Return the sorted names in `folder`."""
    return sorted(p.name for p in folder.iterdir())


def test_a_good_write_leaves_only_the_finals_with_their_bytes(tmp_path):
    """Check that every final holds its bytes and no temporary file is left."""
    out = tmp_path / "out"
    atomic_write.write_all(out, FILES)
    assert names_in(out) == sorted(FILES)
    for name, data in FILES.items():
        assert (out / name).read_bytes() == data


def test_an_existing_final_is_never_replaced(tmp_path):
    """Check that a final that exists before the call is kept, byte for byte."""
    out = tmp_path / "out"
    out.mkdir()
    (out / "second.txt").write_bytes(PLACEHOLDER)
    with pytest.raises(FileExistsError):
        atomic_write.write_all(out, FILES)
    assert names_in(out) == ["second.txt"]
    assert (out / "second.txt").read_bytes() == PLACEHOLDER


def test_a_final_that_appears_just_before_its_link_is_kept(tmp_path, monkeypatch):
    """Check that a file made after the temps, before the link, is kept."""
    out = tmp_path / "out"
    real_link = os.link

    def race_then_link(src, dst):
        """Let a second run put the final in place, then link as the helper does."""
        if Path(dst).name == "first.txt" and not Path(dst).exists():
            Path(dst).write_bytes(PLACEHOLDER)
        return real_link(src, dst)

    monkeypatch.setattr(os, "link", race_then_link)
    with pytest.raises(FileExistsError):
        atomic_write.write_all(out, FILES)
    assert names_in(out) == ["first.txt"]
    assert (out / "first.txt").read_bytes() == PLACEHOLDER


def test_a_failed_second_link_removes_the_first_final_and_the_new_folder(
    tmp_path, monkeypatch
):
    """Check all or none: a failure on the 2nd link leaves no final and no folder."""
    out = tmp_path / "out"
    real_link = os.link
    calls = []

    def link_once(src, dst):
        """Link the first file; refuse the second, as a locked file does."""
        calls.append(Path(dst).name)
        if len(calls) == 2:
            raise PermissionError(13, "Permission denied")
        return real_link(src, dst)

    monkeypatch.setattr(os, "link", link_once)
    with pytest.raises(PermissionError):
        atomic_write.write_all(out, FILES)
    assert calls == list(FILES)
    assert not out.exists()


def test_a_temp_that_cannot_be_removed_after_the_links_undoes_them(
    tmp_path, monkeypatch
):
    """Check all or none at step 4: a failed temp unlink removes every final."""
    out = tmp_path / "out"
    real_unlink = Path.unlink
    first_temp = atomic_write.temp_name("first.txt")
    second_temp = atomic_write.temp_name("second.txt")
    calls = []

    def unlink_fails_once(self, missing_ok=False):
        """Refuse the first removal of the first temp, as an open handle does."""
        calls.append(self.name)
        if calls == [first_temp]:
            raise PermissionError(13, "Permission denied")
        return real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink_fails_once)
    with pytest.raises(PermissionError):
        atomic_write.write_all(out, FILES)
    assert calls == [first_temp, "first.txt", "second.txt", first_temp, second_temp]
    assert not out.exists()


def test_another_runs_temp_file_is_left_alone(tmp_path):
    """Check that a temp name held by another run fails here and is not removed."""
    out = tmp_path / "out"
    out.mkdir()
    (out / atomic_write.temp_name("first.txt")).write_bytes(PLACEHOLDER)
    with pytest.raises(FileExistsError):
        atomic_write.write_all(out, FILES)
    assert names_in(out) == [atomic_write.temp_name("first.txt")]
    assert (out / atomic_write.temp_name("first.txt")).read_bytes() == PLACEHOLDER


def test_a_file_system_without_hard_links_is_refused_cleanly(tmp_path, monkeypatch):
    """Check that no hard links gives LinkUnsupportedError and no fallback."""
    out = tmp_path / "out"
    out.mkdir()

    def no_links(src, dst):
        """Refuse every link, as a file system without hard links does."""
        raise OSError(errno.EPERM, "Operation not permitted")

    def no_fallback(src, dst):
        """Fail loudly if the helper ever tries to rename instead."""
        raise AssertionError("the helper must not fall back to a rename")

    monkeypatch.setattr(os, "link", no_links)
    monkeypatch.setattr(os, "replace", no_fallback)
    monkeypatch.setattr(os, "rename", no_fallback)
    with pytest.raises(atomic_write.LinkUnsupportedError) as caught:
        atomic_write.write_all(out, FILES)
    assert not isinstance(caught.value, OSError)
    assert str(caught.value) == atomic_write.NO_LINK_MESSAGE
    assert caught.value.exit_code == 1
    assert out.exists()
    assert names_in(out) == []


@pytest.mark.parametrize("name", ["", ".", "..", "sub/first.txt"])
def test_a_name_that_is_not_a_plain_file_name_is_refused(tmp_path, name):
    """Check that a bad name raises ValueError before anything is written."""
    out = tmp_path / "out"
    with pytest.raises(ValueError):
        atomic_write.write_all(out, {name: b"synthetic"})
    assert not out.exists()


def refuse_rename(src, dst):
    """Fail loudly if the helper ever tries to rename instead of linking."""
    raise AssertionError("the helper must not fall back to a rename")


@pytest.mark.skipif(sys.platform != "win32", reason="winerror is set only on Windows")
@pytest.mark.parametrize("winerror", [1, 50])
def test_a_windows_no_link_code_is_refused_with_no_fallback(
    tmp_path, monkeypatch, winerror
):
    """Check that winerror 1 or 50 from os.link gives LinkUnsupportedError."""
    out = tmp_path / "out"
    raised = []

    def no_links(src, dst):
        """Refuse the link as FAT32 or exFAT does, with a Windows error code."""
        err = OSError(None, "synthetic: no hard links", None, winerror)
        raised.append(err)
        raise err

    # Only the winerror branch can match: the errno set is emptied for this test.
    monkeypatch.setattr(atomic_write, "NO_LINK_ERRNOS", frozenset())
    monkeypatch.setattr(os, "link", no_links)
    monkeypatch.setattr(os, "replace", refuse_rename)
    monkeypatch.setattr(os, "rename", refuse_rename)
    with pytest.raises(atomic_write.LinkUnsupportedError):
        atomic_write.write_all(out, FILES)
    assert raised[0].winerror == winerror
    assert not out.exists()


@pytest.mark.parametrize("name", ["EPERM", "ENOTSUP", "EOPNOTSUPP"])
def test_a_posix_no_link_errno_is_refused_with_no_fallback(tmp_path, monkeypatch, name):
    """Check that EPERM, ENOTSUP or EOPNOTSUPP from os.link is refused cleanly."""
    code = getattr(errno, name, None)
    if code is None:
        pytest.skip(f"errno.{name} is not defined on this platform")
    out = tmp_path / "out"

    def no_links(src, dst):
        """Refuse the link as a file system without hard links does."""
        raise OSError(code, "synthetic: no hard links")

    # Only the errno branch can match: the winerror set is emptied for this test.
    monkeypatch.setattr(atomic_write, "NO_LINK_WINERRORS", frozenset())
    monkeypatch.setattr(os, "link", no_links)
    monkeypatch.setattr(os, "replace", refuse_rename)
    monkeypatch.setattr(os, "rename", refuse_rename)
    with pytest.raises(atomic_write.LinkUnsupportedError):
        atomic_write.write_all(out, FILES)
    assert not out.exists()
