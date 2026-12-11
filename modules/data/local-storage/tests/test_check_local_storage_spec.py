"""Test check_local_storage_spec.py (draft, never run).

Each test builds a small column map, schema and Kotlin source in a temporary
folder, so the tests do not depend on the real module files, except the last
one, which checks the landed files and is skipped when they are not found.

A green test here shows only that the check fails for the property it is named
after. It says nothing about whether the Kotlin compiles or Room accepts it.

Moving the check: CHECK_PATH below is the one line that names where the check
sits.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

MODULE_NAME = "check_local_storage_spec"
CHECK_PATH = Path(__file__).resolve().parent.parent / "check_local_storage_spec.py"

_spec = importlib.util.spec_from_file_location(MODULE_NAME, CHECK_PATH)
assert _spec is not None
assert _spec.loader is not None
check = importlib.util.module_from_spec(_spec)
sys.modules[MODULE_NAME] = check
_spec.loader.exec_module(check)

SCHEMA = {
    "required": ["municipality", "source_id"],
    "properties": {
        "municipality": {"type": "string"},
        "source_id": {"type": "string"},
        "title": {"type": "string"},
    },
}


def col(name, prop=None, reason="row identifier"):
    """Build one column entry of the column map."""
    return {"column": name, "schema_property": prop, "reason": reason}


COLUMN_MAP = {
    "tables": [
        {
            "table": "jurisdiction",
            "columns": [col("id"), col("name", "municipality", "name")],
        },
        {
            "table": "artifact",
            "columns": [col("id"), col("source_id", "source_id", "id")],
        },
    ],
    "unmapped_properties": {"title": "no column in the first tables"},
}

ENTITIES_KT = """package x
@Entity(tableName = "jurisdiction")
data class J(
    @PrimaryKey @ColumnInfo(name = "id") val id: Long,
    @ColumnInfo(name = "name") val name: String,
)
@Entity(tableName = "artifact")
data class A(
    @PrimaryKey @ColumnInfo(name = "id") val id: Long,
    @ColumnInfo(name = "source_id") val sourceId: String,
)
"""

DAO_KT = """package x
@Dao
abstract class D {
    @Query("DELETE FROM jurisdiction")
    abstract suspend fun a()
    @Query("DELETE FROM artifact")
    abstract suspend fun b()
}
"""

DATABASE_KT = """package x
@Database(entities = [J::class, A::class], version = 1, exportSchema = true)
abstract class Db
"""


def build(
    tmp_path: Path,
    column_map=None,
    schema=None,
    entities=ENTITIES_KT,
    dao=DAO_KT,
    database=DATABASE_KT,
):
    """Write a map, a schema and Kotlin files; return their paths."""
    kotlin = tmp_path / "kotlin"
    kotlin.mkdir()
    (kotlin / "Entities.kt").write_text(entities, encoding="utf-8")
    (kotlin / "Dao.kt").write_text(dao, encoding="utf-8")
    (kotlin / "Db.kt").write_text(database, encoding="utf-8")
    map_path = tmp_path / "column_map.json"
    map_value = COLUMN_MAP if column_map is None else column_map
    map_path.write_text(json.dumps(map_value), encoding="utf-8")
    schema_path = tmp_path / "schema.json"
    schema_value = SCHEMA if schema is None else schema
    schema_path.write_text(json.dumps(schema_value), encoding="utf-8")
    return map_path, schema_path, kotlin


def run(tmp_path: Path, **kwargs) -> list[str]:
    """Build the files and return the check's problems."""
    map_path, schema_path, kotlin = build(tmp_path, **kwargs)
    return check.check_spec(map_path, schema_path, kotlin)


def mapped(**changes):
    """Return a copy of the column map with the given top-level changes."""
    value = json.loads(json.dumps(COLUMN_MAP))
    value.update(changes)
    return value


def has(problems, text):
    """Return True when any problem contains the text."""
    return any(text in problem for problem in problems)


def args(map_path, schema_path, kotlin):
    """Return the command-line arguments for the three paths."""
    return [
        "--map",
        str(map_path),
        "--schema",
        str(schema_path),
        "--kotlin",
        str(kotlin),
    ]


def test_matching_files_pass(tmp_path):
    """Check that matching files give no problem."""
    assert run(tmp_path) == []


def test_column_mapped_to_unknown_property_fails(tmp_path):
    """Check that a column mapped to an unknown property fails."""
    column_map = mapped()
    column_map["tables"][0]["columns"][1]["schema_property"] = "no_such_property"
    problems = run(tmp_path, column_map=column_map)
    assert has(problems, "no_such_property")
    assert has(problems, "does not have")


def test_required_property_without_column_fails(tmp_path):
    """Check that a required property with no column fails."""
    column_map = mapped()
    column_map["tables"][1]["columns"][1]["schema_property"] = None
    problems = run(tmp_path, column_map=column_map)
    assert any(p.startswith("required L327 property source_id") for p in problems)


def test_optional_property_without_column_or_reason_fails(tmp_path):
    """Check that an optional property with no column or reason fails."""
    problems = run(tmp_path, column_map=mapped(unmapped_properties={}))
    assert any(p.startswith("optional L327 property title") for p in problems)


def test_unmapped_property_without_reason_fails(tmp_path):
    """Check that an unmapped property with a blank reason fails."""
    column_map = mapped(unmapped_properties={"title": "  "})
    problems = run(tmp_path, column_map=column_map)
    assert has(problems, "unmapped property title has no reason")


def test_null_property_without_reason_fails(tmp_path):
    """Check that a column with no property and no reason fails."""
    column_map = mapped()
    column_map["tables"][0]["columns"][0]["reason"] = ""
    problems = run(tmp_path, column_map=column_map)
    assert has(problems, "jurisdiction.id has no schema property and no reason")


def test_table_without_entity_fails(tmp_path):
    """Check that a map table with no entity fails."""
    entities = ENTITIES_KT.split('@Entity(tableName = "artifact")')[0]
    problems = run(tmp_path, entities=entities)
    assert has(problems, "table artifact has no @Entity declaration")


def test_column_missing_from_entity_fails(tmp_path):
    """Check that a mapped column missing from its entity fails."""
    line = '    @ColumnInfo(name = "name") val name: String,\n'
    entities = ENTITIES_KT.replace(line, "")
    problems = run(tmp_path, entities=entities)
    assert has(problems, "jurisdiction.name is missing from its entity")


def test_entity_not_in_map_fails(tmp_path):
    """Check that an entity table missing from the map fails."""
    extra = '@Entity(tableName = "extra")\n'
    extra += "data class E(\n"
    extra += '    @ColumnInfo(name = "id") val id: Long,\n)\n'
    problems = run(tmp_path, entities=ENTITIES_KT + extra)
    assert has(problems, "entity table extra is not in the column map")


def test_delete_all_that_misses_a_table_fails(tmp_path):
    """Check that a delete-all that misses a table fails."""
    dao = DAO_KT.replace('@Query("DELETE FROM artifact")', '@Query("SELECT 1")')
    problems = run(tmp_path, dao=dao)
    assert has(problems, "delete-all does not delete table artifact")


def test_delete_all_that_names_a_non_entity_fails(tmp_path):
    """Check that a delete-all naming a non-entity table fails."""
    ghost = '    @Query("DELETE FROM ghost")\n    abstract suspend fun c()\n'
    dao = DAO_KT.replace("}\n", ghost + "}\n")
    problems = run(tmp_path, dao=dao)
    assert has(problems, "delete-all names ghost")


def test_database_without_export_schema_fails(tmp_path):
    """Check that a database without exportSchema = true fails."""
    database = DATABASE_KT.replace("exportSchema = true", "exportSchema = false")
    problems = run(tmp_path, database=database)
    assert has(problems, "exportSchema = true")


def test_database_with_other_version_fails(tmp_path):
    """Check that a database with another version fails."""
    database = DATABASE_KT.replace("version = 1", "version = 2")
    problems = run(tmp_path, database=database)
    assert has(problems, "version = 1")


def test_missing_map_file_is_a_problem(tmp_path):
    """Check that a missing map file is a problem."""
    map_path, schema_path, kotlin = build(tmp_path)
    map_path.unlink()
    problems = check.check_spec(map_path, schema_path, kotlin)
    assert any(p.startswith("unreadable:") for p in problems)


def test_map_that_is_not_json_is_a_problem(tmp_path):
    """Check that a map that is not JSON is a problem."""
    map_path, schema_path, kotlin = build(tmp_path)
    map_path.write_text("{not json", encoding="utf-8")
    problems = check.check_spec(map_path, schema_path, kotlin)
    assert any(p.startswith("not valid JSON:") for p in problems)


def test_missing_kotlin_folder_is_a_problem(tmp_path):
    """Check that a missing Kotlin folder is a problem."""
    map_path, schema_path, kotlin = build(tmp_path)
    problems = check.check_spec(map_path, schema_path, kotlin / "absent")
    assert any(p.startswith("unreadable:") for p in problems)


def test_main_returns_one_and_prints_fail_for_a_problem(tmp_path, capsys):
    """Check that main returns 1 and prints FAIL for a problem."""
    column_map = mapped(unmapped_properties={})
    map_path, schema_path, kotlin = build(tmp_path, column_map=column_map)
    code = check.main(args(map_path, schema_path, kotlin))
    assert code == 1
    assert "FAIL" in capsys.readouterr().out


def test_main_returns_zero_for_matching_files(tmp_path, capsys):
    """Check that main returns 0 and prints OK for matching files."""
    map_path, schema_path, kotlin = build(tmp_path)
    code = check.main(args(map_path, schema_path, kotlin))
    assert code == 0
    assert capsys.readouterr().out.startswith("OK")


def test_check_writes_nothing(tmp_path):
    """Check that the check leaves the folder as it found it."""
    map_path, schema_path, kotlin = build(tmp_path)
    before = sorted(str(p) for p in tmp_path.rglob("*"))
    check.check_spec(map_path, schema_path, kotlin)
    assert sorted(str(p) for p in tmp_path.rglob("*")) == before


def test_landed_module_files_agree():
    """Check the landed module files, or skip when they are not found."""
    root = check.find_repo_root(CHECK_PATH)
    if root is None:
        pytest.skip("the L327 schema is not above the check: module not landed")
    module = root / check.MODULE_RELATIVE
    problems = check.check_spec(
        module / check.MAP_NAME,
        root / check.SCHEMA_RELATIVE,
        module / check.KOTLIN_RELATIVE,
    )
    assert problems == []
