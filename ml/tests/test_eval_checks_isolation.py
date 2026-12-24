"""H-1: no held-out text in training, and the text form it compares."""

import hashlib
import re
import unicodedata

import pytest

from ml.evaluation import checks
from ml.evaluation.checks import CheckError


def test_normalisation_makes_case_whitespace_and_unicode_form_equal() -> None:
    """Check that the three differences vanish and a real one does not."""
    plain = "Cafe\u0301   Budget\nHearing"
    other = unicodedata.normalize("NFC", "cafe\u0301 budget hearing")
    assert checks.text_sha256(plain) == checks.text_sha256(other)
    assert checks.text_sha256("a b") != checks.text_sha256("a c")


def test_text_sha256_is_the_sha256_of_the_normalised_bytes() -> None:
    """Check the hash against a plain sha256."""
    expected = hashlib.sha256(b"hello world").hexdigest()
    assert checks.text_sha256("  Hello   WORLD ") == expected


def test_h1_passes_when_lists_are_disjoint() -> None:
    """Check the counts of a clean pass."""
    result = checks.h1_hash_exclusion(["t1", "t2"], {"train": ["a"]})
    assert result == {"test_items": 2, "test_repeats": 0}


def test_h1_counts_repeats_inside_the_held_out_list_without_failing() -> None:
    """Check that a repeat among the held-out texts is counted only."""
    result = checks.h1_hash_exclusion(["t1", "t1"], {"train": ["a"]})
    assert result["test_repeats"] == 1


@pytest.mark.parametrize("name", ["train", "validation"])
def test_h1_fails_on_a_match_in_any_list(name: str) -> None:
    """Check that a match in either list is refused."""
    lists = {"train": ["a"], "validation": ["b"]}
    lists[name] = [*lists[name], "t2"]
    with pytest.raises(CheckError) as caught:
        checks.h1_hash_exclusion(["t1", "t2"], lists)
    assert caught.value.check_id == "H-1"


def test_h1_gives_the_number_of_matching_texts_and_no_hash() -> None:
    """Check for a count and no hash: a public title's hash would lead to its record."""
    first = checks.text_sha256("made-up one")
    second = checks.text_sha256("made-up two")
    with pytest.raises(CheckError) as caught:
        checks.h1_hash_exclusion([first, second], {"train": [first, second]})
    assert "2 held-out text(s)" in caught.value.message
    assert not re.search(r"[0-9a-f]{8}", str(caught.value))


def test_h1_catches_a_training_copy_that_differs_in_case_and_whitespace() -> None:
    """Check the refusal on a near copy."""
    held = checks.text_sha256("Public hearing on the budget")
    train = checks.text_sha256("  public   HEARING on the budget ")
    with pytest.raises(CheckError):
        checks.h1_hash_exclusion([held], {"train": [train]})
