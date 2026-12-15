"""Tests for how ml/evaluation/relevance/pairs.py cleans the interest text.

The rule itself is tested in test_build_corpus_titles.py. Every text is made up.
"""

from __future__ import annotations

import pytest

from ml.corpus import build_corpus
from ml.evaluation.relevance import pairs

TEST_PATTERN = "https://example.invalid/{client}/{matter_id}/{matter_guid}"
INTEREST_ID = "interest-synthetic-1"


def build(interest_text, seen=None, interest_id=INTEREST_ID, number=1001, title="One"):
    """Build one row from a synthetic record, with the injected test pattern."""
    record = {
        "client": "madison",
        "id": f"madison-{number}",
        "title": title,
        "MatterId": number,
        "MatterGuid": "0123abcd-4567-89ef-0123-456789abcdef",
    }
    seen = set() if seen is None else seen
    return pairs.pair_row(interest_id, interest_text, record, seen, TEST_PATTERN)


@pytest.mark.parametrize(
    "given, expected",
    [
        ("Bus routes", "Bus routes"),
        ("  Bus routes ", "Bus routes"),
        ("Bus   routes", "Bus routes"),
        ("Bus\r\nroutes", "Bus routes"),
        ("\tBus\N{NO-BREAK SPACE}routes\N{IDEOGRAPHIC SPACE}", "Bus routes"),
        ("BUS - Routes, No. 2", "BUS - Routes, No. 2"),
        ("Bus\N{ZERO WIDTH SPACE}routes", "Bus\N{ZERO WIDTH SPACE}routes"),
    ],
)
def test_the_row_holds_the_cleaned_interest_text(given, expected):
    """Check runs of whitespace become one space, and nothing else changes."""
    assert build(given)["interest_text"] == expected


def test_an_interest_text_of_listed_characters_only_is_refused():
    """Check a text that is empty after cleaning is refused, and nothing is kept."""
    seen = set()
    with pytest.raises(pairs.PairRowError) as caught:
        build("".join(map(chr, build_corpus.TITLE_SPACE_CODES)), seen)
    assert str(caught.value) == "interest_text is missing"
    assert seen == set()


@pytest.mark.parametrize("value", [None, 7, ["Bus routes"]])
def test_an_interest_text_that_is_not_text_is_refused(value):
    """Check a value that can't be cleaned gets the same refusal, not a TypeError."""
    with pytest.raises(pairs.PairRowError) as caught:
        build(value)
    assert str(caught.value) == "interest_text is missing"


def test_one_interest_spaced_two_ways_gives_one_text():
    """Check two rows of one interest agree, as judgments.py requires."""
    seen = set()
    first = build("Bus routes", seen)
    second = build("Bus  routes\n", seen, number=1002)
    assert first["interest_text"] == second["interest_text"]
    assert len(seen) == 2


def test_the_interest_id_and_the_title_stay_as_given():
    """Check only the interest text is cleaned here."""
    row = build("Bus routes", interest_id=" id  1 ", title="Title  one ")
    assert row["interest_id"] == " id  1 "
    assert row["record_text"] == "Title  one "
