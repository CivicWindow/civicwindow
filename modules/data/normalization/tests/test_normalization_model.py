"""Test normalization_model.py (draft, never run).

A green test here shows only that the stated rules agree with the cases and
fixtures, and that the Kotlin text and the L327 schema carry the same patterns.
It says nothing about SQL, Room or whether the Kotlin compiles.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

MODULE_NAME = "normalization_model"
MODULE_DIR = Path(__file__).resolve().parent.parent
MODEL_PATH = MODULE_DIR / "normalization_model.py"
SCHEMA_RELATIVE = Path("schemas/civic_record/civic_record.schema.json")
KOTLIN_PATH = (
    MODULE_DIR / "src/main/kotlin/org/civicwindow/data/normalization/Normalizer.kt"
)

_spec = importlib.util.spec_from_file_location(MODULE_NAME, MODEL_PATH)
assert _spec is not None
assert _spec.loader is not None
model = importlib.util.module_from_spec(_spec)
sys.modules[MODULE_NAME] = model
_spec.loader.exec_module(model)


def fixture(name):
    """Read one fixture file."""
    text = (MODULE_DIR / "fixtures" / name).read_text(encoding="utf-8")
    return json.loads(text)


CASES = fixture("normalization_cases.json")
VECTORS = fixture("normalization_hash_vectors.json")["vectors"]


def record(source_id="556", **fields):
    """Build one made-up record."""
    value = {
        "municipality": "Example City",
        "source_id": source_id,
        "source_link": f"https://example.invalid/api/matters/{source_id}",
        "retrieved_at": "2026-12-01T10:00:00Z",
        "title": "A title",
    }
    value.update(fields)
    return value


def result(records, failure_class=None, hour=10, **fields):
    """Build one connector result."""
    value = {
        "source_key": "examplesource",
        "jurisdiction_name": "Example City",
        "finished_at": f"2026-12-01T{hour:02d}:00:00Z",
        "records": records,
        "failure_class": failure_class,
    }
    value.update(fields)
    return value


@pytest.mark.parametrize("vector", VECTORS, ids=lambda v: v["name"])
def test_hash_vectors(vector):
    """Check the preimage text and its digest."""
    assert model.preimage(vector["record"]) == vector["preimage"].encode("utf-8")
    assert model.content_hash(vector["record"]) == vector["sha256"]


@pytest.mark.parametrize("case", CASES["cases"], ids=lambda c: c["name"])
def test_outcome_table(case):
    """Check each row of the outcome table."""
    records = [CASES["records"][name] for name in case["records"]]
    planned = model.plan(result(records, case["failure_class"]))
    assert planned.event["outcome"] == case["outcome"]
    assert planned.event["failure_class"] == case["class"]
    assert planned.event["record_count"] == case["accepted"]
    assert planned.event["rejected_count"] == case["rejected"]
    assert len(planned.records) == case["accepted"]


def test_link_and_supplied_hash_are_kept():
    """Check that the link and a supplied hash pass through unchanged."""
    supplied = "a" * 64
    store = model.Store()
    model.normalize(store, result([record(content_hash=supplied)]))
    stored = store.list_records()[0]
    assert stored["source_link"] == "https://example.invalid/api/matters/556"
    assert stored["content_hash"] == supplied


def test_identical_inputs_give_one_record_and_keep_the_first_event():
    """Check insert-if-absent, the counts and both read paths."""
    store = model.Store()
    first_id, first, _ = model.normalize(store, result([record()]))
    later = record(retrieved_at="2026-12-02T10:00:00Z")
    _, second, _ = model.normalize(store, result([later], hour=11))
    assert first.event["record_count"] == 1
    assert second.event["record_count"] == 1
    listed = store.list_records()
    assert len(listed) == 1
    assert listed[0]["fetch_event_id"] == first_id
    assert listed[0]["retrieved_at"] == "2026-12-01T10:00:00Z"
    assert store.filter_records("Example City") == listed
    assert store.filter_records() == listed


def test_identical_records_in_one_result_give_one_record():
    """Check that a repeat inside one result is counted but stored once."""
    store = model.Store()
    _, planned, _ = model.normalize(store, result([record(), record()]))
    assert planned.event["record_count"] == 2
    assert len(store.list_records()) == 1


def test_same_id_with_changed_text_gives_two_records():
    """Check that a changed hash adds a record."""
    store = model.Store()
    model.normalize(store, result([record()]))
    model.normalize(store, result([record(title="Another title")], hour=11))
    listed = store.list_records()
    assert len(listed) == 2
    assert len({r["content_hash"] for r in listed}) == 2


@pytest.mark.parametrize(
    ("name", "bad"),
    [
        ("municipality", " x"),
        ("source_id", "5 6"),
        ("source_link", "http://example.invalid/a"),
        ("retrieved_at", "2026-12-01"),
    ],
)
def test_each_required_field_missing_or_malformed(name, bad):
    """Check that each required field is refused by name."""
    missing = record()
    del missing[name]
    assert model.rejection_reason(missing, "Example City") == f"missing_{name}"
    malformed = record(**{name: bad})
    assert model.rejection_reason(malformed, "Example City") == f"bad_{name}"


def test_wrong_jurisdiction_is_refused():
    """Check that another jurisdiction's record is refused."""
    other = record(municipality="Other City")
    planned = model.plan(result([other]))
    assert planned.rejections == [(0, "556", model.WRONG_JURISDICTION)]


def test_rejection_shows_no_invalid_source_id():
    """Check that a refused record carries no content."""
    planned = model.plan(result([record("5 6")]))
    assert planned.rejections == [(0, None, "bad_source_id")]


def test_missing_kind_is_filled_and_a_present_kind_is_kept():
    """Check the jurisdiction kind rule."""
    records = [record("1"), record("2", jurisdiction_kind="county")]
    planned = model.plan(result(records, jurisdiction_kind="municipal"))
    kinds = [r["jurisdiction_kind"] for r in planned.records]
    assert kinds == ["municipal", "county"]


def test_failed_insert_leaves_no_records_and_records_storage_error():
    """Check that records and outcome are written together or not at all."""
    store = model.Store(fail_on="2")
    _, _, error = model.normalize(store, result([record("1"), record("2")]))
    assert error is not None
    assert store.list_records() == []
    assert len(store.events) == 1
    assert store.events[0]["failure_class"] == model.STORAGE_ERROR
    assert store.events[0]["record_count"] == 0


def test_when_both_writes_fail_the_first_error_reaches_the_caller():
    """Check that nothing is swallowed."""
    store = model.Store(fail_on="556")
    store.fail_outcomes = True
    with pytest.raises(RuntimeError, match="insert failed"):
        model.normalize(store, result([record()]))
    assert store.events == []


def test_fields_without_a_column_are_reported_and_not_stored():
    """Check the report of the three unmapped fields."""
    full = record(
        official_page_link="https://example.invalid/page",
        body_name="A body",
        meeting_date="2026-12-01",
    )
    planned = model.plan(result([full]))
    assert planned.fields_not_stored == sorted(model.NOT_STORED_FIELDS)
    assert not set(model.NOT_STORED_FIELDS) & set(planned.records[0])


def schema_path():
    """Return the L327 schema above this module, or None."""
    for folder in MODULE_DIR.parents:
        if (folder / SCHEMA_RELATIVE).is_file():
            return folder / SCHEMA_RELATIVE
    return None


def test_patterns_agree_with_the_schema():
    """Check the model's patterns against the L327 schema."""
    path = schema_path()
    if path is None:
        pytest.skip("the L327 schema is not above the module: not landed")
    schema = json.loads(path.read_text(encoding="utf-8"))
    found = {k: v["pattern"] for k, v in schema["properties"].items()}
    assert found == {k: f"^{v}$" for k, v in model.PATTERNS.items()}
    assert tuple(schema["required"]) == model.REQUIRED_FIELDS


def test_kotlin_text_carries_the_same_patterns_and_classes():
    """Check the patterns and class names in Normalizer.kt as text."""
    text = KOTLIN_PATH.read_text(encoding="utf-8")
    for pattern in model.KOTLIN_PATTERNS.values():
        assert f'Regex("""{pattern}""")' in text
    for name in model.TRANSPORT_CLASSES:
        assert f'"{name}"' in text


def test_kotlin_constants_are_in_the_source():
    """Check each Kotlin constant, and its text, in the Kotlin source."""
    text = KOTLIN_PATH.read_text(encoding="utf-8")
    for name, value in model.KOTLIN_CONSTANTS.items():
        assert f"private const val {name} =" in text
        assert f'"""{value}"""' in text


PROBES = [
    "AB 1",
    "7.a",
    "AB",
    "AB  1",
    " AB",
    "AB ",
    "AB\u00a01",
    "AB\x1f1",
    "AB\t1",
    "",
    "A" + " A" * 10_000,
]


def test_kotlin_forms_accept_what_the_model_accepts():
    """Check that each differing Kotlin form answers as the model's form does."""
    differing = [
        name
        for name, value in model.KOTLIN_PATTERNS.items()
        if value != model.PATTERNS[name]
    ]
    assert differing == ["item_identifier"]
    for name in differing:
        kotlin = re.compile(model.expand_kotlin(model.KOTLIN_PATTERNS[name]))
        python = re.compile(model.PATTERNS[name])
        for probe in PROBES:
            same = bool(kotlin.fullmatch(probe)) == bool(python.fullmatch(probe))
            assert same, (name, probe[:20])
    long_probe = "A" + " A" * 10_000
    kotlin_item = model.expand_kotlin(model.KOTLIN_PATTERNS["item_identifier"])
    assert re.fullmatch(kotlin_item, long_probe) is not None


def test_item_id_char_is_the_complement_of_python_whitespace():
    r"""Check every code point: in the class exactly when Python's \s refuses it."""
    char_class = re.compile(model.KOTLIN_CONSTANTS["ITEM_ID_CHAR"])
    python_space = re.compile(r"\s")
    differing = []
    for code in range(0x110000):
        c = chr(code)
        in_class = char_class.fullmatch(c) is not None
        is_space = python_space.fullmatch(c) is not None
        if in_class == is_space:
            differing.append(f"U+{code:04X}")
    assert differing == []


def test_item_identifier_with_one_inner_space_is_accepted():
    """The identifier passes as written."""
    value = record(item_identifier="AB 1")
    assert model.rejection_reason(value, "Example City") is None
    assert model.plan(result([value])).records[0]["item_identifier"] == "AB 1"


@pytest.mark.parametrize(
    "identifier",
    [
        "AB  1",
        " AB1",
        "AB1 ",
        "AB\t1",
        "AB" + chr(0xA0) + "1",
        "AB" + chr(0x1F) + "1",
        "AB 1\n",
    ],
)
def test_item_identifier_takes_only_single_inner_spaces(identifier):
    """Every other space is refused."""
    value = record(item_identifier=identifier)
    assert model.rejection_reason(value, "Example City") == "bad_item_identifier"
