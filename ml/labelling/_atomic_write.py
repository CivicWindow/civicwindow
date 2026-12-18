"""Write a set of output files into one folder: all or none, never overwriting.

Used by filter_items.py, join_items.py and weak_labels.py (ml/labelling) and by
select_sample.py and build_corpus.py (ml/corpus). Each file is written to an
exclusive temporary name in the same folder, then given its final name with
os.link, which refuses a name that exists. On any failure the files this call
made are removed, and the folder too if this call created it. A file system
that cannot make hard links is refused with LinkUnsupportedError: there is no
fallback that could overwrite. The module makes no network call.
"""

from __future__ import annotations

import errno
import os
from pathlib import Path

# os.link errors that mean "this file system has no hard links".
NO_LINK_ERRNOS = frozenset(
    code
    for code in (
        errno.EPERM,
        getattr(errno, "ENOTSUP", None),
        getattr(errno, "EOPNOTSUPP", None),
    )
    if code is not None
)
# Windows: ERROR_INVALID_FUNCTION (1: FAT32, exFAT) and ERROR_NOT_SUPPORTED (50).
NO_LINK_WINERRORS = frozenset({1, 50})
NO_LINK_MESSAGE = "the out folder's file system cannot make hard links"


class LinkUnsupportedError(Exception):
    """The out folder's file system cannot make hard links; nothing was written.

    Not an OSError, so a caller's ``except OSError`` cannot swallow it. Each
    caller exits 1 with one line.
    """

    exit_code = 1


def temp_name(name):
    """Return the temporary name for the output `name`."""
    return f".{name}.tmp"


def check_names(names):
    """Refuse an empty list, a duplicate, or a name with a folder part."""
    if not names:
        raise ValueError("no output to write")
    if len(set(names)) != len(names):
        raise ValueError("an output name is listed twice")
    for name in names:
        if name in ("", ".", "..") or Path(name).name != name or "/" in name:
            raise ValueError("an output name must be a plain file name")


def link_unsupported(err):
    """Return True if `err`, raised by os.link, means "no hard links here"."""
    if getattr(err, "winerror", None) in NO_LINK_WINERRORS:
        return True
    return err.errno in NO_LINK_ERRNOS


def write_all(out, files):
    """Write `files` ({name: bytes}, in order) into `out`; return None.

    Raises FileExistsError if a final name or a temporary name exists,
    LinkUnsupportedError if the file system cannot make hard links, any other
    OSError from the file system, and ValueError for a bad name. Nothing this
    call made is left behind after a failure, unless the cleanup itself cannot
    remove a file (a scanner may hold it open). A leftover file (a
    ``.<name>.tmp`` or a final) then makes the next run fail with a
    FileExistsError, and the one-line message names no path: delete it by
    hand.
    """
    out = Path(out)
    names = list(files)
    check_names(names)
    created = not out.exists()
    out.mkdir(parents=True, exist_ok=True)
    made, linked = [], []
    try:
        for name in names:
            temp = out / temp_name(name)
            temp.touch(exist_ok=False)
            made.append(temp)
            temp.write_bytes(files[name])
        for name in names:
            try:
                os.link(out / temp_name(name), out / name)
            except OSError as err:
                if link_unsupported(err):
                    raise LinkUnsupportedError(NO_LINK_MESSAGE) from None
                raise
            linked.append(out / name)
        for temp in list(made):
            temp.unlink()
            made.remove(temp)
    except BaseException:
        for path in (*linked, *made):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        if created:
            try:
                out.rmdir()
            except OSError:
                pass
        raise
