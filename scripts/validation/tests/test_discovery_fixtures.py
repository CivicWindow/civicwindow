# Enforcement: pytest runs this file and Ruff checks it, both in the Python job of CI.
"""Tests for the made-up discovery fixtures in ``tests/fixtures/discovery``.

Each test fails under the defect it names. The checker of civic records and the one of
model results are loaded by their paths, so the tests do not depend on how pytest sets
up imports.
"""

import importlib.util
import json
import re
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "tests" / "fixtures" / "discovery"
SCHEMA = ROOT / "schemas" / "civic_record" / "civic_record.schema.json"
TAXONOMY = ROOT / "ml" / "taxonomy" / "civic-topics-v1.md"


def load_checker(path: Path) -> ModuleType:
    """Load one checker by its path."""
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


records_checker = load_checker(ROOT / "connectors" / "check_civic_record.py")
results_checker = load_checker(ROOT / "schemas" / "ml_result" / "check_ml_result.py")


def read(name: str) -> object:
    """Return the JSON value of one fixture file."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def label_ids() -> set[str]:
    """Return the topic ids of the table in the taxonomy file."""
    text = TAXONOMY.read_text(encoding="utf-8")
    return set(re.findall(r"^\| `([a-z_]+)` \|", text, re.MULTILINE))


def model_results() -> list[tuple[str, dict]]:
    """Return every model result of the fixtures, each with its kind."""
    found = [("classifier", result) for result in read("classifier_results.json")]
    for name in ("matcher_result.json", "matcher_result_failed.json"):
        found.append(("matcher", read(name)))
    return found


def test_there_are_twenty_records_with_different_ids() -> None:
    """Fail when a record is missing or two records share an id."""
    ids = [entry["id"] for entry in read("records.json")]
    assert len(ids) == 20
    assert len(set(ids)) == 20


def test_every_record_passes_the_record_checker() -> None:
    """Fail when a record breaks the civic record schema."""
    schema = records_checker.load_json(SCHEMA)
    for entry in read("records.json"):
        assert records_checker.check_record(schema, entry["record"]) == [], entry["id"]


def test_every_result_passes_the_result_checker() -> None:
    """Fail when a model result breaks the ML result contract."""
    labels = label_ids()
    assert len(labels) == 13
    for kind, result in model_results():
        assert results_checker.check(result, kind, labels) == [], result


def test_every_record_a_result_names_is_a_fixture_record() -> None:
    """Fail when a result names a record that the fixtures do not hold."""
    ids = {entry["id"] for entry in read("records.json")}
    named = {result["record"]["id"] for result in read("classifier_results.json")}
    named |= {match["record"]["id"] for match in read("matcher_result.json")["matches"]}
    assert named
    assert named <= ids
