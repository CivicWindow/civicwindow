"""Build the relevance pairs over interests and records.

Each candidate pair goes through pairs.pair_row(). A refused row (PairRowError,
which includes DuplicatePairError) is counted by its reason and skipped.
A SourceLinkError is not caught: a pending pattern, or any other SourceLinkError,
stops the build, and nothing is returned or written.

The pairs per interest, the pair_id form and the output path come in as parameters
with no defaults, and the caller gives the records in the order to try them.
make_pairs.py sets all of these for the pairs file.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from ml.evaluation.relevance import pairs

__all__ = ["build_pairs", "refuse_existing", "write_pairs"]


def _check_count(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError("pairs_per_interest is not a positive integer")


def build_pairs(interests, records, *, pairs_per_interest, pair_id, pattern=None):
    """Return the built rows and a Counter of the refused rows by reason.

    ``interests`` is a sequence of (interest_id, interest_text) pairs.
    ``records`` is a sequence of corpus rows, tried in the order given.
    ``pairs_per_interest`` caps the rows kept for one interest. ``pair_id(row)``
    returns the row's pair_id, which must be a non-empty string, unique in the
    build. ``pattern`` goes to pair_row() unchanged. A refused row is counted
    under its message, which names a field, never a value. A SourceLinkError
    stops the build.
    """
    _check_count(pairs_per_interest)
    records = list(records)
    rows, refused, seen, ids = [], Counter(), set(), set()
    for interest_id, interest_text in interests:
        kept = 0
        for record in records:
            if kept == pairs_per_interest:
                break
            try:
                row = pairs.pair_row(
                    interest_id, interest_text, record, seen, pattern=pattern
                )
            except pairs.PairRowError as err:
                refused[str(err)] += 1
                continue
            value = pair_id(row)
            if not isinstance(value, str) or value.strip() == "" or value in ids:
                raise ValueError("pair_id is missing or not unique")
            ids.add(value)
            rows.append({"pair_id": value, **row})
            kept += 1
    return rows, refused


def refuse_existing(*paths):
    """Raise ``ValueError`` if one of ``paths`` is there already.

    A command with several outputs calls this before it opens the first one, so that
    a later one that exists leaves no output half written.
    """
    for path in paths:
        if Path(path).exists():
            raise ValueError(f"{Path(path).name} exists already")


def write_pairs(rows, path):
    """Write ``rows`` to ``path`` as JSON lines, and return the count.

    The caller gives the path; there is no default. An existing file
    is not overwritten: mode "x" raises FileExistsError. Every line is made and
    encoded before the file is opened, so a row that can't be written as UTF-8
    (a lone surrogate in a title) raises UnicodeEncodeError and no file is made.
    """
    lines = [json.dumps(row, ensure_ascii=False) for row in rows]
    for line in lines:
        line.encode("utf-8")  # raises here, before the file exists
    with open(path, "x", encoding="utf-8", newline="") as out:
        for line in lines:
            print(line, file=out)
    return len(lines)
