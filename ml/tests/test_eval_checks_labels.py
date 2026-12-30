"""H-2: the held-out gate and the label error, on made-up pairs."""

from datetime import UTC, datetime

import pytest

from ml.evaluation import checks
from ml.evaluation.checks import CheckError

TOPICS = ["housing", "taxes", "schools"]


def held_pairs(count: int = 100) -> list[tuple[str, str]]:
    """Return made-up (client, id) pairs."""
    return [("c", f"r{n:03d}") for n in range(count)]


def owner_rows(pairs: list) -> list[dict]:
    """Return one complete owner row for each pair."""
    return [
        {
            "client": client,
            "id": record_id,
            "blind_labels": ["taxes"],
            "settled_labels": ["taxes"],
            "reviewed_at": "2026-12-23T20:00:00Z",
            "differed": False,
        }
        for client, record_id in pairs
    ]


def test_a_complete_review_returns_each_pairs_labels_and_time() -> None:
    """Check what the gate hands on: two label sets and the time of the review."""
    pairs = held_pairs()
    records = checks.h2_held_out_gate(pairs, owner_rows(pairs), TOPICS)
    assert set(records) == set(pairs)
    first = records[pairs[0]]
    assert first["blind"] == first["settled"] == frozenset({"taxes"})
    assert first["reviewed"] == datetime(2026, 12, 23, 20, tzinfo=UTC)
    assert first["differed"] is False


def test_an_empty_list_is_the_answer_no_topic() -> None:
    """Check that an empty list is an answer and not a missing label."""
    pairs = held_pairs()
    rows = owner_rows(pairs)
    rows[0]["blind_labels"] = []
    records = checks.h2_held_out_gate(pairs, rows, TOPICS)
    assert records[pairs[0]]["blind"] == frozenset()


def test_the_same_id_of_two_clients_is_two_records() -> None:
    """Check that a record is found by client and id together."""
    pairs = [("c1", f"r{n:02d}") for n in range(50)]
    pairs += [("c2", f"r{n:02d}") for n in range(50)]
    records = checks.h2_held_out_gate(pairs, owner_rows(pairs), TOPICS)
    assert len(records) == 100


def test_the_gates_message_gives_counts_and_no_id() -> None:
    """Check that a refusal names no record."""
    pairs = held_pairs()
    with pytest.raises(CheckError) as caught:
        checks.h2_held_out_gate(pairs, owner_rows(pairs)[:98], TOPICS)
    assert "2 record(s) missing" in caught.value.message
    assert "r0" not in caught.value.message


def test_the_gate_itself_refuses_99_held_out_records() -> None:
    """Check the gate's own count, which the harness now makes before it."""
    pairs = held_pairs(99)
    with pytest.raises(CheckError, match="holds 99 held-out records, not 100"):
        checks.h2_held_out_gate(pairs, owner_rows(pairs), TOPICS)


def reviewed(blind: list, settled: list, differed: bool = False) -> dict:
    """Return the gate's record for one pair."""
    sets = {"blind": frozenset(blind), "settled": frozenset(settled)}
    return sets | {"differed": differed}


def test_the_label_error_gives_the_rate_and_its_bounds() -> None:
    """Check 4 differing records of 100: the 95% Wilson interval."""
    estimate = checks.h2_label_error(100, 4)
    assert (estimate["n"], estimate["errors"]) == (100, 4)
    assert estimate["rate"] == pytest.approx(0.04)
    bounds = (estimate["low"], estimate["upper"])
    assert bounds == pytest.approx((0.0157, 0.0984), abs=5e-4)


def test_a_label_error_above_10_percent_is_only_reported() -> None:
    """Check 5 differing records of 100: the estimate is returned."""
    estimate = checks.h2_label_error(100, 5)
    assert (estimate["n"], estimate["errors"]) == (100, 5)
    assert estimate["upper"] > 0.10


def one_differing() -> dict:
    """Return the gate's records with one blind answer unlike what was settled."""
    records = {pair: reviewed(["taxes"], ["taxes"]) for pair in held_pairs()}
    records[("c", "r000")] = reviewed([], ["taxes"], differed=True)
    return records


def test_a_settled_file_that_fits_the_owners_file_passes() -> None:
    """Check that a record settled for the blind answer is listed like the others."""
    records = one_differing()
    records[("c", "r001")] = reviewed(["taxes"], ["taxes"], differed=True)
    checks.h2_settled_rows(records, [("c", "r000"), ("c", "r001")])


@pytest.mark.parametrize(
    ("rows", "words"),
    [
        ([], "1 record(s) without a row"),
        ([("c", "r000"), ("c", "r001")], "1 row(s) for a record not marked"),
        ([("c", "r000"), ("c", "r999")], "1 row(s) not held out"),
    ],
)
def test_a_settled_file_that_does_not_fit_is_refused(rows, words) -> None:
    """Check both misfits, each with counts and no id."""
    with pytest.raises(CheckError) as caught:
        checks.h2_settled_rows(one_differing(), rows)
    assert words in caught.value.message
    assert "r0" not in caught.value.message
    assert "r999" not in caught.value.message


def test_settled_labels_that_are_not_in_the_label_file_are_refused() -> None:
    """Check that a stale owner's file or label file stops the round with a count."""
    records = {pair: reviewed(["taxes"], ["taxes"]) for pair in held_pairs()}
    file_labels = {pair: frozenset({"taxes"}) for pair in records}
    checks.h2_settled_in_labels(records, file_labels)
    records[("c", "r000")] = reviewed(["taxes"], [])
    with pytest.raises(CheckError) as caught:
        checks.h2_settled_in_labels(records, file_labels)
    assert "1 held-out record(s)" in caught.value.message
    assert "r000" not in caught.value.message
