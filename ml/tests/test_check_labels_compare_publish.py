"""Tests for check_labels.py compare and publish.

Synthetic fixtures only: every record is made up, and every title is a marker. A
title planted in an input must reach no message and no output file. The paths
have the form that a real run uses: --labels is a full path, every other path is
relative to ml/ (the tests change into a temporary folder). No test connects a
socket.
"""

from __future__ import annotations

import ast
import csv
import errno
import hashlib
import json
import os
import random
import re
import socket
from collections import Counter
from pathlib import Path

import pytest

from ml.labelling import check_labels

TOPICS = ("housing", "zoning", "transportation", "health")
NONE_CODES = ("no_v0_topic", "title_unclear")
MODELS = ("ai-review-1", "ai-review-2")
SECOND_REVIEWER = "ai-review-data-lead"
PERSON = "person-review-project-owner"
MARK = "zzmark"
PLANTED = "zzmark planted title"
TAXONOMY = (
    "# Civic topics\n\n"
    "| Version | v1 | Proposed |\n\n"
    "| Topic | Meaning |\n"
    "|---|---|\n"
    "| `housing` | homes |\n"
    "| `zoning` | land use |\n"
    "| `transportation` | roads |\n"
    "| `health` | care |\n"
)
SPLIT_HEADER = ["client", "id", "split", "second_review"]
LABELS = "labels_300.jsonl"
SECOND = "second_labels_300.jsonl"
SPLIT = "split_300.csv"
TAXONOMY_FILE = "civic-topics-v1.md"
PERSON_REVIEW = "lead_labels_100.jsonl"
COMPARE_OUT = "checkpoints/labels/label_comparison.jsonl"
PUBLISH_OUT = "datasets/topic_labels/civic_topics_300_v0.jsonl"
NETWORK_MODULES = {"socket", "http", "urllib", "requests", "httpx"}
ID_IN_TEXT = re.compile(r"synth_[a-z]-\d")


class NetworkBlockedError(AssertionError):
    """A test tried to open a network connection."""


def _refuse(*args, **kwargs):
    """Raise NetworkBlockedError instead of connecting."""
    raise NetworkBlockedError("a test must not connect a socket")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Refuse every socket connection during a test."""
    monkeypatch.setattr(socket.socket, "connect", _refuse)


@pytest.fixture(autouse=True)
def in_tmp(tmp_path, monkeypatch):
    """Run each test in its own folder, so relative paths land there."""
    monkeypatch.chdir(tmp_path)


# ------------------------------------------------------------- the records


def make_pairs():
    """Return 300 made-up (client, id) pairs, sorted: 150, 100 and 50 by client."""
    pairs = []
    for client, count in (("synth_a", 150), ("synth_b", 100), ("synth_c", 50)):
        pairs.extend((client, f"{client}-{n}") for n in range(count))
    return sorted(pairs)


def label_set(index):
    """Return the sorted labels of the record at `index`; some have none."""
    topics = {TOPICS[index % 3]}
    if index % 7 == 0:
        topics.add(TOPICS[(index + 1) % 3])
    if index % 13 == 1:
        topics.add("health")
    if index % 11 == 0:
        topics = set()
    return sorted(topics)


def first_rows(pairs):
    """Return rows as in labels_300.jsonl, plus a planted title."""
    rows = []
    for index, (client, record_id) in enumerate(pairs):
        labels = label_set(index)
        rows.append(
            {
                "id": record_id,
                "client": client,
                "labels": labels,
                "label_source": "reviewed",
                "decision": "confirm" if labels else "none_fits",
                "reason_code": None if labels else "no_v0_topic",
                "title": PLANTED,
            }
        )
    return rows


def second_rows(pairs):
    """Return rows as in a second file: id, client, labels, none_code, a title."""
    rows = []
    for index, (client, record_id) in enumerate(pairs):
        labels = label_set(index)
        code = None if labels else NONE_CODES[index % 2]
        rows.append(
            {
                "id": record_id,
                "client": client,
                "labels": labels,
                "none_code": code,
                "title": PLANTED,
            }
        )
    return rows


def split_rows(pairs):
    """Return the split rows: 100 held out, 30 of them for the second review."""
    rows = []
    for index, (client, record_id) in enumerate(pairs):
        held = index < 100
        asked = held and index % 10 in (0, 4, 8)
        side = "held_out" if held else "train"
        rows.append([client, record_id, side, "yes" if asked else "no"])
    return rows


def write_jsonl(path, rows):
    """Write `rows` as JSON lines; a row that is a string is written as it is."""
    lines = [row if isinstance(row, str) else json.dumps(row) for row in rows]
    Path(path).write_bytes("".join(line + "\n" for line in lines).encode("utf-8"))


def write_split(path, rows, header=None):
    """Write the split CSV with LF line ends."""
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(SPLIT_HEADER if header is None else header)
        writer.writerows(rows)


def make_inputs(first=None, second=None, split=None, taxonomy=TAXONOMY):
    """Write the four inputs in the current folder; defaults are the full set."""
    pairs = make_pairs()
    write_jsonl(LABELS, first_rows(pairs) if first is None else first)
    write_jsonl(SECOND, second_rows(pairs) if second is None else second)
    write_split(SPLIT, split_rows(pairs) if split is None else split)
    Path(TAXONOMY_FILE).write_text(taxonomy, encoding="utf-8", newline="")


def sha256_of(path):
    """Return the sha256 of a file's bytes."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_jsonl(path):
    """Return the rows of a JSONL file."""
    text = Path(path).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def full_labels():
    """Return the full path of the labels file, the one path given in full."""
    return str(Path(LABELS).resolve())


def run_compare(out=COMPARE_OUT, second=SECOND, taxonomy=TAXONOMY_FILE, split=None):
    """Run compare with paths as in a real run; return the exit code."""
    argv = ["compare", "--labels", full_labels(), "--second", second]
    argv += ["--taxonomy", taxonomy, "--out", out]
    return check_labels.main(argv if split is None else [*argv, "--split", split])


def publish_argv(
    models=MODELS, second_reviewer=SECOND_REVIEWER, out=PUBLISH_OUT, person=None
):
    """Return the publish arguments: --model once for each model."""
    argv = ["publish", "--labels", full_labels(), "--split", SPLIT]
    argv += ["--taxonomy", TAXONOMY_FILE]
    for model in models:
        argv += ["--model", model]
    if second_reviewer is not None:
        argv += ["--second-reviewer", second_reviewer]
    if person is not None:
        argv += ["--person-review", person]
    return [*argv, "--out", out]


def run_publish(**kwargs):
    """Run publish with paths as in a real run; return the exit code."""
    return check_labels.main(publish_argv(**kwargs))


def refused(capsys, code, expected=2):
    """Check an exit code, one stderr line, no stdout, no id or title, no folder."""
    shown = capsys.readouterr()
    assert code == expected
    assert shown.out == ""
    assert shown.err.startswith("check_labels: ")
    assert len(shown.err.strip().splitlines()) == 1
    assert MARK not in shown.err.lower()
    assert not ID_IN_TEXT.search(shown.err)
    assert not Path("checkpoints").exists()
    assert not Path("datasets").exists()
    return shown.err


def empty_row(rows):
    """Return the first row that has no labels."""
    return next(row for row in rows if row["labels"] == [])


def toggle(row, topic):
    """Add `topic` to a second-file row, or remove it; keep none_code right."""
    labels = set(row["labels"]) ^ {topic}
    row["labels"] = sorted(labels)
    row["none_code"] = None if labels else "title_unclear"


# ---------------------------------------------------------------- compare


def test_compare_ignores_label_order_and_two_empty_sets_are_the_same(capsys):
    """Check that order of labels and rows is ignored and the counts fit the rows."""
    pairs = make_pairs()
    second = [dict(row, labels=row["labels"][::-1]) for row in second_rows(pairs)]
    random.Random(5).shuffle(second)
    make_inputs(second=second)
    assert run_compare() == 0
    rows = read_jsonl(COMPARE_OUT)
    assert len(rows) == 300
    assert [(row["client"], row["id"]) for row in rows] == pairs
    assert all(list(row) == ["id", "client", "first", "second", "same"] for row in rows)
    assert all(row["same"] is True and row["first"] == row["second"] for row in rows)
    assert any(row["first"] == [] and row["second"] == [] for row in rows)
    summary = json.loads(capsys.readouterr().out)
    assert (summary["rows"], summary["same"], summary["different"]) == (300, 300, 0)
    zero = {"first": 0, "second": 0}
    assert summary["only_one_side"] == {topic: zero for topic in TOPICS}
    assert summary["inputs"] == {
        "labels_sha256": sha256_of(LABELS),
        "second_labels_sha256": sha256_of(SECOND),
        "taxonomy_sha256": sha256_of(TAXONOMY_FILE),
    }
    assert summary["comparison_sha256"] == sha256_of(COMPARE_OUT)


def test_compare_counts_how_often_only_one_side_gave_a_topic(capsys):
    """Check the printed counts against counts made from the label sets."""
    pairs = make_pairs()
    first = first_rows(pairs)
    second = second_rows(pairs)
    for index, topic in ((1, "zoning"), (2, "housing"), (5, "zoning"), (40, "housing")):
        toggle(second[index], topic)
    toggle(second[0], "transportation")
    make_inputs(first=first, second=second)
    assert run_compare() == 0
    summary = json.loads(capsys.readouterr().out)
    expected = {topic: {"first": 0, "second": 0} for topic in TOPICS}
    different = 0
    for mine, theirs in zip(first, second, strict=True):
        left, right = set(mine["labels"]), set(theirs["labels"])
        different += left != right
        for topic in left - right:
            expected[topic]["first"] += 1
        for topic in right - left:
            expected[topic]["second"] += 1
    assert different == 5
    assert summary["different"] == different
    assert summary["same"] == 300 - different
    assert summary["only_one_side"] == expected
    rows = read_jsonl(COMPARE_OUT)
    assert sum(1 for row in rows if not row["same"]) == different
    assert all(row["same"] == (row["first"] == row["second"]) for row in rows)


def test_compare_does_not_compare_none_codes(capsys):
    """Check that a different none_code on an empty row does not make it differ."""
    pairs = make_pairs()
    second = second_rows(pairs)
    empty = empty_row(second)
    empty["none_code"] = next(code for code in NONE_CODES if code != empty["none_code"])
    make_inputs(second=second)
    assert run_compare() == 0
    assert json.loads(capsys.readouterr().out)["different"] == 0


def test_compare_takes_two_files_in_the_form_of_a_review(capsys):
    """Check that a first file with a right none_code on each row is compared."""
    pairs = make_pairs()
    make_inputs(first=second_rows(pairs))
    assert run_compare() == 0
    assert json.loads(capsys.readouterr().out)["different"] == 0


def asked_rows(rows):
    """Return the rows of the 30 second-review records."""
    asked = {row[1] for row in split_rows(make_pairs()) if row[3] == "yes"}
    return [row for row in rows if row["id"] in asked]


def test_compare_with_a_split_takes_only_the_second_review_records(capsys):
    """Check that 300 labels and a review of the 30 are compared on the 30."""
    review = asked_rows(second_rows(make_pairs()))
    toggle(review[3], "zoning")
    make_inputs(second=review)
    assert run_compare(split=SPLIT) == 0
    rows = read_jsonl(COMPARE_OUT)
    assert [row["id"] for row in rows] == [row["id"] for row in review]
    shown = capsys.readouterr().out
    assert not ID_IN_TEXT.search(shown)
    summary = json.loads(shown)
    assert (summary["rows"], summary["different"]) == (30, 1)
    assert summary["inputs"]["split_sha256"] == sha256_of(SPLIT)


def test_compare_counts_the_topics_that_both_sides_gave(capsys):
    """Check labels_shared and labels_total on five made-up records."""
    cases = [
        (["housing", "zoning"], ["housing"]),
        (["health"], ["health"]),
        ([], []),
        ([], ["zoning"]),
        (["housing"], ["zoning"]),
    ]
    first, second = [], []
    for number, (mine, theirs) in enumerate(cases):
        row = {"id": f"synth_a-{number}", "client": "synth_a"}
        first.append(dict(row, labels=mine))
        code = None if theirs else "no_v0_topic"
        second.append(dict(row, labels=theirs, none_code=code))
    make_inputs(first=first, second=second)
    assert run_compare() == 0
    summary = json.loads(capsys.readouterr().out)
    assert (summary["labels_shared"], summary["labels_total"]) == (3, 7)


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        ("one-missing", "the id is not in the second labels"),
        ("one-not-asked", "the id is not in the labels"),
        ("all-300", "the id is not in the labels"),
    ],
)
def test_compare_with_a_split_refuses_other_records(capsys, change, fragment):
    """Check that a review of other records than the 30 is refused."""
    every = second_rows(make_pairs())
    review = asked_rows(every)
    if change == "one-missing":
        del review[5]
    elif change == "one-not-asked":
        review.append(every[1])
    else:
        review = every
    make_inputs(second=review)
    assert fragment in refused(capsys, run_compare(split=SPLIT))


def test_compare_refuses_a_split_that_publish_would_refuse(capsys):
    """Check that a split with 29 in the second review, or a row short, is refused."""
    split = split_rows(make_pairs())
    one_review_short(None, split)
    make_inputs(second=asked_rows(second_rows(make_pairs())), split=split)
    message = refused(capsys, run_compare(split=SPLIT))
    assert "the split has 29 second_review rows" in message
    split = split_rows(make_pairs())
    del split[150]
    write_split(SPLIT, split)
    message = refused(capsys, run_compare(split=SPLIT))
    assert "the id is not in the split" in message


def test_compare_writes_no_title_and_prints_no_id(capsys):
    """Check that a planted title is in no output file and no message."""
    make_inputs()
    assert run_compare() == 0
    shown = capsys.readouterr()
    assert MARK not in (shown.out + shown.err).lower()
    assert not ID_IN_TEXT.search(shown.out + shown.err)
    assert MARK not in Path(COMPARE_OUT).read_text(encoding="utf-8").lower()
    assert sorted(path.name for path in Path("checkpoints/labels").iterdir()) == [
        "label_comparison.jsonl"
    ]


def drop_second(first, second):
    """Remove a record from the second file."""
    del second[5]


def extra_second(first, second):
    """Add a record that the first file does not have."""
    row = {"id": "synth_z-1", "client": "synth_z", "labels": []}
    second.append(dict(row, none_code="title_unclear"))


def repeat_second(first, second):
    """Repeat a record in the second file."""
    second.append(dict(second[0]))


def repeat_first(first, second):
    """Repeat a record in the first file."""
    first.append(dict(first[0]))


def client_differs(first, second):
    """Give a record another client in the second file."""
    second[3]["client"] = "synth_other"


def label_outside(first, second):
    """Give a record in the second file a label that taxonomy v1 does not have."""
    second[2]["labels"] = ["sewage"]


def code_on_labels(first, second):
    """Set a none_code on a second-file row that has labels."""
    second[1]["none_code"] = "no_v0_topic"


def code_missing(first, second):
    """Leave out the none_code of a second-file row that has no labels."""
    empty_row(second)["none_code"] = None


def code_unknown(first, second):
    """Give an empty second-file row a code that is not one of the two."""
    empty_row(second)["none_code"] = "other"


def labels_not_a_list(first, second):
    """Make the labels of a second-file row a string."""
    second[0]["labels"] = "housing"


def repeated_label(first, second):
    """Repeat a label inside one record of the first file."""
    first[1]["labels"] = [TOPICS[1], TOPICS[1]]


def bad_json(first, second):
    """Add a line that is not JSON to the second file."""
    second.append("{not json")


def not_an_object(first, second):
    """Add a JSON line that is not an object to the first file."""
    first.append("[1, 2]")


def code_on_labels_first(first, second):
    """Set a none_code on a first-file row that has labels."""
    first[1]["none_code"] = "no_v0_topic"


def code_unknown_first(first, second):
    """Give an empty first-file row a code that is not one of the two."""
    empty_row(first)["none_code"] = "other"


COMPARE_FAULTS = {
    "id-missing-in-second": (drop_second, "the id is not in the second labels"),
    "id-extra-in-second": (extra_second, "the id is not in the labels"),
    "id-repeated-in-second": (repeat_second, "a repeated id"),
    "id-repeated-in-first": (repeat_first, "a repeated id"),
    "client-differs": (client_differs, "the client differs"),
    "label-outside-taxonomy": (label_outside, "a label outside the taxonomy"),
    "none-code-on-labels": (code_on_labels, "a none_code on a row with labels"),
    "none-code-missing": (code_missing, "no none_code on a row without labels"),
    "none-code-unknown": (code_unknown, "no none_code on a row without labels"),
    "labels-not-a-list": (labels_not_a_list, "a list of labels"),
    "label-repeated": (repeated_label, "a list of labels"),
    "bad-json": (bad_json, "not valid JSON"),
    "not-an-object": (not_an_object, "not an object"),
    "first-code-on-labels": (code_on_labels_first, "the labels line 2: a none_code"),
    "first-code-unknown": (code_unknown_first, "no none_code on a row without"),
}


@pytest.mark.parametrize("name", sorted(COMPARE_FAULTS))
def test_compare_refuses_each_fault_and_writes_nothing(capsys, name):
    """Check that each fault exits 2 with one line, no id, and no file written."""
    fault, fragment = COMPARE_FAULTS[name]
    pairs = make_pairs()
    first, second = first_rows(pairs), second_rows(pairs)
    fault(first, second)
    make_inputs(first=first, second=second)
    message = refused(capsys, run_compare())
    assert fragment in message


def test_compare_refuses_a_taxonomy_that_is_not_v1(capsys):
    """Check that a taxonomy of another version is refused."""
    make_inputs(taxonomy=TAXONOMY.replace("| v1 |", "| v2 |"))
    message = refused(capsys, run_compare())
    assert "the taxonomy is not version v1" in message


def test_compare_refuses_an_input_it_cannot_read(capsys):
    """Check that a missing second file exits 2 and names only the error type."""
    make_inputs()
    message = refused(capsys, run_compare(second="absent.jsonl"))
    assert "cannot read the second labels: FileNotFoundError" in message


def test_compare_refuses_two_files_with_no_row(capsys):
    """Check that two empty files are refused, not compared as equal."""
    make_inputs(first=[], second=[])
    message = refused(capsys, run_compare())
    assert "the labels hold no row" in message


def test_compare_never_writes_over_a_file(capsys):
    """Check that an existing out file is refused and keeps its bytes."""
    make_inputs()
    out = Path(COMPARE_OUT)
    out.parent.mkdir(parents=True)
    out.write_bytes(b"kept")
    code = run_compare()
    shown = capsys.readouterr()
    assert code == 2
    assert "cannot write the output: FileExistsError" in shown.err
    assert out.read_bytes() == b"kept"
    assert [path.name for path in out.parent.iterdir()] == [out.name]


def test_compare_without_hard_links_exits_1_and_leaves_nothing(capsys, monkeypatch):
    """Check that a file system without hard links exits 1 with nothing written."""

    def no_link(source, target):
        """Fail as a file system without hard links does."""
        raise OSError(errno.EPERM, "no hard links here")

    make_inputs()
    Path("checkpoints").mkdir()
    monkeypatch.setattr(os, "link", no_link)
    code = run_compare(out="checkpoints/label_comparison.jsonl")
    shown = capsys.readouterr()
    assert code == 1
    assert shown.out == ""
    assert "cannot make hard links" in shown.err
    assert list(Path("checkpoints").iterdir()) == []


# ---------------------------------------------------------------- publish


def test_publish_writes_the_five_keys_in_order_and_the_right_marks(capsys):
    """Check the five keys, their order, and the marks on the 30 and the 270."""
    make_inputs()
    assert run_publish() == 0
    raw = Path(PUBLISH_OUT).read_bytes()
    assert b"\r" not in raw
    assert raw.endswith(b"\n")
    text = raw.decode("utf-8")
    lines = text.splitlines()
    rows = [json.loads(line) for line in lines]
    pairs = make_pairs()
    assert [(row["client"], row["id"]) for row in rows] == pairs
    keys = ["id", "client", "labels", "split", "reviewed_by"]
    assert all(list(row) == keys for row in rows)
    compact = [json.dumps(row, separators=(",", ":")) for row in rows]
    assert lines == compact
    split = {row[1]: row for row in split_rows(pairs)}
    labels = {row["id"]: row["labels"] for row in first_rows(pairs)}
    for row in rows:
        client, record_id, side, asked = split[row["id"]]
        assert row["split"] == side
        assert row["labels"] == labels[record_id]
        marks = list(MODELS) + ([SECOND_REVIEWER] if asked == "yes" else [])
        assert row["reviewed_by"] == marks
    assert sum(1 for row in rows if SECOND_REVIEWER in row["reviewed_by"]) == 30
    assert sum(1 for row in rows if row["split"] == "held_out") == 100
    assert MARK not in text.lower()
    shown = capsys.readouterr()
    assert shown.err == ""
    assert MARK not in shown.out.lower()
    assert not ID_IN_TEXT.search(shown.out)
    summary = json.loads(shown.out)
    assert summary["rows"] == 300
    sides = (summary["held_out"], summary["train"], summary["second_review"])
    assert sides == (100, 200, 30)
    assert summary["by_person"] == 0
    assert summary["models"] == list(MODELS)
    assert summary["second_reviewer"] == SECOND_REVIEWER
    counted = Counter(topic for row in rows for topic in row["labels"])
    assert summary["topics"] == {topic: counted[topic] for topic in TOPICS}
    assert summary["inputs"] == {
        "labels_sha256": sha256_of(LABELS),
        "split_sha256": sha256_of(SPLIT),
        "taxonomy_sha256": sha256_of(TAXONOMY_FILE),
    }
    assert summary["published_sha256"] == sha256_of(PUBLISH_OUT)


def test_publish_puts_the_models_in_the_order_given(capsys):
    """Check that the order of --model is the order of reviewed_by."""
    make_inputs()
    assert run_publish(models=list(reversed(MODELS))) == 0
    rows = read_jsonl(PUBLISH_OUT)
    assert rows[0]["reviewed_by"][:2] == list(reversed(MODELS))
    assert json.loads(capsys.readouterr().out)["models"] == list(reversed(MODELS))


def test_publish_accepts_one_model(capsys):
    """Check that a single --model gives a mark of that model."""
    make_inputs()
    assert run_publish(models=["ai-review-1"]) == 0
    marks = {tuple(row["reviewed_by"]) for row in read_jsonl(PUBLISH_OUT)}
    assert marks == {("ai-review-1",), ("ai-review-1", SECOND_REVIEWER)}


def drop_label(labels, split):
    """Remove a record from the labels file."""
    del labels[7]


def extra_label(labels, split):
    """Add a record that the split does not have."""
    row = {"id": "synth_z-1", "client": "synth_z", "labels": []}
    labels.append(row)


def repeat_label(labels, split):
    """Repeat a record in the labels file."""
    labels.append(dict(labels[0]))


def repeat_split(labels, split):
    """Repeat a record in the split."""
    split.append(list(split[0]))


def client_differs_split(labels, split):
    """Give a record another client in the labels file."""
    labels[3]["client"] = "synth_other"


def label_outside_split(labels, split):
    """Give a record a label that taxonomy v1 does not have."""
    labels[2]["labels"] = ["sewage"]


def one_held_out_short(labels, split):
    """Move a held_out record that is not in the second review to train."""
    row = next(r for r in split if r[2] == "held_out" and r[3] == "no")
    row[2] = "train"


def one_held_out_more(labels, split):
    """Move a train record to held_out."""
    next(r for r in split if r[2] == "train")[2] = "held_out"


def one_review_short(labels, split):
    """Take one record out of the second review."""
    next(r for r in split if r[3] == "yes")[3] = "no"


def one_review_more(labels, split):
    """Put one more held_out record into the second review."""
    next(r for r in split if r[2] == "held_out" and r[3] == "no")[3] = "yes"


def review_not_held_out(labels, split):
    """Swap a second-review mark from a held_out record to a train record."""
    next(r for r in split if r[3] == "yes")[3] = "no"
    next(r for r in split if r[2] == "train")[3] = "yes"


def bad_split_value(labels, split):
    """Give a record a split that is neither held_out nor train."""
    split[0][2] = "test"


def bad_review_value(labels, split):
    """Give a record a second_review value that is neither yes nor no."""
    split[0][3] = "maybe"


def short_split_row(labels, split):
    """Cut a split row to three values."""
    split[4] = split[4][:3]


PUBLISH_FAULTS = {
    "id-missing-in-labels": (drop_label, "the id is not in the labels"),
    "id-extra-in-labels": (extra_label, "the id is not in the split"),
    "id-repeated-in-labels": (repeat_label, "a repeated id"),
    "id-repeated-in-split": (repeat_split, "a repeated id"),
    "client-differs": (client_differs_split, "the client differs from the split"),
    "label-outside-taxonomy": (label_outside_split, "a label outside the taxonomy"),
    "held-out-99": (one_held_out_short, "the split has 99 held_out rows, not 100"),
    "held-out-101": (one_held_out_more, "the split has 101 held_out rows, not 100"),
    "second-review-29": (one_review_short, "the split has 29 second_review rows"),
    "second-review-31": (one_review_more, "the split has 31 second_review rows"),
    "review-not-held-out": (review_not_held_out, "a second_review row that is not"),
    "bad-split-value": (bad_split_value, "a bad split or second_review value"),
    "bad-review-value": (bad_review_value, "a bad split or second_review value"),
    "short-split-row": (short_split_row, "needs 4 values"),
}


@pytest.mark.parametrize("name", sorted(PUBLISH_FAULTS))
def test_publish_refuses_each_fault_and_writes_nothing(capsys, name):
    """Check that each fault exits 2 with one line, no id, and no file written."""
    fault, fragment = PUBLISH_FAULTS[name]
    pairs = make_pairs()
    labels, split = first_rows(pairs), split_rows(pairs)
    fault(labels, split)
    make_inputs(first=labels, split=split)
    message = refused(capsys, run_publish())
    assert fragment in message


def test_publish_refuses_a_split_with_other_columns(capsys):
    """Check that a split whose header is not client,id,split,second_review fails."""
    make_inputs()
    write_split(SPLIT, split_rows(make_pairs()), header=["id", "client", "split", "x"])
    message = refused(capsys, run_publish())
    assert "the columns must be client,id,split,second_review" in message


def test_publish_refuses_labels_of_the_first_pass(capsys):
    """Check that a labels file with none of the four topics of v1 is refused."""
    rows = first_rows(make_pairs())
    for row in rows:
        row["labels"] = [topic for topic in row["labels"] if topic != "health"]
    make_inputs(first=rows)
    message = refused(capsys, run_publish())
    assert "no row has a topic that v1 adds" in message


def test_publish_refuses_a_review_file_of_the_four_topics(capsys):
    """Check that a labels file with none of the nine topics is refused."""
    rows = second_rows(make_pairs())
    for row in rows:
        row["labels"], row["none_code"] = ["health"], None
    make_inputs(first=rows)
    assert "no row has one of the nine" in refused(capsys, run_publish())


def test_publish_refuses_a_taxonomy_that_is_not_v1(capsys):
    """Check that a taxonomy of another version is refused."""
    make_inputs(taxonomy=TAXONOMY.replace("| v1 |", "| v2 |"))
    message = refused(capsys, run_publish())
    assert "the taxonomy is not version v1" in message


@pytest.mark.parametrize(
    ("kwargs", "fragment"),
    [
        (
            {"second_reviewer": "someone_else"},
            "--second-reviewer must be ai-review-data-lead",
        ),
        (
            {"second_reviewer": "AI-review-data-lead"},
            "--second-reviewer must be ai-review-data-lead",
        ),
        (
            {"second_reviewer": "ai_ml_lead"},
            "--second-reviewer must be ai-review-data-lead",
        ),
        (
            {"models": [MODELS[0], MODELS[0]]},
            "a model or second reviewer name is repeated",
        ),
        (
            {"models": [MODELS[0], SECOND_REVIEWER]},
            "a model or second reviewer name is repeated",
        ),
        ({"models": [MODELS[0], "  "]}, "a model name is blank"),
        (
            {"models": [MODELS[0], PERSON]},
            "a model or second reviewer name is repeated",
        ),
        ({"models": [MODELS[0], "someone@example.org"]}, "must be ai-review- and"),
        ({"models": [MODELS[0], "Some Person"]}, "must be ai-review- and"),
        ({"models": [MODELS[0], "Madeupname"]}, "must be ai-review- and"),
        ({"models": [MODELS[0], ""]}, "a model name is blank"),
    ],
    ids=[
        "other-reviewer",
        "other-case",
        "old-mark",
        "repeated-model",
        "model-is-reviewer",
        "blank",
        "model-is-person",
        "address",
        "name-with-blank",
        "single-word",
        "empty",
    ],
)
def test_publish_refuses_a_bad_reviewer_or_name_and_writes_nothing(
    capsys, kwargs, fragment
):
    """Check that a wrong reviewer or a repeated, blank or badly formed name exits 2."""
    make_inputs()
    message = refused(capsys, run_publish(**kwargs))
    assert fragment in message


def test_publish_without_a_model_or_a_reviewer_is_refused_by_the_parser(capsys):
    """Check that no --model, or no --second-reviewer, exits 2 and writes nothing."""
    make_inputs()
    for argv in (publish_argv(models=[]), publish_argv(second_reviewer=None)):
        with pytest.raises(SystemExit) as stopped:
            check_labels.main(argv)
        assert stopped.value.code == 2
        shown = capsys.readouterr()
        assert shown.out == ""
        assert "required" in shown.err
    assert not Path("datasets").exists()


def test_publish_never_writes_over_a_file(capsys):
    """Check that an existing out file is refused and keeps its bytes."""
    make_inputs()
    out = Path(PUBLISH_OUT)
    out.parent.mkdir(parents=True)
    out.write_bytes(b"kept")
    code = run_publish()
    shown = capsys.readouterr()
    assert code == 2
    assert "cannot write the output: FileExistsError" in shown.err
    assert out.read_bytes() == b"kept"
    assert [path.name for path in out.parent.iterdir()] == [out.name]


def test_publish_without_hard_links_exits_1_and_leaves_nothing(capsys, monkeypatch):
    """Check that a file system without hard links exits 1 with nothing written."""

    def no_link(source, target):
        """Fail as a file system without hard links does."""
        raise OSError(errno.EPERM, "no hard links here")

    make_inputs()
    Path("datasets").mkdir()
    monkeypatch.setattr(os, "link", no_link)
    code = run_publish(out="datasets/civic_topics_300_v0.jsonl")
    shown = capsys.readouterr()
    assert code == 1
    assert shown.out == ""
    assert "cannot make hard links" in shown.err
    assert list(Path("datasets").iterdir()) == []


def person_rows(pairs):
    """Return rows as lead-labels writes them, plus a planted title."""
    rows = []
    for index, (client, record_id) in enumerate(pairs[:100]):
        row = {"client": client, "id": record_id, "blind_labels": ["zoning"]}
        row["settled_labels"] = label_set(index)
        rows.append(dict(row, reviewed_at="2026-12-24T09:00:00Z", title=PLANTED))
    return rows


def test_publish_marks_the_held_out_rows_with_the_person(capsys):
    """Check the person's mark on the 100, after the second reviewer on the 30."""
    pairs = make_pairs()
    make_inputs()
    write_jsonl(PERSON_REVIEW, person_rows(pairs))
    assert run_publish(person=PERSON_REVIEW) == 0
    split = {row[1]: row for row in split_rows(pairs)}
    labels = {row["id"]: row["labels"] for row in first_rows(pairs)}
    for row in read_jsonl(PUBLISH_OUT):
        _, _, side, asked = split[row["id"]]
        marks = list(MODELS) + ([SECOND_REVIEWER] if asked == "yes" else [])
        assert row["reviewed_by"] == marks + ([PERSON] if side == "held_out" else [])
        assert row["labels"] == labels[row["id"]]
    text, shown = Path(PUBLISH_OUT).read_text(encoding="utf-8"), capsys.readouterr().out
    assert MARK not in (text + shown).lower()
    assert "blind" not in text
    assert not ID_IN_TEXT.search(shown)
    summary = json.loads(shown)
    assert summary["by_person"] == 100
    assert summary["inputs"]["person_review_sha256"] == sha256_of(PERSON_REVIEW)


PERSON_FAULTS = {
    "missing": (lambda rows: rows.pop(), "has 99 records, not 100"),
    "repeated": (lambda rows: rows.append(rows[0]), "a repeated id"),
    "training": (
        lambda rows: rows[4].update(client="synth_b", id="synth_b-0"),
        "the record is not held out",
    ),
    "unknown": (
        lambda rows: rows[4].update(id="synth_z-1"),
        "the record is not held out",
    ),
    "client": (lambda rows: rows[3].update(client="x"), "the client differs from"),
    "other-labels": (
        lambda rows: rows[2].update(settled_labels=["housing"]),
        "settled_labels differ from the labels file",
    ),
    "no-list": (lambda rows: rows[1].update(blind_labels=None), "two lists of labels"),
    "no-settled-list": (
        lambda rows: rows[1].update(settled_labels=None),
        "two lists of labels",
    ),
    "no-id": (lambda rows: rows[1].pop("id"), "needs an id, a client"),
    "no-client": (lambda rows: rows[1].pop("client"), "needs an id, a client"),
}


@pytest.mark.parametrize("name", sorted(PERSON_FAULTS))
def test_publish_refuses_a_persons_review_that_does_not_fit(capsys, name):
    """Check that each fault exits 2 with one line, no id, and no file written."""
    fault, fragment = PERSON_FAULTS[name]
    rows = person_rows(make_pairs())
    fault(rows)
    make_inputs()
    write_jsonl(PERSON_REVIEW, rows)
    assert fragment in refused(capsys, run_publish(person=PERSON_REVIEW))


# ------------------------------------------------- check and the code itself


def test_the_check_options_are_the_same_and_the_new_commands_have_their_own():
    """Check the option sets of check, compare and publish as the parser reads them."""
    parser = check_labels.make_parser()
    checked = parser.parse_args(
        [
            "check",
            "--selection",
            "s",
            "--labels",
            "l",
            "--weak",
            "w",
            "--taxonomy",
            "t",
            "--join-header",
            "j",
            "--stale-client",
            "x",
            "--out",
            "o",
        ]
    )
    assert vars(checked) == {
        "command": "check",
        "selection": "s",
        "labels": "l",
        "weak": "w",
        "taxonomy": "t",
        "join_header": "j",
        "stale_client": ["x"],
        "out": "o",
        "n": 300,
    }
    compared = parser.parse_args(
        ["compare", "--labels", "l", "--second", "s", "--taxonomy", "t", "--out", "o"]
    )
    assert vars(compared) == {
        "command": "compare",
        "labels": "l",
        "second": "s",
        "taxonomy": "t",
        "out": "o",
        "split": None,
    }
    published = parser.parse_args(publish_argv(out="o"))
    assert published.command == "publish"
    assert published.model == list(MODELS)
    assert published.second_reviewer == SECOND_REVIEWER
    assert published.split == SPLIT
    assert published.out == "o"
    assert published.person_review is None


def test_no_network_module_is_imported():
    """Check that check_labels.py imports no network module."""
    tree = ast.parse(Path(check_labels.__file__).read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    assert not names & NETWORK_MODULES
