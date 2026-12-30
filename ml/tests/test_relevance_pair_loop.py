"""Tests for ml/evaluation/relevance/pair_loop.py: synthetic only, no network."""

from __future__ import annotations

import json

import pytest

from ml.evaluation.relevance import judgments, pair_loop, pairs

TEST_PATTERN = "https://example.invalid/{client}/{matter_id}/{matter_guid}"
GUID = "0123abcd-4567-89ef-0123-456789abcdef"
INTERESTS = [
    ("interest-a", "Synthetic interest A"),
    ("interest-b", "Synthetic interest B"),
]
MISSING_TITLE = "title is missing"
ID_MISMATCH = "id does not match client and MatterId"
DUPLICATE = "this interest and record are already paired"


def record(n, **changes):
    """Return synthetic corpus row ``n``; ``changes`` replaces fields."""
    row = {
        "client": "madison",
        "id": f"madison-{n}",
        "title": f"Synthetic title {n}",
        "MatterId": n,
        "MatterGuid": GUID,
    }
    row.update(changes)
    return row


def synthetic_pair_id(row):
    """Return a test-only pair_id from the key; make_pairs.py has the real one."""
    return f"{row['interest_id']}:{row['source_id']}"


def build(interests=INTERESTS, records=None, per_interest=10, pattern=TEST_PATTERN):
    """Run build_pairs with the test pattern and the test-only pair_id."""
    records = [record(1), record(2)] if records is None else records
    return pair_loop.build_pairs(
        interests,
        records,
        pairs_per_interest=per_interest,
        pair_id=synthetic_pair_id,
        pattern=pattern,
    )


def test_rows_are_built_for_each_interest_and_record():
    """Check two interests and two records give four rows and no refusals."""
    rows, refused = build()
    assert [row["pair_id"] for row in rows] == [
        "interest-a:madison-1",
        "interest-a:madison-2",
        "interest-b:madison-1",
        "interest-b:madison-2",
    ]
    assert all(tuple(row) == ("pair_id", *pairs.ROW_FIELDS) for row in rows)
    assert refused == {}
    assert rows[0]["source_link"] == f"https://example.invalid/madison/1/{GUID}"


def test_refused_rows_are_counted_by_reason():
    """Check each refused row is counted under its reason, once per interest."""
    records = [
        record(1),
        record(1),
        record(2, title=None),
        record(3, id="madison-9"),
    ]
    rows, refused = build(records=records)
    assert [row["source_id"] for row in rows] == ["madison-1", "madison-1"]
    assert refused == {DUPLICATE: 2, MISSING_TITLE: 2, ID_MISMATCH: 2}


def test_the_cap_limits_rows_per_interest_and_refusals_do_not_use_it():
    """Check pairs_per_interest caps kept rows, and a refused row isn't kept."""
    records = [record(1, title=""), record(2), record(3)]
    rows, refused = build(records=records, per_interest=1)
    assert [row["pair_id"] for row in rows] == [
        "interest-a:madison-2",
        "interest-b:madison-2",
    ]
    assert refused == {MISSING_TITLE: 2}


@pytest.mark.parametrize("value", [0, -1, True, "1", None])
def test_pairs_per_interest_must_be_a_positive_integer(value):
    """Check the cap is refused unless it is a positive int."""
    with pytest.raises(ValueError) as caught:
        build(per_interest=value)
    assert str(caught.value) == "pairs_per_interest is not a positive integer"


def test_a_pending_pattern_stops_the_build(monkeypatch):
    """Check PatternPendingError stops the build and reaches the caller unchanged."""
    monkeypatch.setattr(pairs.links, "SOURCE_LINK_PATTERN", None)
    with pytest.raises(pairs.PatternPendingError) as caught:
        build(pattern=None)
    assert type(caught.value) is pairs.PatternPendingError


def test_another_source_link_error_stops_the_build():
    """Check a non-pending SourceLinkError stops the build after a good row."""
    with pytest.raises(pairs.SourceLinkError) as caught:
        build(records=[record(1), record(2, MatterId="2")])
    assert not isinstance(caught.value, pairs.PatternPendingError)
    assert str(caught.value) == "MatterId is not a positive integer"


@pytest.mark.parametrize(
    "interests, records",
    [([], [record(1)]), (INTERESTS, [])],
)
def test_an_empty_input_builds_nothing(interests, records):
    """Check no interests, or no records, give no rows and no refusals."""
    assert build(interests=interests, records=records) == ([], {})


@pytest.mark.parametrize("value", ["same", "   "])
def test_a_blank_or_repeated_pair_id_stops_the_build(value):
    """Check a pair_id that is blank, or not unique, stops the build."""
    with pytest.raises(ValueError) as caught:
        pair_loop.build_pairs(
            INTERESTS,
            [record(1)],
            pairs_per_interest=1,
            pair_id=lambda row: value,
            pattern=TEST_PATTERN,
        )
    assert str(caught.value) == "pair_id is missing or not unique"


def test_the_writer_round_trips(tmp_path):
    """Check the written lines read back to the same rows, text kept verbatim."""
    rows, _ = build(records=[record(1, title="Synthetic título 1"), record(2)])
    path = tmp_path / "pairs.jsonl"
    assert pair_loop.write_pairs(rows, path) == 4
    lines = path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in lines] == rows
    assert "título" in lines[0]


def test_the_writer_does_not_overwrite(tmp_path):
    """Check an existing file is refused and left as it was."""
    path = tmp_path / "pairs.jsonl"
    path.write_text("kept", encoding="utf-8")
    with pytest.raises(FileExistsError):
        pair_loop.write_pairs([], path)
    assert path.read_text(encoding="utf-8") == "kept"


def test_an_empty_build_writes_an_empty_file(tmp_path):
    """Check no rows give an empty file and a count of 0."""
    path = tmp_path / "pairs.jsonl"
    assert pair_loop.write_pairs([], path) == 0
    assert path.read_text(encoding="utf-8") == ""


def test_a_missing_matter_id_is_counted_but_a_bad_one_stops_the_build():
    """Check pairs counts an absent MatterId, while source_link's refusal stops."""
    rows, refused = build(records=[record(1), record(2, MatterId=None)])
    assert len(rows) == 2
    assert refused == {"MatterId is missing": 2}
    with pytest.raises(pairs.SourceLinkError):
        build(records=[record(1), record(2, MatterId=0)])


def test_a_pending_pattern_does_not_stop_a_build_that_never_reaches_it(monkeypatch):
    """Check rows refused before source_link are counted even while pending."""
    monkeypatch.setattr(pairs.links, "SOURCE_LINK_PATTERN", None)
    rows, refused = build(records=[record(1, title=None)], pattern=None)
    assert rows == []
    assert refused == {MISSING_TITLE: 2}


def test_a_built_row_keeps_the_judgments_field_order():
    """Check a built row's fields are judgments.py fields, in its order."""
    # The order comes from judgments.TEXT_FIELDS, read when the test runs.
    rows, _ = build()
    fields = list(rows[0])
    assert [name for name in judgments.TEXT_FIELDS if name in fields] == fields


def test_the_writer_refuses_a_bad_title_before_making_the_file(tmp_path):
    """Check a title that can't be encoded raises before any file is made."""
    bad = "Synthetic " + chr(0xD800)
    rows, _ = build(records=[record(1), record(2, title=bad)])
    path = tmp_path / "pairs.jsonl"
    with pytest.raises(UnicodeEncodeError):
        pair_loop.write_pairs(rows, path)
    assert not path.exists()
