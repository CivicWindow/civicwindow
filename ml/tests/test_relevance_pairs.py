"""Tests for ml/evaluation/relevance/pairs.py: synthetic records, no network."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from ml.corpus import source_link
from ml.evaluation.relevance import pairs

TEST_PATTERN = "https://example.invalid/{client}/{matter_id}/{matter_guid}"
GUID = "0123abcd-4567-89ef-0123-456789abcdef"
INTEREST_ID = "interest-synthetic-1"
INTEREST_TEXT = "Synthetic interest text"


def synthetic_record(**changes):
    """Return a synthetic corpus row; ``changes`` replaces fields, None drops one."""
    record = {
        "client": "madison",
        "id": "madison-1001",
        "title": "Synthetic title one",
        "MatterId": 1001,
        "MatterGuid": GUID,
    }
    for name, value in changes.items():
        if value is None:
            record.pop(name)
        else:
            record[name] = value
    return record


def build(record=None, seen=None, interest_id=INTEREST_ID, pattern=TEST_PATTERN):
    """Build one row with the injected test pattern."""
    record = synthetic_record() if record is None else record
    seen = set() if seen is None else seen
    return pairs.pair_row(interest_id, INTEREST_TEXT, record, seen, pattern=pattern)


def test_happy_path_builds_the_six_fields_with_an_injected_pattern():
    """Check each record field lands in its row field, and the key is kept."""
    seen = set()
    row = build(seen=seen)
    assert row == {
        "interest_id": INTEREST_ID,
        "interest_text": INTEREST_TEXT,
        "municipality": "madison",
        "source_id": "madison-1001",
        "source_link": f"https://example.invalid/madison/1001/{GUID}",
        "record_text": "Synthetic title one",
    }
    assert tuple(row) == pairs.ROW_FIELDS
    assert seen == {(INTEREST_ID, "madison", "madison-1001")}


def test_a_pending_pattern_passes_through_and_builds_no_row(monkeypatch):
    """Check PatternPendingError reaches the caller unchanged, and nothing is kept."""
    monkeypatch.setattr(pairs.links, "SOURCE_LINK_PATTERN", None)
    seen = set()
    with pytest.raises(pairs.PatternPendingError) as caught:
        build(seen=seen, pattern=None)
    assert type(caught.value) is pairs.PatternPendingError
    assert str(caught.value) == "the source_link pattern is pending PM confirmation"
    assert seen == set()


@pytest.mark.parametrize(
    "changes, interest_id, field",
    [
        ({"client": None}, INTEREST_ID, "client"),
        ({"id": None}, INTEREST_ID, "id"),
        ({"title": None}, INTEREST_ID, "title"),
        ({"MatterId": None}, INTEREST_ID, "MatterId"),
        ({"MatterGuid": None}, INTEREST_ID, "MatterGuid"),
        ({"title": ""}, INTEREST_ID, "title"),
        ({"title": "   "}, INTEREST_ID, "title"),
        ({}, "", "interest_id"),
        ({}, "   ", "interest_id"),
    ],
)
def test_a_missing_field_is_refused_by_name(changes, interest_id, field):
    """Check a missing or blank field is refused, named, and nothing is kept."""
    seen = set()
    with pytest.raises(pairs.PairRowError) as caught:
        build(synthetic_record(**changes), seen, interest_id=interest_id)
    assert str(caught.value) == f"{field} is missing"
    assert seen == set()


def test_a_duplicate_pair_is_refused():
    """Check the same interest and record can't be paired twice."""
    seen = set()
    build(seen=seen)
    with pytest.raises(pairs.DuplicatePairError) as caught:
        build(seen=seen)
    assert str(caught.value) == "this interest and record are already paired"
    assert len(seen) == 1


def test_one_record_with_two_interests_is_not_a_duplicate():
    """Check the duplicate key holds the interest, as judgments.py's does."""
    seen = set()
    first = build(seen=seen)
    second = build(seen=seen, interest_id="interest-synthetic-2")
    assert first["source_link"] == second["source_link"]
    assert len(seen) == 2


def test_an_id_that_does_not_match_client_and_matter_id_is_refused():
    """Check source_id and source_link can't name two different records."""
    with pytest.raises(pairs.PairRowError) as caught:
        build(synthetic_record(id="madison-1002"))
    assert str(caught.value) == "id does not match client and MatterId"


def test_a_source_link_error_passes_through_and_stops_the_build():
    """Check a refused MatterId raises source_link's own error: it stops the build."""
    seen = set()
    with pytest.raises(pairs.SourceLinkError) as caught:
        build(synthetic_record(MatterId="1001"), seen)
    assert not isinstance(caught.value, pairs.PairRowError)
    assert str(caught.value) == "MatterId is not a positive integer"
    assert seen == set()


@pytest.mark.parametrize("interest_text", ["", "   ", None])
def test_a_blank_interest_text_is_refused_by_name(interest_text):
    """Check a blank or missing interest_text is refused, named, and nothing kept."""
    seen = set()
    with pytest.raises(pairs.PairRowError) as caught:
        pairs.pair_row(
            INTEREST_ID, interest_text, synthetic_record(), seen, pattern=TEST_PATTERN
        )
    assert str(caught.value) == "interest_text is missing"
    assert seen == set()


@pytest.mark.parametrize("record", [None, [], "madison-1001"])
def test_a_record_that_is_not_an_object_is_refused(record):
    """Check a record that is not a dict is refused before source_link is called."""
    seen = set()
    with pytest.raises(pairs.PairRowError) as caught:
        pairs.pair_row(INTEREST_ID, INTEREST_TEXT, record, seen, pattern=TEST_PATTERN)
    assert str(caught.value) == "the record is not an object"
    assert seen == set()


def test_one_source_link_module_and_one_set_of_classes():
    """Check pairs re-exports source_link's own classes, from one loaded module."""
    assert pairs.links is source_link
    assert pairs.PatternPendingError is source_link.PatternPendingError
    assert pairs.SourceLinkError is source_link.SourceLinkError
    loaded = [
        name
        for name, module in list(sys.modules.items())
        if Path(getattr(module, "__file__", None) or "").name == "source_link.py"
    ]
    assert loaded == ["ml.corpus.source_link"]
