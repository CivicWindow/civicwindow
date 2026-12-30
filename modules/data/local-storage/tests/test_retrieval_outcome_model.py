"""Test retrieval_outcome_model.py (draft, never run).

A green test here shows only that the stated rules behave as the cases say, and
that the Kotlin text names the same outcomes and refusal rules. It says nothing
about SQL, Room or whether the Kotlin compiles.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

MODULE_NAME = "retrieval_outcome_model"
MODULE_DIR = Path(__file__).resolve().parent.parent
MODEL_PATH = MODULE_DIR / "retrieval_outcome_model.py"
KOTLIN_PATH = (
    MODULE_DIR / "src/main/kotlin/org/civicwindow/data/localstorage/RetrievalLog.kt"
)

_spec = importlib.util.spec_from_file_location(MODULE_NAME, MODEL_PATH)
assert _spec is not None
assert _spec.loader is not None
model = importlib.util.module_from_spec(_spec)
sys.modules[MODULE_NAME] = model
_spec.loader.exec_module(model)

SOURCE = "examplesource"
OTHER = "othersource"


def at(hour):
    """Return a made-up time at the given hour."""
    return f"2026-12-01T{hour:02d}:00:00Z"


def event(outcome, hour=1, source=SOURCE, **fields):
    """Build one event."""
    return model.FetchEvent(source, at(hour), outcome, **fields)


def record(source_id="1", title=None, municipality="Example City"):
    """Build one record."""
    return model.Record(municipality, source_id, title)


def succeed(store, hour=1, source_id="1"):
    """Store a successful retrieval of one record."""
    success = event(model.SUCCESS, hour, record_count=1)
    return store.store_retrieval(success, [record(source_id)])


def status(store, hour=12, threshold=86400):
    """Return the source's status."""
    return store.source_status(SOURCE, at(hour), threshold)


def refusal(call, *args):
    """Return the rule that refuses the call."""
    with pytest.raises(model.RefusedError) as caught:
        call(*args)
    return caught.value.rule


def test_each_outcome_is_written_and_read_back():
    """Check that the four outcomes stay distinct."""
    store = model.Store()
    succeed(store)
    store.record_outcome(event(model.EMPTY_SUCCESS, 2))
    store.record_outcome(event(model.FAILED, 3, failure_class="timeout"))
    store.record_outcome(event(model.MISSING_MODEL, 4))
    outcomes = [e.outcome for e in store.list_outcomes(SOURCE)]
    assert outcomes == list(model.OUTCOMES)


@pytest.mark.parametrize(
    ("outcome", "fields", "rule"),
    [
        ("SUCCESS", {}, "SUCCESS_WITHOUT_RECORDS"),
        (
            "SUCCESS",
            {"record_count": 1, "failure_class": "x"},
            "SUCCESS_WITH_FAILURE_CLASS",
        ),
        ("EMPTY_SUCCESS", {"record_count": 1}, "EMPTY_SUCCESS_WITH_COUNTS"),
        ("EMPTY_SUCCESS", {"rejected_count": 1}, "EMPTY_SUCCESS_WITH_COUNTS"),
        ("EMPTY_SUCCESS", {"failure_class": "x"}, "EMPTY_SUCCESS_WITH_FAILURE_CLASS"),
        ("FAILED", {}, "FAILED_WITHOUT_FAILURE_CLASS"),
        ("FAILED", {"failure_class": " "}, "FAILED_WITHOUT_FAILURE_CLASS"),
        ("MISSING_MODEL", {"record_count": 1}, "MISSING_MODEL_WITH_COUNTS"),
        ("MISSING_MODEL", {"failure_class": "x"}, "MISSING_MODEL_WITH_FAILURE_CLASS"),
        ("FAILED", {"record_count": -1, "failure_class": "x"}, "NEGATIVE_COUNT"),
    ],
)
def test_refused_combinations_are_named(outcome, fields, rule):
    """Check that each refused combination names its rule and writes nothing."""
    store = model.Store()
    assert refusal(store.record_outcome, event(outcome, **fields)) == rule
    assert store.list_outcomes(SOURCE) == []


def test_blank_source_and_bad_time_are_refused():
    """Check the source key and the time form."""
    blank = event(model.EMPTY_SUCCESS, source=" ")
    assert refusal(model.validate, blank) == "BLANK_SOURCE_KEY"
    for value in ("2026-12-01", "2026-02-30T00:00:00Z", "2026-12-01T24:00:00Z"):
        bad = model.FetchEvent(SOURCE, value, model.EMPTY_SUCCESS)
        assert refusal(model.validate, bad) == "BAD_TIME"


def test_counts_are_tied_to_the_records():
    """Check the three ways a count or an identifier could disagree."""
    store = model.Store()
    one = event(model.SUCCESS, record_count=1)
    assert refusal(store.record_outcome, one) == "RECORDS_REQUIRE_STORE_RETRIEVAL"
    two = [record("1"), record("2")]
    assert refusal(store.store_retrieval, one, two) == "RECORD_COUNT_MISMATCH"
    carried = model.Record("Example City", "1", fetch_event_id=7)
    rule = "CALLER_SET_FETCH_EVENT_ID"
    assert refusal(store.store_retrieval, one, [carried]) == rule
    assert refusal(store.store_record, carried) == rule
    assert store.list_outcomes(SOURCE) == []
    assert store.list_records() == []


def test_failure_after_success_keeps_last_success_and_records():
    """Check that a failure moves the last attempt only."""
    store = model.Store()
    succeed(store)
    before = store.list_records()
    store.record_outcome(event(model.FAILED, 2, failure_class="timeout"))
    assert store.last_success(SOURCE) == at(1)
    assert status(store).last_attempt.finished_at == at(2)
    assert store.list_records() == before


def test_missing_model_changes_neither_attempt_nor_success():
    """Check that a missing model is not a retrieval attempt."""
    store = model.Store()
    succeed(store)
    store.record_outcome(event(model.MISSING_MODEL, 2))
    assert store.last_success(SOURCE) == at(1)
    assert status(store).last_attempt.finished_at == at(1)
    assert status(store).model_missing_since == at(2)
    store.record_outcome(event(model.FAILED, 3, failure_class="timeout"))
    assert status(store).model_missing_since is None


def test_empty_answer_with_no_earlier_records_is_a_success():
    """Check that a source that never gave a record is not suspect."""
    store = model.Store()
    store.record_outcome(event(model.EMPTY_SUCCESS))
    assert store.last_success(SOURCE) == at(1)
    assert status(store).suspect_empty_since is None


def test_empty_answer_after_records_is_suspect_until_a_success():
    """Check the suspect state, its first time and how it clears."""
    store = model.Store()
    succeed(store)
    store.record_outcome(event(model.EMPTY_SUCCESS, 2))
    store.record_outcome(event(model.EMPTY_SUCCESS, 3))
    assert store.last_success(SOURCE) == at(1)
    assert status(store).suspect_empty_since == at(2)
    succeed(store, 4, "2")
    assert status(store).suspect_empty_since is None
    assert store.last_success(SOURCE) == at(4)


def test_never_succeeded_and_the_stale_threshold():
    """Check stale below, at and above the threshold."""
    store = model.Store()
    assert status(store).freshness == model.NEVER_SUCCEEDED
    succeed(store)
    assert status(store, 2, 3601).freshness == model.FRESH
    assert status(store, 2, 3600).freshness == model.FRESH
    assert status(store, 2, 3599).freshness == model.STALE
    assert refusal(status, store, 2, -1) == "NEGATIVE_THRESHOLD"


def test_two_sources_never_mix():
    """Check that one source's events do not affect another's."""
    store = model.Store()
    succeed(store)
    store.record_outcome(event(model.EMPTY_SUCCESS, 2, source=OTHER))
    assert store.last_success(OTHER) == at(2)
    assert store.last_success(SOURCE) == at(1)
    assert len(store.list_outcomes(OTHER)) == 1


def test_record_source_is_reachable_from_both_read_paths():
    """Check the identifier through every read, with and without an item."""
    store = model.Store()
    both = event(model.SUCCESS, record_count=2)
    event_id = store.store_retrieval(both, [record("1", "with item"), record("2")])
    for read in (
        store.list_records(),
        store.filter_records(),
        store.filter_records("Example City"),
    ):
        assert [r.fetch_event_id for r in read] == [event_id, event_id]
    assert store.source_key_of_event(event_id) == SOURCE
    assert store.source_key_of_event(None) is None
    assert store.source_key_of_event(event_id + 1) is None


def test_failing_record_leaves_neither_event_nor_records():
    """Check that a retrieval is written whole or not at all."""
    store = model.Store()
    both = event(model.SUCCESS, record_count=2)
    with pytest.raises(ValueError, match="source_id"):
        store.store_retrieval(both, [record("1"), record("")])
    assert store.list_outcomes(SOURCE) == []
    assert store.list_records() == []


def test_delete_all_removes_outcomes_and_records():
    """Check that delete-all leaves nothing."""
    store = model.Store()
    succeed(store)
    store.delete_all()
    assert store.list_outcomes(SOURCE) == []
    assert store.list_records() == []
    assert store.last_success(SOURCE) is None


def enum_names(text, name):
    """Return the constant names of an enum in a Kotlin text."""
    found = re.search(rf"enum class {name} \{{(.*?)\}}", text, re.DOTALL)
    assert found is not None
    return tuple(
        re.findall(r"^\s*([A-Z_]+)\s*(?:[,;]|$)", found.group(1), re.MULTILINE)
    )


def kotlin_enum(name):
    """Return the constant names of an enum in RetrievalLog.kt."""
    return enum_names(KOTLIN_PATH.read_text(encoding="utf-8"), name)


@pytest.mark.parametrize("ending", ["", ",", ";", ";\n\n    fun isOne() = this == ONE"])
def test_enum_names_are_read_with_every_ending(ending):
    """Check that a last constant is read whatever follows it."""
    text = f"enum class Made {{\n    ONE,\n    TWO_B{ending}\n}}\n"
    assert enum_names(text, "Made") == ("ONE", "TWO_B")


def test_kotlin_names_the_same_outcomes_and_rules():
    """Check the enum names in the Kotlin text against the model's."""
    assert kotlin_enum("RetrievalOutcome") == model.OUTCOMES
    assert kotlin_enum("FetchRule") == model.RULES
    freshness = (model.NEVER_SUCCEEDED, model.FRESH, model.STALE)
    assert kotlin_enum("Freshness") == freshness
