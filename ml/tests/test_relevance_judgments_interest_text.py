"""Tests that judgments.py refuses an interest or record text that was not cleaned.

The rule itself is tested in test_build_corpus_titles.py. Every text is made up.
"""

from __future__ import annotations

import json

import pytest

from ml.corpus import build_corpus
from ml.evaluation.relevance import judgments, pairs

PATTERN = "https://example.invalid/{client}/{matter_id}/{matter_guid}"

both_fields = pytest.mark.parametrize("field", ["interest_text", "record_text"])


def refused(field):
    """Return the whole error for an uncleaned ``field`` on line 1."""
    return f"line 1: {field} has whitespace that must be cleaned"


def as_line(**changes):
    """Return one valid synthetic judgment line, with ``changes`` made to it."""
    pair = {
        "pair_id": "p001",
        "interest_id": "interest-synthetic-1",
        "interest_text": "Bus routes",
        "municipality": "madison",
        "source_id": "madison-1001",
        "source_link": "https://example.invalid/1001",
        "record_text": "Synthetic title one",
        "label": "relevant",
        "near_match_reason": None,
        "judge_id": "synthetic-judge-a",
        "prompt_sha256": "0" * 64,
    }
    return json.dumps({**pair, **changes}) + "\n"


def built_row(interest_text, title):
    """Return the row that pairs.py builds from this interest text and title."""
    record = {
        "client": "madison",
        "id": "madison-1001",
        "title": title,
        "MatterId": 1001,
        "MatterGuid": "0123abcd-4567-89ef-0123-456789abcdef",
    }
    return pairs.pair_row("interest-1", interest_text, record, set(), PATTERN)


@both_fields
@pytest.mark.parametrize(
    "text",
    [
        " Bus routes",
        "Bus routes ",
        "Bus  routes",
        "Bus\nroutes",
        "Bus\N{NO-BREAK SPACE}routes",
    ],
)
def test_a_text_that_cleaning_would_change_is_refused(field, text):
    """Check the one error, and that the pair is left out."""
    assert judgments.parse(as_line(**{field: text})) == ([], [refused(field)])


@both_fields
def test_each_listed_character_but_the_space_is_refused_between_words(field):
    """Check each listed character; one plain space is what cleaning leaves."""
    for code in build_corpus.TITLE_SPACE_CODES:
        errors = judgments.parse(as_line(**{field: f"Bus{chr(code)}routes"}))[1]
        assert errors == ([] if code == 0x20 else [refused(field)]), f"U+{code:04X}"


@both_fields
@pytest.mark.parametrize(
    "text",
    ["Bus routes", "BUS - Routes, No. 2", "Bus\N{ZERO WIDTH SPACE}routes"],
)
def test_a_clean_text_is_accepted(field, text):
    """Check a text that cleaning leaves alone, as the rule does not list U+200B."""
    found, errors = judgments.parse(as_line(**{field: text}))
    assert errors == []
    assert found[0][field] == text


@both_fields
@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("  ", "must be a non-empty string"),
        ("Bus  " + chr(0xD800), "text_not_scalar"),
    ],
    ids=["blank", "lone surrogate"],
)
def test_a_blank_or_broken_text_keeps_its_own_error(field, text, message):
    """Check a blank text and a lone surrogate get their earlier error only."""
    errors = judgments.parse(as_line(**{field: text}))[1]
    assert errors == [f"line 1: {field} {message}"]


@both_fields
def test_the_refusal_does_not_print_the_text(field, tmp_path):
    """Check the whole message: the file, the line and the field, no value."""
    path = tmp_path / "primary.jsonl"
    path.write_text(as_line(**{field: "Bus  routes"}), encoding="utf-8")
    with pytest.raises(ValueError) as caught:
        judgments.load(path)
    assert str(caught.value) == f"primary.jsonl: {refused(field)}"


def test_both_fields_uncleaned_give_one_error_each():
    """Check that the first refusal does not hide the second."""
    line = as_line(interest_text="Bus  routes", record_text="Title  one")
    expected = [refused("interest_text"), refused("record_text")]
    assert judgments.parse(line)[1] == expected


def test_a_field_that_is_not_embedded_keeps_its_spacing():
    """Check another text field with extra spaces is still accepted."""
    assert judgments.parse(as_line(judge_id="synthetic  judge "))[1] == []


def test_a_row_built_from_a_clean_title_is_accepted():
    """Check the interest text that pairs.py cleans passes this check."""
    row = built_row(" Bus\nroutes ", "Synthetic title one")
    assert judgments.parse(as_line(**row))[1] == []


def test_a_row_built_from_an_uncleaned_title_is_refused():
    """Check a title that pairs.py copies from an uncleaned corpus is refused."""
    row = built_row("Bus routes", "Synthetic  title one")
    assert judgments.parse(as_line(**row))[1] == [refused("record_text")]
