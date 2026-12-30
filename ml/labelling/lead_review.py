"""The lead's blind review of the 100 held-out records: a sheet and a file.

This module has no command line: the commands rest-sheet and lead-labels of
join_items.py call it. A message names the input, and gives a count or a line
number where there is one. It never holds a title, an id or an answer.

rest_sheet makes the sheet for the held-out records that the split's second
review does not ask for. It reads the corpus and the split. No labels file is an
input, so the sheet cannot hint at a label that exists.

lead_labels puts the two filled sheets and the settled answers together, one row
for each held-out record. It reads the labels file as it is now and as it was
before anything was settled. An answer that differs from the earlier labels needs
a settled row, and a settled row needs such an answer. The labels file must hold
what was settled. If another file is given as the earlier one, this may not
notice it: the printed sha256 says which file it was.
"""

from __future__ import annotations

import csv
import importlib.util
import io
import sys
from datetime import datetime
from pathlib import Path

SHEET_FILE = "held_out_rest_sheet.csv"
LEAD_FILE = "lead_labels_100.jsonl"
ANSWER_COLUMNS = ("client", "id", "labels")
NONE_WORD = "none"
UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def _load(stem):
    """Load ml/labelling/<stem>.py once, from its path, under one name."""
    name = f"ml.labelling.{stem}"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parent / f"{stem}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


check_labels = _load("check_labels")
held_out_split = _load("held_out_split")


class ReviewError(Exception):
    """A refused input. The command exits 2."""

    exit_code = 2


# What rest_sheet and lead_labels raise for a refused input.
ERRORS = (ReviewError, check_labels.InputError, held_out_split.SplitError)


def read_bytes(path, name):
    """Return a file's bytes, or refuse it by its name and the error type."""
    try:
        return Path(path).read_bytes()
    except OSError as err:
        raise ReviewError(f"cannot read {name}: {type(err).__name__}") from None


def read_sides(split):
    """Return (rows, sha256) of the split, as check_labels reads and checks it."""
    sides, digest = check_labels.read_split(split)
    check_labels.check_split(sides)
    return sides, digest


def held_out_pairs(sides, asked):
    """Return the held-out (client, id) pairs whose second_review is `asked`."""
    return {
        (client, record_id)
        for record_id, (_, client, side, mark) in sides.items()
        if side == check_labels.HELD_OUT and mark == asked
    }


def rest_sheet(corpus, split):
    """Return (files, counts): the sheet of the held-out records not asked for yet.

    The rows are sorted by (client, id) and numbered from 1, as in the first sheet.
    """
    sides, split_sha256 = read_sides(split)
    rest = sorted(held_out_pairs(sides, asked=False))
    corpus_bytes = read_bytes(corpus, "the corpus")
    titles = {
        (row["client"], row["id"]): row["title"]
        for row in held_out_split.read_corpus(corpus_bytes)
        if held_out_split.has_title(row)
    }
    untitled = sum(pair not in titles for pair in rest)
    if untitled:
        raise ReviewError(f"held-out records without a title in the corpus: {untitled}")
    rows = [(n, *pair, titles[pair], "") for n, pair in enumerate(rest, start=1)]
    data = held_out_split.csv_bytes(held_out_split.SHEET_COLUMNS, rows)
    counts = {
        "inputs": {
            "corpus_sha256": held_out_split.sha256(corpus_bytes),
            "split_sha256": split_sha256,
        },
        "rows": len(rows),
        "sheet_sha256": held_out_split.sha256(data),
    }
    return {SHEET_FILE: data}, counts


def topics_of(cell, topics):
    """Return the topics of one cell in the order of `topics`, or None if it is bad.

    A cell holds topic ids with ; between them, or the word none, which gives an
    empty list. Spaces around an id, its case and a last ; do not count.
    """
    words = [word.strip().lower() for word in cell.split(";") if word.strip()]
    if words == [NONE_WORD]:
        return []
    if not words or len(set(words)) != len(words) or not set(words) <= set(topics):
        return None
    return [topic for topic in topics if topic in words]


def read_answers(path, name, topics):
    """Return ({(client, id): (topics, line)}, sha256) of one file of answers.

    The file is a filled sheet or the settled answers. `line` is the line of the
    file on which the record ends; the header is line 1.
    Only client, id and labels are read. Text past the header, or under a column
    that the sheets do not have, is refused: it may be a part of the answer. Blank
    cells there are no fault. A byte that is not UTF-8 is no fault in a title, and
    in an id it makes a pair that the split does not have.
    """
    data = read_bytes(path, name)
    text = data.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text, newline=""))
    answers = {}
    try:
        header = next(reader, [])
        if not set(ANSWER_COLUMNS) <= set(header):
            raise ReviewError(f"{name}: needs the columns {', '.join(ANSWER_COLUMNS)}")
        # A known name counts once, at its first place. Any other place is surplus.
        columns = held_out_split.SHEET_COLUMNS
        place = {key: header.index(key) for key in columns if key in header}
        known = set(place.values())
        for row in reader:
            where = f"{name} line {reader.line_num}"
            if any(cell.strip() for n, cell in enumerate(row) if n not in known):
                raise ReviewError(f"{where}: text outside the columns of the sheet")
            cells = row + [""] * (len(header) - len(row))
            client, record_id, cell = (cells[place[key]] for key in ANSWER_COLUMNS)
            if not client and not record_id and not cell:
                if any(part.strip() for part in row):
                    raise ReviewError(f"{where}: text on a line without a record")
                continue
            if (client, record_id) in answers:
                raise ReviewError(f"{where}: a repeated record")
            if not cell.strip():
                raise ReviewError(f"{where}: no answer yet")
            found = topics_of(cell, topics)
            if found is None:
                raise ReviewError(f"{where}: the answer is not topic ids or none")
            answers[(client, record_id)] = (found, reader.line_num)
    except csv.Error:
        raise ReviewError(f"{name} line {reader.line_num}: not valid CSV") from None
    return answers, held_out_split.sha256(data)


def is_utc(text):
    """Return True for a time such as 2026-12-24T09:00:00Z."""
    try:
        return datetime.strptime(text, UTC_FORMAT).strftime(UTC_FORMAT) == text
    except ValueError:
        return False


def read_sheet(sheet, name, wanted, topics):
    """Return ({pair: (topics, time, place)}, sha256) of one filled sheet.

    It must have every wanted pair and no other. `sheet` is the sheet's path and the
    time of its review. A place is the sheet's name and the record's line in it.
    """
    path, time = sheet
    if not is_utc(time):
        raise ReviewError(f"{name}: the time must look like 2026-12-24T09:00:00Z")
    answers, digest = read_answers(path, name, topics)
    missing, extra = len(wanted - set(answers)), len(set(answers) - wanted)
    if missing or extra:
        raise ReviewError(f"{name}: {missing} missing, {extra} not asked for")
    rows = {pair: (found, time, (name, n)) for pair, (found, n) in answers.items()}
    return rows, digest


def in_words(places):
    """Return how many places there are, and where: 2 (the first sheet line 4, 9)."""
    lines = {}
    for name, number in sorted(places):
        lines.setdefault(name, []).append(str(number))
    where = "; ".join(f"{name} line {', '.join(n)}" for name, n in lines.items())
    return f"{len(places)} ({where})"


def lead_labels(split, labels, taxonomy, first, second, settled, labels_before):
    """Return (files, counts): one row for each of the 100 held-out records.

    `first` and `second` are each a filled sheet's path and the time of its review.
    `labels_before` is the labels file as it was before anything was settled.
    """
    topics, taxonomy_sha256 = check_labels.read_taxonomy(taxonomy)
    sides, split_sha256 = read_sides(split)
    on_file, labels_sha256 = check_labels.read_label_rows(labels, "the labels", topics)
    check_labels.same_ids(on_file, sides, ("the labels", "the split"))
    name = "the earlier labels"
    before, before_sha256 = check_labels.read_label_rows(labels_before, name, topics)
    check_labels.same_ids(before, sides, (name, "the split"))
    asked, rest = held_out_pairs(sides, asked=True), held_out_pairs(sides, asked=False)
    blind, first_sha256 = read_sheet(first, "the first sheet", asked, topics)
    others, second_sha256 = read_sheet(second, "the second sheet", rest, topics)
    blind |= others
    decided, settled_sha256 = read_answers(settled, "the settled answers", topics)
    strange = len(set(decided) - set(blind))
    if strange:
        raise ReviewError(f"the settled answers: {strange} not held out")
    lines, needless, unsettled, stale = [], [], [], 0
    for pair in sorted(blind):
        client, record_id = pair
        answer, time, place = blind[pair]
        final = on_file[record_id][2]
        differed = set(answer) != before[record_id][2]
        if pair in decided:
            found, number = decided[pair]
            if not differed:
                needless.append(("the settled answers", number))
            stale += set(found) != final
        elif differed or set(answer) != final:
            unsettled.append(place)
        row = {
            "client": client,
            "id": record_id,
            "blind_labels": answer,
            "settled_labels": [topic for topic in topics if topic in final],
            "differed": differed,
            "reviewed_at": time,
        }
        lines.append(check_labels.json_line(row))
    if needless:
        where = in_words(needless)
        raise ReviewError(f"settled rows for answers that did not differ: {where}")
    if stale:
        raise ReviewError(f"settled answers that are not in the labels file: {stale}")
    if unsettled:
        where = in_words(unsettled)
        raise ReviewError(f"answers that differ and are not settled: {where}")
    data = "".join(lines).encode("ascii")
    counts = {
        "inputs": {
            "split_sha256": split_sha256,
            "labels_sha256": labels_sha256,
            "labels_before_sha256": before_sha256,
            "taxonomy_sha256": taxonomy_sha256,
            "first_sheet_sha256": first_sha256,
            "second_sheet_sha256": second_sha256,
            "settled_sha256": settled_sha256,
        },
        "records": len(lines),
        "first_sheet": len(asked),
        "second_sheet": len(rest),
        "settled": len(decided),
        "lead_labels_sha256": held_out_split.sha256(data),
    }
    return {LEAD_FILE: data}, counts
