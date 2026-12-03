"""Test check_filter_spec.py (draft, never run).

Each test builds a small module folder in a temporary directory, so the tests do
not depend on the real module files, except the last one, which checks the
landed module and is skipped when the fixtures are not found next to the check.

A green test here shows only that the check fails for the property it is named
after. It says nothing about SQL, Room or whether the Kotlin compiles.

CHECK_PATH below is the one line that names where the check sits.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest

MODULE_NAME = "check_filter_spec"
CHECK_PATH = Path(__file__).resolve().parent.parent / "check_filter_spec.py"

_spec = importlib.util.spec_from_file_location(MODULE_NAME, CHECK_PATH)
assert _spec is not None
assert _spec.loader is not None
check = importlib.util.module_from_spec(_spec)
sys.modules[MODULE_NAME] = check
_spec.loader.exec_module(check)


def table(name, *columns):
    """Build one table entry of the column map."""
    return {"table": name, "columns": [{"column": c} for c in columns]}


COLUMN_MAP = {
    "tables": [
        table("jurisdiction", "id", "name", "kind"),
        table(
            "source_artifact",
            "id",
            "jurisdiction_id",
            "source_id",
            "source_url",
            "retrieved_at",
            "content_hash",
        ),
        table(
            "agenda_item",
            "id",
            "source_artifact_id",
            "item_identifier",
            "title",
            "text",
        ),
    ]
}


def rec(municipality, source_id):
    """Build one synthetic fixture record."""
    return {
        "synthetic": True,
        "municipality": municipality,
        "source_id": source_id,
        "source_link": f"https://example.invalid/{source_id}",
    }


def case(name, jurisdiction, expected):
    """Build one fixture case."""
    return {
        "name": name,
        "filter": {"jurisdiction_name": jurisdiction},
        "expected_source_ids": expected,
    }


FIXTURES = {
    "records": [
        rec("Alpha Town", "A-1"),
        rec("Beta City", "B-1"),
        rec("Alpha Town", "A-2"),
    ],
    "cases": [
        case("alpha", "Alpha Town", ["A-1", "A-2"]),
        case("beta", "Beta City", ["B-1"]),
        case("unknown", "Nowhere", []),
        case("all", None, ["A-1", "B-1", "A-2"]),
    ],
}

QUERY = """
        SELECT j.name AS municipality, sa.source_id AS source_id, ai.title AS title
        FROM source_artifact AS sa
        JOIN jurisdiction AS j ON j.id = sa.jurisdiction_id
        LEFT JOIN agenda_item AS ai ON ai.source_artifact_id = sa.id
        WHERE (:jurisdictionName IS NULL OR j.name = :jurisdictionName)
        ORDER BY sa.id, ai.id
"""

DAO_HEAD = "package x\n@Dao\nabstract class FilterDao {\n"
DAO_TAIL = '""")\n    abstract suspend fun f()\n}\n'


def dao_text(query):
    """Return a FilterDao.kt text that holds the given query."""
    return DAO_HEAD + '    @Query("""' + query + DAO_TAIL


def build(
    tmp_path: Path,
    fixtures=None,
    column_map=None,
    query=QUERY,
    extra_kt=None,
    dao=None,
) -> Path:
    """Write a module folder with fixtures, a map and Kotlin; return its path."""
    module = tmp_path / "module"
    (module / "fixtures").mkdir(parents=True)
    kotlin = module / check.KOTLIN_RELATIVE
    kotlin.mkdir(parents=True)
    fixtures_value = FIXTURES if fixtures is None else fixtures
    fixtures_path = module / check.FIXTURES_RELATIVE
    fixtures_path.write_text(json.dumps(fixtures_value), encoding="utf-8")
    map_value = COLUMN_MAP if column_map is None else column_map
    (module / check.MAP_NAME).write_text(json.dumps(map_value), encoding="utf-8")
    dao_value = dao_text(query) if dao is None else dao
    (kotlin / "FilterDao.kt").write_text(dao_value, encoding="utf-8")
    for name, text in (extra_kt or {}).items():
        (kotlin / name).write_text(text, encoding="utf-8")
    return module


def problems_for(tmp_path: Path, **kwargs) -> list[str]:
    """Build the module folder and return the check's problems."""
    return check.check_filter_spec(build(tmp_path, **kwargs))


def fixtures_with(change):
    """Return a copy of the fixtures after the given change is applied."""
    value = copy.deepcopy(FIXTURES)
    change(value)
    return value


def has(problems, text):
    """Return True when any problem contains the text."""
    return any(text in problem for problem in problems)


def test_matching_files_pass(tmp_path):
    """Check that matching files give no problem."""
    assert problems_for(tmp_path) == []


def test_model_is_exact_and_case_sensitive():
    """Check that the model matches names exactly and with case."""
    records = FIXTURES["records"]
    alpha = {"jurisdiction_name": "Alpha Town"}
    assert check.model_filter(records, alpha) == ["A-1", "A-2"]
    lower = {"jurisdiction_name": "alpha town"}
    assert check.model_filter(records, lower) == []
    partial = {"jurisdiction_name": "Alpha"}
    assert check.model_filter(records, partial) == []
    unset = {"jurisdiction_name": None}
    assert check.model_filter(records, unset) == ["A-1", "B-1", "A-2"]
    assert check.model_filter(records, {}) == ["A-1", "B-1", "A-2"]


def test_wrong_expected_result_fails(tmp_path):
    """Check that a wrong expected result fails."""
    wrong = ["A-1"]
    fixtures = fixtures_with(lambda f: f["cases"][0].update(expected_source_ids=wrong))
    problems = problems_for(tmp_path, fixtures=fixtures)
    assert has(problems, "case 'alpha'")


def test_wrong_storage_order_fails(tmp_path):
    """Check that a result in the wrong storage order fails."""
    wrong = ["A-1", "A-2", "B-1"]
    fixtures = fixtures_with(lambda f: f["cases"][3].update(expected_source_ids=wrong))
    problems = problems_for(tmp_path, fixtures=fixtures)
    assert has(problems, "case 'all'")


def test_missing_empty_case_fails(tmp_path):
    """Check that fixtures with no empty-result case fail."""
    fixtures = fixtures_with(lambda f: f["cases"].pop(2))
    problems = problems_for(tmp_path, fixtures=fixtures)
    assert has(problems, "no empty-result case")


def test_missing_no_filter_case_fails(tmp_path):
    """Check that fixtures with no no-filter case fail."""
    fixtures = fixtures_with(lambda f: f["cases"].pop(3))
    problems = problems_for(tmp_path, fixtures=fixtures)
    assert has(problems, "no no-filter case")


def test_single_jurisdiction_fails(tmp_path):
    """Check that fixtures with one jurisdiction fail."""

    def change(fixtures):
        fixtures["records"] = [fixtures["records"][0], fixtures["records"][2]]
        fixtures["cases"] = [
            case("unknown", "Nowhere", []),
            case("all", None, ["A-1", "A-2"]),
        ]

    problems = problems_for(tmp_path, fixtures=fixtures_with(change))
    assert has(problems, "fewer than two jurisdictions")


def test_record_not_marked_synthetic_fails(tmp_path):
    """Check that a record not marked synthetic fails."""
    fixtures = fixtures_with(lambda f: f["records"][0].pop("synthetic"))
    problems = problems_for(tmp_path, fixtures=fixtures)
    assert has(problems, "not marked synthetic")


def test_record_with_a_real_looking_host_fails(tmp_path):
    """Check that a record with a non-reserved host fails."""
    link = "https://example.com/a1"
    fixtures = fixtures_with(lambda f: f["records"][0].update(source_link=link))
    problems = problems_for(tmp_path, fixtures=fixtures)
    assert has(problems, ".invalid host")


def test_query_with_an_unmapped_column_fails(tmp_path):
    """Check that a query column missing from the map fails."""
    problems = problems_for(tmp_path, query=QUERY.replace("ai.title", "ai.headline"))
    assert has(problems, "agenda_item.headline")


def test_query_with_an_unmapped_table_fails(tmp_path):
    """Check that a query table missing from the map fails."""
    query = QUERY.replace("JOIN jurisdiction AS j", "JOIN secret_table AS j")
    problems = problems_for(tmp_path, query=query)
    assert has(problems, "secret_table")
    assert has(problems, "not in the column map")


def test_query_with_an_unreadable_alias_fails(tmp_path):
    """Check that a query with an unknown alias fails."""
    query = QUERY.replace("ORDER BY sa.id, ai.id", "ORDER BY zz.id")
    problems = problems_for(tmp_path, query=query)
    assert has(problems, "zz.id")


def test_query_that_writes_fails(tmp_path):
    """Check that a query holding a write keyword fails."""
    query = QUERY + "\n        ; DELETE FROM jurisdiction"
    problems = problems_for(tmp_path, query=query)
    assert has(problems, "write keyword")


def test_two_queries_fail(tmp_path):
    """Check that a DAO with two queries fails."""
    dao = dao_text(QUERY) + '    @Query("""' + QUERY + '""")\n'
    problems = problems_for(tmp_path, dao=dao)
    assert has(problems, "expected exactly one")


def test_unreadable_query_form_fails(tmp_path):
    """Check that a query form the check cannot read fails."""
    dao = DAO_HEAD + "    @Query(SOME_CONSTANT)\n}\n"
    problems = problems_for(tmp_path, dao=dao)
    assert has(problems, "cannot read")


def test_network_import_fails(tmp_path):
    """Check that a network import in a Kotlin source fails."""
    extra = {"Net.kt": "package x\nimport java.net.URL\n"}
    problems = problems_for(tmp_path, extra_kt=extra)
    assert has(problems, "imports a network class")


def test_missing_fixture_file_is_a_problem(tmp_path):
    """Check that a missing fixture file is a problem."""
    module = build(tmp_path)
    (module / check.FIXTURES_RELATIVE).unlink()
    problems = check.check_filter_spec(module)
    assert any(p.startswith("unreadable:") for p in problems)


def test_missing_filter_dao_is_a_problem(tmp_path):
    """Check that a missing FilterDao.kt is a problem."""
    module = build(tmp_path)
    (module / check.KOTLIN_RELATIVE / "FilterDao.kt").unlink()
    problems = check.check_filter_spec(module)
    assert has(problems, "FilterDao.kt not found")


def test_main_returns_one_for_a_problem_and_zero_otherwise(tmp_path, capsys):
    """Check that main returns 0 for a pass and 1 for a problem."""
    good = build(tmp_path / "good")
    assert check.main(["--module", str(good)]) == 0
    assert capsys.readouterr().out.startswith("OK")
    fixtures = fixtures_with(lambda f: f["cases"].pop(2))
    bad = build(tmp_path / "bad", fixtures=fixtures)
    assert check.main(["--module", str(bad)]) == 1
    assert "FAIL" in capsys.readouterr().out


def test_check_writes_nothing(tmp_path):
    """Check that the check leaves the folder as it found it."""
    module = build(tmp_path)
    before = sorted(str(p) for p in tmp_path.rglob("*"))
    check.check_filter_spec(module)
    assert sorted(str(p) for p in tmp_path.rglob("*")) == before


def test_landed_module_files_agree():
    """Check the landed module, or skip when the fixtures are not found."""
    module = CHECK_PATH.parent
    if not (module / check.FIXTURES_RELATIVE).is_file():
        pytest.skip("the fixtures are not next to the check: module not landed")
    assert check.check_filter_spec(module) == []
