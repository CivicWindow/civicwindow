"""Draw the held-out split of the 300 labelled records.

This module has no command line: the `split` command of join_items.py calls it.
draw_split works on the bytes of the corpus file, so a test can run the draw on
records in memory, and write_split writes the files. All sorting is Python string
order, as in select_sample.py.

The draw:
  1. Leave out the records without a title (the title is not a string, or
     title.strip() is empty: the test that join_items.py uses), then choose 300
     with select_sample(rows, 300, 115).
  2. Simplify each title: NFKC, lower case, each run of digits one "0", each
     character that is not a letter or a digit a space, then single spaces.
     Records with the same result form one group. A record whose result is
     empty is a group of its own.
  3. Each client's share of the 100 is quotas(counts, 100) from select_sample.py,
     where counts is the number of records each client has among the 300.
  4. Sort the groups by their smallest (client, id) pair. Shuffle the list once
     with random.Random(1157).
  5. Go through the list once. Take a whole group if each of its clients still
     has room for all of that client's records in it. Otherwise skip the group.
  6. Stop at 100. If the list ends before 100, raise an error that gives the
     number taken for each client, and write nothing.
  7. Draw 30 of the 100 with random.Random(1156).sample, from the 100
     (client, id) pairs in sorted order. They are the records of the second
     review.

random.Random(seed).shuffle and .sample are fixed only within one Python
version, so the header records sys.version. No message holds a title or an id, and
a fault in a corpus line gives its number.

Titles with the same non-empty form after step 2 stay on one side. Titles that
say the same thing in other words are not found.
"""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import io
import json
import random
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

SELECTION_SIZE = 300
SELECTION_SEED = 115
HELD_OUT_SIZE = 100
GROUP_SEED = 1157
SECOND_REVIEW_SIZE = 30
SECOND_REVIEW_SEED = 1156
SPLIT_FILE = "split_300.csv"
HEADER_FILE = "split_header.json"
SHEET_FILE = "second_review_sheet.csv"
OUTPUT_FILES = (SPLIT_FILE, HEADER_FILE, SHEET_FILE)
CORPUS_FIELDS = ("id", "client", "title")
SELECTION_COLUMNS = ("client", "id")
SPLIT_COLUMNS = ("client", "id", "split", "second_review")
SHEET_COLUMNS = ("number", "client", "id", "title", "labels")
DIGITS = re.compile(r"\d+")
METHOD = (
    "Records without a title are left out. 300 are chosen with select_sample.py "
    "(seed 115). A title is simplified (NFKC, lower case, each run of digits one "
    "0, each other character that is not a letter or a digit a space), and "
    "records with the same result form one group. Each client's share of the "
    "100 is the integer largest remainder of its records among the 300. The "
    "groups, sorted by their smallest (client, id) pair, are shuffled once with "
    "seed 1157 and taken whole, in that order, while each client still has room "
    "for all of its records in the group. The 30 records of the second review "
    "are drawn from the 100 with seed 1156, from the (client, id) pairs in "
    "sorted order."
)


def _load(name, relative):
    """Load the file ml/<relative> once, from its path, under `name`."""
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parents[1] / relative
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


select_sample = _load("ml.corpus.select_sample", "corpus/select_sample.py")
atomic_write = _load("ml.labelling._atomic_write", "labelling/_atomic_write.py")


class SplitError(Exception):
    """A refused input, or a draw that cannot be made. The command exits 2."""

    exit_code = 2


class NoHardLinkError(SplitError):
    """The out folder's file system cannot make hard links. The command exits 1."""

    exit_code = 1


def is_id(value):
    """Return True for a non-empty string id with no line break."""
    return (
        isinstance(value, str)
        and bool(value)
        and not any(mark in value for mark in "\r\n")
    )


def read_corpus(data):
    """Return the corpus rows from the bytes of corpus.jsonl.

    No message holds an id or a title; a bad line is named by its number.
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise SplitError("the corpus file is not UTF-8") from None
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    rows, seen = [], set()
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise SplitError(f"corpus line {number}: not valid JSON") from None
        if not isinstance(row, dict) or any(key not in row for key in CORPUS_FIELDS):
            raise SplitError(f"corpus line {number}: needs id, client and title")
        if not is_id(row["id"]) or not is_id(row["client"]):
            raise SplitError(f"corpus line {number}: bad id or client")
        if row["id"] in seen:
            raise SplitError(f"corpus line {number}: a repeated id")
        seen.add(row["id"])
        rows.append(row)
    return rows


def has_title(row):
    """Return True if the row's title is a string that is not blank."""
    title = row["title"]
    return isinstance(title, str) and bool(title.strip())


def simplify(title):
    """Return the simplified form of a title.

    Equal forms make one group, an empty form excepted.
    """
    text = unicodedata.normalize("NFKC", title).lower()
    text = DIGITS.sub("0", text)
    text = "".join(char if char.isalnum() else " " for char in text)
    return " ".join(text.split())


def csv_bytes(columns, rows):
    """Return a CSV file's bytes: UTF-8, a header line, and LF line ends."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def sha256(data):
    """Return the sha256 of bytes, as hex."""
    return hashlib.sha256(data).hexdigest()


def select_300(titled):
    """Return the 300 (client, id) pairs that select_sample.py chooses."""
    try:
        return select_sample.select_sample(titled, SELECTION_SIZE, SELECTION_SEED)
    except select_sample.DuplicateIdError:
        raise SplitError("the corpus holds a repeated id") from None
    except ValueError:
        raise SplitError("the 300 cannot be chosen") from None


def group_records(pairs, titles):
    """Return the groups: lists of the (client, id) pairs with one simplified title.

    `titles` maps each pair to its title. A record whose simplified title is empty
    is a group of its own.
    """
    by_title, groups = {}, []
    for pair in pairs:
        simple = simplify(titles[pair])
        if not simple:
            groups.append([pair])
        elif simple in by_title:
            by_title[simple].append(pair)
        else:
            by_title[simple] = group = [pair]
            groups.append(group)
    return groups


def shares(pairs):
    """Return each client's share of the 100, from its count among the 300."""
    counts = Counter(client for client, _ in pairs)
    return select_sample.quotas(dict(counts), HELD_OUT_SIZE)


def take_groups(groups, quota):
    """Return the pairs of the groups taken, going through `groups` once in order.

    `quota` maps each client to how many of its records may be taken. A group is
    taken whole if each of its clients has room for all of that client's records
    in it, and skipped otherwise. The pass stops when no room is left.
    """
    room = dict(quota)
    taken = []
    for group in groups:
        need = Counter(client for client, _ in group)
        if all(count <= room.get(client, 0) for client, count in need.items()):
            for client, count in need.items():
                room[client] -= count
            taken.extend(group)
        if not any(room.values()):
            break
    return taken


def shortfall_message(held, quota):
    """Return the message for a draw that stopped short: counts only, no ids."""
    taken = Counter(client for client, _ in held)
    parts = []
    for client, share in sorted(quota.items()):
        parts.append(f"{client} {taken[client]} of {share}")
    start = f"only {len(held)} of {HELD_OUT_SIZE} could be held out; per client: "
    return start + ", ".join(parts)


def draw_split(corpus_bytes):
    """Return (files, counts) for the bytes of a corpus file; raise SplitError.

    `files` maps each of OUTPUT_FILES to its bytes. `counts` holds numbers and
    client names only, for the command to print. Nothing is written here.
    """
    rows = read_corpus(corpus_bytes)
    titled = [row for row in rows if has_title(row)]
    if len(titled) < SELECTION_SIZE:
        message = f"only {len(titled)} records have a title; {SELECTION_SIZE} needed"
        raise SplitError(message)
    pairs = select_300(titled)
    titles = {(row["client"], row["id"]): row["title"] for row in titled}
    groups = group_records(pairs, titles)
    groups.sort(key=min)
    random.Random(GROUP_SEED).shuffle(groups)
    quota = shares(pairs)
    held = take_groups(groups, quota)
    if len(held) < HELD_OUT_SIZE:
        raise SplitError(shortfall_message(held, quota))
    held_set = set(held)
    drawn = random.Random(SECOND_REVIEW_SEED).sample(sorted(held), SECOND_REVIEW_SIZE)
    second = set(drawn)
    split_rows = []
    for pair in pairs:
        side = "held_out" if pair in held_set else "train"
        review = "yes" if pair in second else "no"
        split_rows.append((*pair, side, review))
    sheet_rows = []
    for number, pair in enumerate(sorted(second), start=1):
        sheet_rows.append((number, *pair, titles[pair], ""))
    split_bytes = csv_bytes(SPLIT_COLUMNS, split_rows)
    selection_bytes = csv_bytes(SELECTION_COLUMNS, pairs)
    several = sum(1 for group in groups if len(group) > 1)
    header = {
        "method": METHOD,
        "seeds": {
            "selection": SELECTION_SEED,
            "groups": GROUP_SEED,
            "second_review": SECOND_REVIEW_SEED,
        },
        "python_version": sys.version,
        "corpus_sha256": sha256(corpus_bytes),
        "selection_sha256": sha256(selection_bytes),
        "split_sha256": sha256(split_bytes),
        "groups_with_several_records": several,
    }
    header_text = json.dumps(header, indent=2, sort_keys=True) + "\n"
    files = {
        SPLIT_FILE: split_bytes,
        HEADER_FILE: header_text.encode("utf-8"),
        SHEET_FILE: csv_bytes(SHEET_COLUMNS, sheet_rows),
    }
    by_client = Counter(client for client, _ in held)
    counts = {
        "selected": len(pairs),
        "held_out": len(held),
        "second_review": len(second),
        "groups_with_several_records": several,
        "held_out_by_client": dict(sorted(by_client.items())),
    }
    return files, counts


def write_split(out, files):
    """Write the files into `out`: all or none, never over a file.

    The write goes through ml/labelling/_atomic_write.py. A file system that cannot
    make hard links exits 1, with nothing written.
    """
    try:
        atomic_write.write_all(out, files)
    except atomic_write.LinkUnsupportedError as err:
        raise NoHardLinkError(f"cannot write the outputs: {err}") from None
    except OSError as err:
        raise SplitError(f"cannot write the outputs: {type(err).__name__}") from None
