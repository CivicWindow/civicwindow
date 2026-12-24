"""Tests for check_labels.py add-topics.

Synthetic fixtures only: every record is made up. The paths have the form that a
real run uses: --labels is a full path, every other path is relative to the
temporary folder that a test runs in. No test connects a socket.
"""

from __future__ import annotations

import json
import socket
from pathlib import Path

import pytest

from ml.labelling import check_labels

NEW = ("government_elections", "courts_justice", "health", "business_work")
TOPICS = ("housing", "zoning", "local_services", *NEW)
LABELS = "labels_300.jsonl"
WEAK = "weak_labels.jsonl"
FIRST = "first.jsonl"
SECOND = "second.jsonl"
DECISIONS = "decisions.jsonl"
TAXONOMY = "civic-topics-v1.md"
OUT = "labels_300_v1.jsonl"


def _refuse(*args, **kwargs):
    """Fail instead of connecting."""
    raise AssertionError("a test must not connect a socket")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Refuse every socket connection during a test."""
    monkeypatch.setattr(socket.socket, "connect", _refuse)


@pytest.fixture(autouse=True)
def in_tmp(tmp_path, monkeypatch):
    """Run each test in its own folder, so relative paths land there."""
    monkeypatch.chdir(tmp_path)


def record(record_id, old=(), first=(), second=None, **more):
    """Return one made-up record.

    `old` is its settled labels, `first` and `second` are what the two reviews give;
    `second` is `first` unless it is set. `more` may set client, weak, decision,
    code, final and removed. A record with `final` gets a decision row.
    """
    return {
        "id": record_id,
        "client": more.get("client", "synth_a"),
        "old": list(old),
        "weak": list(more.get("weak", old)),
        "decision": more.get("decision", "confirm" if old else "none_fits"),
        "code": more.get("code", None if old else "no_v0_topic"),
        "first": list(first),
        "second": list(first if second is None else second),
        "final": more.get("final"),
        "removed": list(more.get("removed", ())),
    }


def write_jsonl(path, rows):
    """Write `rows` as JSON lines."""
    text = "".join(json.dumps(row) + "\n" for row in rows)
    Path(path).write_bytes(text.encode("utf-8"))


def label_row(item):
    """Return the row of `item` in the settled labels."""
    return {
        "id": item["id"],
        "client": item["client"],
        "labels": item["old"],
        "label_source": "reviewed",
        "decision": item["decision"],
        "reason_code": item["code"],
    }


def review_row(item, which):
    """Return the row of `item` in the review `which`, "first" or "second"."""
    code = None if item[which] else "no_v0_topic"
    keys = {"id": item["id"], "client": item["client"]}
    return {**keys, "labels": item[which], "none_code": code}


def write_taxonomy(version="v1"):
    """Write a made-up taxonomy file of the given version."""
    lines = [f"| Version | {version} |", "", "| id | name |", "|---|---|"]
    lines += [f"| `{topic}` | synthetic |" for topic in TOPICS]
    Path(TAXONOMY).write_text("\n".join(lines) + "\n", encoding="utf-8")


def make_inputs(items, change=None):
    """Write the inputs of `items`; `change` may edit the rows before that."""
    keys = [{"id": item["id"], "client": item["client"]} for item in items]
    rows = {
        LABELS: [label_row(item) for item in items],
        WEAK: [dict(key, labels=item["weak"]) for key, item in zip(keys, items)],
        FIRST: [review_row(item, "first") for item in items],
        SECOND: [review_row(item, "second") for item in items],
        DECISIONS: [
            dict(key, final=list(item["final"]), removed=item["removed"], why="made up")
            for key, item in zip(keys, items)
            if item["final"] is not None
        ],
    }
    if change:
        change(rows)
    for path, content in rows.items():
        write_jsonl(path, content)
    write_taxonomy()


def run_add_topics(new=NEW):
    """Run add-topics with paths as in a real run; return the exit code."""
    argv = ["add-topics", "--labels", str(Path(LABELS).resolve()), "--weak", WEAK]
    argv += ["--first", FIRST, "--second", SECOND, "--decisions", DECISIONS]
    argv += ["--taxonomy", TAXONOMY, "--out", OUT]
    for topic in new:
        argv += ["--new-topic", topic]
    return check_labels.main(argv)


def joined():
    """Run add-topics, expect success, and return {id: row} of its output."""
    assert run_add_topics() == 0
    text = Path(OUT).read_text(encoding="utf-8")
    return {row["id"]: row for row in map(json.loads, text.splitlines())}


def three(row):
    """Return the three fields that add-topics may change."""
    return row["labels"], row["decision"], row["reason_code"]


def refused(capsys, new=NEW):
    """Run add-topics, expect exit 2 with one line, no id and no file written."""
    code = run_add_topics(new)
    shown = capsys.readouterr()
    assert code == 2
    assert shown.out == ""
    assert shown.err.count("\n") == 1
    assert "zz-" not in shown.err
    assert not Path(OUT).exists()
    return shown.err


def two_records():
    """Return one record with a decision row and one that needs none."""
    return [
        record("zz-1", ["housing"], ["health"], [], final=[]),
        record("zz-2", ["zoning"]),
    ]


def test_each_row_of_the_table_gets_the_right_three_fields(capsys):
    """Check labels, decision and reason code for each case of the join."""
    items = [
        record("zz-7", ["housing"], client="synth_b"),
        record("zz-1", ["housing"], ["health"]),
        record(
            "zz-2",
            ["zoning"],
            ["business_work"],
            weak=[],
            decision="correct",
            code="topic_missed",
        ),
        record(
            "zz-3",
            ["local_services"],
            ["health"],
            final=["health"],
            removed=["local_services"],
        ),
        record("zz-4", [], ["government_elections"]),
        record("zz-5", [], ["health"], weak=["zoning"], code="title_unclear"),
        record("zz-6", ["zoning"], ["health"], [], final=[]),
    ]
    make_inputs(items)
    rows = joined()
    summary = json.loads(capsys.readouterr().out)
    expected = {
        "zz-1": (["housing", "health"], "correct", "topic_missed"),
        "zz-2": (["zoning", "business_work"], "correct", "topic_missed"),
        "zz-3": (["health"], "correct", "wrong_and_missed"),
        "zz-4": (["government_elections"], "correct", "topic_missed"),
        "zz-5": (["health"], "correct", "wrong_and_missed"),
        "zz-6": (["zoning"], "confirm", None),
        "zz-7": (["housing"], "confirm", None),
    }
    assert list(rows) == list(expected)
    assert {key: three(row) for key, row in rows.items()} == expected
    weak = {item["id"]: set(item["weak"]) for item in items}
    for key, row in rows.items():
        assert tuple(row) == check_labels.ROW_FIELDS
        assert check_labels.decision_problems(row, weak[key]) == []
    assert (summary["rows"], summary["changed"]) == (7, 5)


def test_a_record_with_no_topic_before_and_after_is_unchanged():
    """Check that "none_fits" and its code stay when no new topic stands."""
    items = [
        record("zz-1", code="title_unclear"),
        record("zz-2", first=["health"], second=[], final=[]),
    ]
    make_inputs(items)
    rows = joined()
    assert three(rows["zz-1"]) == ([], "none_fits", "title_unclear")
    assert three(rows["zz-2"]) == ([], "none_fits", "no_v0_topic")


def test_the_labels_stand_in_the_order_of_v1():
    """Check that a joined record's labels follow the taxonomy's table."""
    new = ["health", "government_elections"]
    make_inputs([record("zz-1", ["local_services", "housing"], new, final=new)])
    labels = joined()["zz-1"]["labels"]
    assert labels == ["housing", "local_services", "government_elections", "health"]


def test_final_gives_the_labels_where_the_two_reviews_differ():
    """Check that the decision stands, not what either review gave."""
    item = record(
        "zz-1",
        ["housing"],
        ["health", "courts_justice", "government_elections"],
        ["health", "business_work"],
        final=["health", "courts_justice", "business_work"],
    )
    make_inputs([item])
    expected = ["housing", "courts_justice", "health", "business_work"]
    assert joined()["zz-1"]["labels"] == expected


OTHER_RECORDS = {
    "missing-in-first": (
        lambda rows: rows[FIRST].pop(),
        "the id is not in the first labels",
    ),
    "extra-in-second": (
        lambda rows: rows[SECOND].append(dict(rows[SECOND][0], id="zz-9")),
        "the id is not in the labels",
    ),
    "client-in-first": (
        lambda rows: rows[FIRST][0].update(client="synth_b"),
        "the client differs from the first labels",
    ),
    "no-weak-row": (lambda rows: rows[WEAK].pop(), "no weak-label row"),
    "client-in-weak": (
        lambda rows: rows[WEAK][0].update(client="synth_b"),
        "the client differs from the labels",
    ),
    "id-in-decisions": (
        lambda rows: rows[DECISIONS][0].update(id="zz-9"),
        "the decisions line 1: the id is not in the labels",
    ),
    "client-in-decisions": (
        lambda rows: rows[DECISIONS][0].update(client="synth_b"),
        "the decisions line 1: the client differs from the labels",
    ),
}


@pytest.mark.parametrize("name", sorted(OTHER_RECORDS))
def test_ids_or_clients_that_differ_between_the_files_are_refused(capsys, name):
    """Check that no record is lost or swapped without a word."""
    change, fragment = OTHER_RECORDS[name]
    make_inputs(two_records(), change)
    assert fragment in refused(capsys)


MIXED = {
    "old-topic-in-first": (
        lambda rows: rows[FIRST][1].update(labels=["zoning"], none_code=None),
        "the first labels line 2: a label that is not a new topic",
    ),
    "old-topic-in-second": (
        lambda rows: rows[SECOND][1].update(labels=["zoning"], none_code=None),
        "the second labels line 2: a label that is not a new topic",
    ),
    "old-topic-in-final": (
        lambda rows: rows[DECISIONS][0].update(final=["zoning"]),
        "the decisions line 1: a label that is not a new topic",
    ),
    "new-topic-in-old-labels": (
        lambda rows: rows[LABELS][1].update(labels=["health"]),
        "the labels line 2: a new topic is there already",
    ),
}


@pytest.mark.parametrize("name", sorted(MIXED))
def test_old_and_new_topics_are_not_mixed(capsys, name):
    """Check that the four new topics and the nine stay apart in the inputs."""
    change, fragment = MIXED[name]
    make_inputs(two_records(), change)
    assert fragment in refused(capsys)


BAD_ROWS = {
    "extra-field-in-labels": (
        lambda rows: rows[LABELS][0].update(extra=1),
        "the labels line 1: needs the fields of a reviewed row",
    ),
    "repeated-id-in-labels": (
        lambda rows: rows[LABELS].append(dict(rows[LABELS][0])),
        "the labels line 3: a repeated id",
    ),
    "unknown-label-in-labels": (
        lambda rows: rows[LABELS][1].update(labels=["sewage"]),
        "the labels line 2: a label outside the taxonomy",
    ),
    "no-row-in-labels": (lambda rows: rows[LABELS].clear(), "the labels hold no row"),
    "decision-without-final": (
        lambda rows: rows[DECISIONS][0].pop("final"),
        "the decisions line 1: needs an id and the lists final and removed",
    ),
    "decision-without-removed": (
        lambda rows: rows[DECISIONS][0].pop("removed"),
        "the decisions line 1: needs an id and the lists final and removed",
    ),
    "repeated-decision": (
        lambda rows: rows[DECISIONS].append(dict(rows[DECISIONS][0])),
        "the decisions line 2: a repeated id",
    ),
    "code-on-labels-in-first": (
        lambda rows: rows[FIRST][0].update(none_code="no_v0_topic"),
        "the first labels line 1: a none_code on a row with labels",
    ),
    "unknown-code-in-second": (
        lambda rows: rows[SECOND][1].update(none_code="other"),
        "the second labels line 2: no none_code on a row without labels",
    ),
    "no-code-key-in-second": (
        lambda rows: rows[SECOND][1].pop("none_code"),
        "the second labels line 2: no none_code on a row without labels",
    ),
}


@pytest.mark.parametrize("name", sorted(BAD_ROWS))
def test_a_bad_row_in_an_input_is_refused(capsys, name):
    """Check that each fault of a row is named by its file and line."""
    change, fragment = BAD_ROWS[name]
    make_inputs(two_records(), change)
    assert fragment in refused(capsys)


@pytest.mark.parametrize("extra", ["health", "sewage"], ids=["repeated", "unknown"])
def test_a_new_topic_that_is_repeated_or_unknown_is_refused(capsys, extra):
    """Check the list that --new-topic gives."""
    make_inputs(two_records())
    message = refused(capsys, (*NEW, extra))
    assert "a --new-topic is repeated or not in the taxonomy" in message


def test_a_taxonomy_that_is_not_v1_is_refused(capsys):
    """Check that the nine-topic taxonomy cannot be used here."""
    make_inputs(two_records())
    write_taxonomy("v0")
    assert "the taxonomy is not version v1" in refused(capsys)


def test_two_reviews_that_differ_need_a_decision_row(capsys):
    """Check that a difference nobody settled is refused."""
    make_inputs([record("zz-1", ["housing"], ["health"], [])])
    assert "the labels line 1: the two reviews differ" in refused(capsys)


def test_local_services_with_a_new_topic_needs_a_decision_row(capsys):
    """Check that the second look at local_services cannot be forgotten."""
    make_inputs([record("zz-1", ["local_services"], ["health"])])
    assert "no decision row for its local_services" in refused(capsys)


@pytest.mark.parametrize("final", [["courts_justice"], []], ids=["other", "empty"])
def test_a_decision_cannot_overrule_two_reviews_that_agree(capsys, final):
    """Check that only `removed` is open where the two reviews are the same."""
    make_inputs([record("zz-1", ["local_services"], ["health"], final=final)])
    message = refused(capsys)
    assert "the decisions line 1: final is not what both reviews give" in message


REMOVED_FAULTS = {
    "another-topic": (
        record(
            "zz-1",
            ["housing", "local_services"],
            ["health"],
            final=["health"],
            removed=["housing"],
        ),
        "removed may name local_services only",
    ),
    "not-on-the-record": (
        record(
            "zz-1",
            ["housing"],
            ["health"],
            [],
            final=["health"],
            removed=["local_services"],
        ),
        "removed names a topic the record does not have",
    ),
    "no-new-topic": (
        record(
            "zz-1",
            ["local_services"],
            ["health"],
            [],
            final=[],
            removed=["local_services"],
        ),
        "removed on a record that gets no new topic",
    ),
}


@pytest.mark.parametrize("name", sorted(REMOVED_FAULTS))
def test_removed_takes_only_local_services_from_a_record_with_a_new_topic(capsys, name):
    """Check that the nine cannot be changed by accident."""
    item, fragment = REMOVED_FAULTS[name]
    make_inputs([item])
    assert fragment in refused(capsys)


@pytest.mark.parametrize("given", [[], ["health"]], ids=["none", "same"])
def test_a_decision_row_for_a_record_that_needs_none_is_refused(capsys, given):
    """Check that a row for a record the two reviews agree on is refused."""
    make_inputs([record("zz-1", ["housing"], given, final=given)])
    assert "the decisions line 1: the record needs no decision" in refused(capsys)


def test_an_existing_out_file_is_refused_and_nothing_is_written(capsys):
    """Check that a file at --out is never written over."""
    make_inputs([record("zz-1", ["housing"], ["health"])])
    Path(OUT).write_bytes(b"keep\n")
    before = sorted(path.name for path in Path().iterdir())
    assert run_add_topics() == 2
    assert "cannot write the output" in capsys.readouterr().err
    assert Path(OUT).read_bytes() == b"keep\n"
    assert sorted(path.name for path in Path().iterdir()) == before
