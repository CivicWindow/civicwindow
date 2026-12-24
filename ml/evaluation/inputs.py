"""Readers of the files a round reads.

The split, the label file, the record texts, the owner's file, the settled file and a
list of validation records. A file the round pins is hashed and parsed from the same
bytes. A message names a file's kind and a line number, never an id or a title.
Standard library only.
"""

import csv
import io
import json
import tomllib
from collections.abc import Sequence
from pathlib import Path

from ml.evaluation.checks import CheckError
from ml.evaluation.provenance import sha256_bytes

SPLIT_COLUMNS = ("client", "id", "split", "second_review")
SIDES = ("train", "held_out")
LIST_COLUMNS = ("client", "id")
SETTLED_COLUMNS = ("client", "id", "labels")
DECISIONS = ("confirm", "correct", "none_fits")
# The sha256 of ml/taxonomy/civic-topics-v1.md with LF line ends, the one value that
# ml/labelling/build_rows.py takes. A test holds the two equal.
TAXONOMY_V1_SHA256 = "eea461d0a4f220a3dcdd2935bc12edcbd9cc4557e16c790383b82a25dde5806a"


def read_bytes(path: str | Path, what: str) -> bytes:
    """Return a file's bytes; refuse a file that cannot be read."""
    try:
        return Path(path).read_bytes()
    except OSError as error:
        kind = type(error).__name__
        raise CheckError("H-2", f"cannot read the {what} file: {kind}") from None


def pinned_bytes(path: str | Path, expected_sha256: str, what: str) -> bytes:
    """Return a file's bytes only if their sha256 is the one the round file pins."""
    data = read_bytes(path, what)
    if sha256_bytes(data) != expected_sha256:
        raise CheckError("H-2", f"the {what} file is not the one the round file pins")
    return data


def _text(data: bytes, what: str) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CheckError("H-2", f"the {what} file is not UTF-8") from None


def _json_lines(data: bytes, what: str) -> list[tuple[int, dict]]:
    text = _text(data, what).replace("\r\n", "\n").replace("\r", "\n")
    rows = []
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise CheckError("H-2", f"{what} line {number}: not valid JSON") from None
        if not isinstance(row, dict):
            raise CheckError("H-2", f"{what} line {number}: not an object")
        rows.append((number, row))
    return rows


def _csv_rows(data: bytes, columns: tuple, what: str) -> list[tuple[int, dict]]:
    reader = csv.reader(io.StringIO(_text(data, what), newline=""))
    if tuple(next(reader, ())) != columns:
        wanted = ",".join(columns)
        raise CheckError("H-2", f"the {what} file's columns are not {wanted}")
    rows = []
    for row in reader:
        if not row:
            continue
        if len(row) != len(columns):
            raise CheckError("H-2", f"{what} line {reader.line_num}: wrong field count")
        rows.append((reader.line_num, dict(zip(columns, row, strict=True))))
    return rows


def _pair(row: dict, number: int, what: str) -> tuple[str, str]:
    pair = (row.get("client"), row.get("id"))
    if not all(isinstance(part, str) and part for part in pair):
        raise CheckError("H-2", f"{what} line {number}: no client or no id")
    return pair


def read_split(data: bytes) -> dict[tuple[str, str], str]:
    """Return ``{(client, id): side}`` from the bytes of ``split_300.csv``."""
    sides = {}
    for number, row in _csv_rows(data, SPLIT_COLUMNS, "split"):
        pair = _pair(row, number, "split")
        if pair in sides:
            raise CheckError("H-2", f"split line {number}: a record listed twice")
        if row["split"] not in SIDES:
            raise CheckError("H-2", f"split line {number}: unknown side")
        sides[pair] = row["split"]
    return sides


def check_labels_header(data: bytes, labels_sha256: str) -> None:
    """Refuse labels whose header does not name topic list version 1 (H-2).

    The header is the label file's ``labels_300_header.json``. It names the topic list
    and the label file, each by its sha256. No label row is read for the version.
    """
    try:
        header = json.loads(_text(data, "labels header"))
    except json.JSONDecodeError:
        raise CheckError("H-2", "the labels header is not JSON") from None
    if not isinstance(header, dict):
        raise CheckError("H-2", "the labels header is not an object")
    if header.get("taxonomy_sha256") != TAXONOMY_V1_SHA256:
        raise CheckError("H-2", "the labels header does not name topic list version 1")
    if header.get("labels_sha256") != labels_sha256:
        raise CheckError("H-2", "the labels header is for another label file")


def read_labels(data: bytes, topics: Sequence[str]) -> dict:
    """Return ``{(client, id): topic set}`` from the bytes of ``labels_300.jsonl``."""
    known = set(topics)
    labels = {}
    for number, row in _json_lines(data, "labels"):
        where = f"labels line {number}"
        pair = _pair(row, number, "labels")
        if pair in labels:
            raise CheckError("H-2", f"{where}: a record listed twice")
        if row.get("label_source") != "reviewed":
            raise CheckError("H-2", f"{where}: label_source is not reviewed")
        decision = row.get("decision")
        if decision not in DECISIONS:
            raise CheckError("H-2", f"{where}: unknown decision")
        names = row.get("labels")
        if not isinstance(names, list) or not all(isinstance(x, str) for x in names):
            raise CheckError("H-2", f"{where}: labels is not a list of names")
        if bool(names) == (decision == "none_fits"):
            raise CheckError("H-2", f"{where}: the labels and the decision disagree")
        if len(set(names)) != len(names) or not set(names) <= known:
            raise CheckError("H-2", f"{where}: a repeated or unlisted topic")
        labels[pair] = frozenset(names)
    return labels


def read_titles(data: bytes) -> dict[tuple[str, str], str]:
    """Return ``{(client, id): title}`` for each corpus record that has a title."""
    titles = {}
    seen = set()
    for number, row in _json_lines(data, "corpus"):
        pair = _pair(row, number, "corpus")
        if pair in seen:
            raise CheckError("H-2", f"corpus line {number}: a record listed twice")
        seen.add(pair)
        title = row.get("title")
        if isinstance(title, str) and title.strip():
            titles[pair] = title
    return titles


def read_owner_rows(data: bytes) -> list[dict]:
    """Return the rows of the owner's file, read as JSON Lines."""
    return [row for _, row in _json_lines(data, "owner's")]


def read_settled(data: bytes) -> list[tuple[str, str]]:
    """Return the pairs of the settled file, one for each row that isn't blank.

    As ``lead-labels`` reads the same file: the columns ``client``, ``id`` and
    ``labels`` must be there, a row with all three empty is skipped, and a byte that
    is not UTF-8 is no fault, since it may stand in a column that isn't read.
    """
    text = data.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text, newline=""))
    header = next(reader, [])
    if not set(SETTLED_COLUMNS) <= set(header):
        wanted = ",".join(SETTLED_COLUMNS)
        raise CheckError("H-2", f"the settled file lacks a column of {wanted}")
    pairs = []
    # The first column of a name counts, as in lead-labels
    places = {name: header.index(name) for name in SETTLED_COLUMNS}
    for cells in reader:
        row = {n: cells[p] if p < len(cells) else "" for n, p in places.items()}
        if not any(row.values()):
            continue
        pair = _pair(row, reader.line_num, "settled")
        if pair in pairs:
            where = f"settled line {reader.line_num}"
            raise CheckError("H-2", f"{where}: a record listed twice")
        pairs.append(pair)
    return pairs


def read_record_list(data: bytes) -> list[tuple[str, str]]:
    """Return the pairs of a ``client,id`` list, the form of ``selection.csv``."""
    pairs = []
    for number, row in _csv_rows(data, LIST_COLUMNS, "validation"):
        pair = _pair(row, number, "validation")
        if pair in pairs:
            raise CheckError("H-2", f"validation line {number}: a record listed twice")
        pairs.append(pair)
    return pairs


def read_score(data: bytes) -> dict:
    """Return what a round is held to from the bytes of a run's ``score.json``."""
    try:
        score = json.loads(_text(data, "score"))
        return {
            "seed": score["seeds"]["seed"],
            "threads": score["seeds"]["threads"],
            "config_sha256": score["config_sha256"],
            "eval_ids": sorted(score["eval_ids"]),
            "files": dict(score["checkpoint_files"]),
        }
    except (ValueError, KeyError, TypeError) as error:
        kind = type(error).__name__
        raise CheckError("H-2", f"cannot use the score file: {kind}") from None


def read_training_settings(data: bytes) -> dict:
    """Return the settings of a training run that a round has to share."""
    try:
        train = tomllib.loads(_text(data, "training settings"))["train"]
        return {
            "max_length": train["max_length"],
            "batch_size": train["batch_size"],
            "precision": "fp16" if train.get("fp16") else "fp32",
        }
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        kind = type(error).__name__
        raise CheckError("H-9", f"cannot use the training settings: {kind}") from None
