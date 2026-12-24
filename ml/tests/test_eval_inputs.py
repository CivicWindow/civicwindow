"""The readers of the round's files, on made-up records."""

import hashlib
import json

import pytest

from ml.evaluation import inputs
from ml.evaluation.checks import CheckError

TOPICS = ["housing", "taxes"]


def lines(*rows: dict) -> bytes:
    """Return the rows as the bytes of a JSON Lines file."""
    return "".join(json.dumps(row) + "\n" for row in rows).encode("utf-8")


def label(**changes) -> dict:
    """Return a good label row with ``changes``."""
    row = {
        "id": "made-up-1",
        "client": "c1",
        "labels": ["taxes"],
        "label_source": "reviewed",
        "decision": "confirm",
        "reason_code": "",
    }
    row.update(changes)
    return row


def test_pinned_bytes_returns_only_the_pinned_file(tmp_path) -> None:
    """Check the pin and the missing file."""
    path = tmp_path / "f.csv"
    path.write_bytes(b"made-up\n")
    digest = hashlib.sha256(b"made-up\n").hexdigest()
    assert inputs.pinned_bytes(path, digest, "split") == b"made-up\n"
    with pytest.raises(CheckError, match="not the one the round file pins"):
        inputs.pinned_bytes(path, "0" * 64, "split")
    with pytest.raises(CheckError, match="cannot read the split file"):
        inputs.pinned_bytes(tmp_path / "absent.csv", digest, "split")


def test_the_split_reader_gives_a_side_for_each_pair() -> None:
    """Check the four columns of split_300.csv."""
    data = b"client,id,split,second_review\nc1,1,held_out,yes\nc2,1,train,no\n"
    assert inputs.read_split(data) == {("c1", "1"): "held_out", ("c2", "1"): "train"}


@pytest.mark.parametrize(
    ("body", "words"),
    [
        (b"client,id,split\nc1,1,train\n", "columns are not"),
        (b"client,id,split,second_review\nc1,1,test,no\n", "unknown side"),
        (b"client,id,split,second_review\nc1,1,train\n", "wrong field count"),
        (b"client,id,split,second_review\nc1,,train,no\n", "no client or no id"),
        (
            b"client,id,split,second_review\nc1,1,train,no\nc1,1,held_out,no\n",
            "listed twice",
        ),
    ],
)
def test_the_split_reader_refuses_a_bad_file(body, words) -> None:
    """Check each refusal of the split."""
    with pytest.raises(CheckError, match=words):
        inputs.read_split(body)


def test_the_label_reader_gives_a_topic_set_for_each_pair() -> None:
    """Check a reviewed row and a none_fits row."""
    none_row = label(id="made-up-2", labels=[], decision="none_fits")
    found = inputs.read_labels(lines(label(), none_row), TOPICS)
    assert found[("c1", "made-up-1")] == frozenset({"taxes"})
    assert found[("c1", "made-up-2")] == frozenset()


@pytest.mark.parametrize(
    ("changes", "words"),
    [
        ({"label_source": "model"}, "label_source is not reviewed"),
        ({"decision": "maybe"}, "unknown decision"),
        ({"labels": None}, "not a list"),
        ({"labels": []}, "disagree"),
        ({"decision": "none_fits"}, "disagree"),
        ({"labels": ["taxes", "taxes"]}, "repeated or unlisted"),
        ({"labels": ["weather"]}, "repeated or unlisted"),
        ({"client": ""}, "no client or no id"),
    ],
)
def test_the_label_reader_names_a_line_and_no_record(changes, words) -> None:
    """Check each refusal of a label row."""
    with pytest.raises(CheckError, match=words) as caught:
        inputs.read_labels(lines(label(**changes)), TOPICS)
    assert "line 1" in caught.value.message
    assert "made-up" not in caught.value.message


def test_the_title_reader_leaves_out_a_blank_title() -> None:
    """Check that a record without a title is not in the result."""
    rows = [
        {"id": "1", "client": "c1", "title": "made-up title"},
        {"id": "2", "client": "c1", "title": "  "},
        {"id": "3", "client": "c1", "title": None},
    ]
    assert inputs.read_titles(lines(*rows)) == {("c1", "1"): "made-up title"}
    with pytest.raises(CheckError, match="listed twice"):
        inputs.read_titles(lines(rows[0], rows[0]))


@pytest.mark.parametrize("data", [b"{not json}\n", b"[1]\n", b"\xff\xfe\n"])
def test_a_file_that_is_not_json_lines_is_refused(data) -> None:
    """Check bad JSON, a row that is not an object and bytes that are not UTF-8."""
    with pytest.raises(CheckError):
        inputs.read_owner_rows(data)


def test_the_settled_reader_gives_a_pair_for_each_row_that_is_not_blank() -> None:
    """Check that a byte order mark, an extra column and blank rows pass."""
    data = b"\xef\xbb\xbfclient,id,labels,title\n"
    data += b"c1,1,taxes,\x93made up\x94\n,,,\nc2,1,none,\n"  # not UTF-8
    assert inputs.read_settled(data) == [("c1", "1"), ("c2", "1")]


def test_the_settled_reader_takes_the_first_column_of_a_name() -> None:
    """Check that a second, blank id column changes no pair, as for lead-labels."""
    plain = b"client,id,labels\nc1,1,taxes\nc2,1,none\n"
    doubled = b"client,id,labels,id\nc1,1,taxes,\nc2,1,none,\n"
    for data in (plain, doubled):
        assert inputs.read_settled(data) == [("c1", "1"), ("c2", "1")]


@pytest.mark.parametrize(
    ("data", "words"),
    [
        (b"client;id;labels\n", "lacks a column"),
        (b"client,id,labels\nc1,,taxes\n", "no client or no id"),
        (b"client,id,labels\nc1\n", "no client or no id"),  # a row that ends early
        (b"client,id,labels\nc1,1,taxes\nc1,1,none\n", "listed twice"),
    ],
)
def test_the_settled_reader_refuses_a_bad_file(data, words) -> None:
    """Check the columns, a row without an id and a record listed twice."""
    with pytest.raises(CheckError, match=words):
        inputs.read_settled(data)


def test_the_validation_list_is_client_and_id() -> None:
    """Check the form of selection.csv and the refusal of a repeat."""
    assert inputs.read_record_list(b"client,id\nc1,1\n") == [("c1", "1")]
    with pytest.raises(CheckError, match="listed twice"):
        inputs.read_record_list(b"client,id\nc1,1\nc1,1\n")
