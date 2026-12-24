"""The judgment checker. Synthetic data only."""

import json
from collections import Counter
from pathlib import Path

import pytest

from ml.evaluation.relevance import judgments, ranking

EXAMPLES = Path(__file__).resolve().parents[1] / "datasets" / "relevance" / "examples"
# The two files with a lone surrogate are refused; the file with a valid pair loads.
TS_REFUSED = [
    ("ts_lone_high_surrogate", "line 1: source_id text_not_scalar"),
    ("ts_lone_low_surrogate", "line 1: municipality text_not_scalar"),
]
TS_LOADS = "ts_valid_pair"


def as_line(pair):
    """Return one JSONL line for a pair, in ASCII."""
    return json.dumps(pair) + "\n"


# Fails on: a valid file, or a valid second file on the same prompt, refused.
def test_the_valid_examples_pass():
    """Check that the valid primary and second files load and match."""
    primary = judgments.load(EXAMPLES / "valid.jsonl")
    second = judgments.load(EXAMPLES / "valid_second.jsonl")
    assert len(primary) == 10
    assert judgments.overlap_errors(primary, second) == []
    assert judgments.second_errors(primary, second) == []


# Fails on: a checker that skips the rule the file breaks.
@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("invalid_label", "label is not one of"),
        ("invalid_missing_field", "missing field source_id"),
        ("invalid_shows_score", "unknown field score"),
        ("invalid_near_match_no_reason", "needs a near_match_reason"),
        ("invalid_duplicate_pair", "already paired"),
    ],
)
def test_each_invalid_example_fails_for_its_reason(name, expected):
    """Check that each invalid example is refused for its own reason."""
    with pytest.raises(ValueError, match=expected):
        judgments.load(EXAMPLES / f"{name}.jsonl")


# Fails on: an empty path, as from an unset variable, read as no such file to check.
@pytest.mark.parametrize("option", ["--second", "--review"])
def test_the_checker_refuses_an_empty_path(option, capsys):
    """Check that an empty path stops the checker before it can print OK."""
    with pytest.raises(SystemExit) as stopped:
        judgments.main([str(EXAMPLES / "valid.jsonl"), option, ""])
    assert stopped.value.code == 2
    printed = capsys.readouterr()
    assert f"{option}: the path is empty" in printed.err
    assert "OK" not in printed.out


# Fails on: an empty file taken as clean.
def test_an_empty_file_is_refused():
    """Check that a file with no pair is refused."""
    assert judgments.parse("")[1] == ["the file has no pair"]


# Fails on: counting relevant pairs as near-matches, or ">" where ">=" is meant.
def test_the_counts_are_checked_at_their_limits():
    """Check the pair and near-match counts at and just past their limits."""
    primary = judgments.load(EXAMPLES / "valid.jsonl")
    assert judgments.count_errors(primary, 10, 4) == []
    assert len(judgments.count_errors(primary, 11, 5)) == 2


# Fails on: a second pass by the same judge, or on a changed text, taken as an overlap.
def test_a_second_file_must_be_another_judge_on_the_same_text():
    """Check that the same judge, or a changed text, is refused as an overlap."""
    primary = judgments.load(EXAMPLES / "valid.jsonl")
    same_judge = [dict(primary[0])]
    changed = [dict(primary[0], judge_id="b", record_text="other")]
    assert "same judge" in judgments.overlap_errors(primary, same_judge)[0]
    assert "something else" in judgments.overlap_errors(primary, changed)[0]


# Fails on: an unseeded sample, one that depends on file order, or a share rounded down.
def test_the_sample_is_seeded_and_rounded_up():
    """Check that the sample depends on the seed only and rounds up."""
    primary = judgments.load(EXAMPLES / "valid.jsonl")
    first = judgments.sample_ids(primary, 0.25, 1)
    assert len(first) == 3
    assert judgments.sample_ids(list(reversed(primary)), 0.25, 1) == first
    others = {tuple(judgments.sample_ids(primary, 0.25, seed)) for seed in range(2, 8)}
    assert others != {tuple(first)}


# Fails on: a draw of no pair, or of more pairs than there are, taken as a batch.
@pytest.mark.parametrize("size", [0, 99])
def test_a_draw_that_is_not_possible_is_refused(size):
    """Check a size of 0 and one above the number of pairs."""
    primary = judgments.load(EXAMPLES / "valid.jsonl")
    with pytest.raises(ValueError, match=f"cannot draw {size} of"):
        judgments.draw_ids(primary, size, 1)


# Fails on: a label below five, a share out of proportion, or a draw by file order.
@pytest.mark.parametrize(
    ("given", "size", "wanted"),
    [
        (
            {"relevant": 100, "near_match": 77, "irrelevant": 3},
            150,
            {"relevant": 83, "near_match": 64, "irrelevant": 3},
        ),
        ({"relevant": 170, "near_match": 10}, 30, {"relevant": 25, "near_match": 5}),
    ],
)
def test_the_draw_by_label_holds_the_shares_and_the_minimum(given, size, wanted):
    """Check a label with three pairs and one that the minimum lifts."""
    labels = [label for label, number in given.items() for _ in range(number)]
    pairs = [{"pair_id": f"p{n:03d}", "label": x} for n, x in enumerate(labels)]
    drawn = judgments.draw_ids(pairs, size, 51, 5)
    of = {pair["pair_id"]: pair["label"] for pair in pairs}
    assert Counter(of[i] for i in drawn) == wanted
    assert judgments.draw_ids(pairs[::-1], size, 51, 5) == drawn


# Fails on: a second-file pair outside the primary batch taken as overlap.
def test_a_second_pair_not_in_the_primary_batch_is_refused():
    """Check that a second-file pair id missing from the primary file is refused."""
    primary = judgments.load(EXAMPLES / "valid.jsonl")
    second = judgments.load(EXAMPLES / "valid_second.jsonl")
    outside = [*second, dict(second[0], pair_id="p999")]
    assert judgments.second_errors(primary, outside) == [
        "p999: not in the primary file"
    ]


# Fails on: a second judge on another prompt taken as the same batch.
def test_a_second_file_on_another_prompt_is_refused():
    """Check that a second file naming another prompt hash is refused."""
    primary = judgments.load(EXAMPLES / "valid.jsonl")
    second = judgments.load(EXAMPLES / "valid_second.jsonl")
    other = [dict(second[0], prompt_sha256="1" * 64), *second[1:]]
    assert judgments.second_errors(primary, other) == [
        "p001: another prompt than the primary"
    ]


# Fails on: a second judge who labelled a part of the batch only.
def test_a_second_file_must_cover_every_pair():
    """Check that a second file that leaves out pairs is refused with the count."""
    primary = judgments.load(EXAMPLES / "valid.jsonl")
    second = judgments.load(EXAMPLES / "valid_second.jsonl")
    assert judgments.second_errors(primary, second[1:]) == [
        "1 of 10 pairs are not in the second file, the first is p001"
    ]
    assert judgments.second_errors(primary, second[:2]) == [
        "8 of 10 pairs are not in the second file, the first is p003"
    ]


# Fails on: one file mixing prompts, or a prompt that is not a sha256.
def test_a_file_has_one_prompt_hash_in_lowercase_hex():
    """Check that a file mixes no prompts and holds only a sha256 prompt hash."""
    primary = judgments.load(EXAMPLES / "valid.jsonl")
    mixed = as_line(primary[0]) + as_line(dict(primary[1], prompt_sha256="1" * 64))
    assert "the file has more than one prompt_sha256" in judgments.parse(mixed)[1]
    upper = as_line(dict(primary[0], prompt_sha256="A" * 64))
    assert "64 lowercase hex" in judgments.parse(upper)[1][0]


# Fails on: a second-file row that carries the primary's label accepted.
@pytest.mark.parametrize("field", ["primary_label", "shown_label"])
def test_a_row_carrying_a_label_field_is_refused(field):
    """Check that a row with an extra label field is refused as an unknown field."""
    primary = judgments.load(EXAMPLES / "valid.jsonl")
    row = dict(primary[0], judge_id="synthetic-judge-b", **{field: "relevant"})
    pairs, errors = judgments.parse(as_line(row))
    assert pairs == []
    assert errors == [f"line 1: unknown field {field}"]


# Fails on: a lone surrogate let through to the seeded hash.
@pytest.mark.parametrize(("name", "expected"), TS_REFUSED)
def test_a_lone_surrogate_is_refused_at_load(name, expected):
    """Check that a lone surrogate gives text_not_scalar and no encode error."""
    with pytest.raises(ValueError) as caught:
        judgments.load(EXAMPLES / f"{name}.jsonl")
    assert expected in str(caught.value)
    assert not isinstance(caught.value, UnicodeError)


# Fails on: a valid surrogate pair escape refused, or the ranking breaking on it.
def test_a_valid_pair_escape_loads_and_ranks():
    """Check that an escaped surrogate pair loads as one character and ranks."""
    pairs = judgments.load(EXAMPLES / f"{TS_LOADS}.jsonl")
    assert pairs[0]["source_id"] == chr(0x1F600)
    scores = {pair["pair_id"]: 0.5 for pair in pairs}
    ranked = ranking.rank_pairs(pairs, scores, seed=1)
    assert sorted(pair["pair_id"] for pair in ranked) == ["p001", "p002"]


# Fails on: a raw surrogate or any other non-ASCII byte in a surrogate fixture.
@pytest.mark.parametrize("name", [name for name, _ in TS_REFUSED] + [TS_LOADS])
def test_each_surrogate_fixture_is_ascii_throughout(name):
    """Check that the whole fixture file, read as bytes, is ASCII."""
    assert (EXAMPLES / f"{name}.jsonl").read_bytes().isascii()
