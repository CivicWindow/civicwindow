"""Check the L329 local storage design offline (draft, never run).

Read three things and compare them. Write nothing, open no network and use no
environment variable:

- the column map (column_map.json),
- the L327 civic_record schema (schemas/civic_record/civic_record.schema.json),
- the Kotlin sources, as text.

A pass shows only that these agree with each other. It does not show that the
Kotlin compiles, that Room accepts it, or that anything stores or reads back
(those are R-1 to R-5, not runnable).

This script makes no assumption about the folder it sits in. Without arguments
it finds the repository root by walking up from its own location to the first
folder that holds the L327 schema, and takes the module folder as a fixed path
under that root. With arguments it uses exactly the paths given.

Kotlin conventions the check relies on (see STORAGE_DESIGN.md):

- an entity file holds only entities: each `@Entity(` starts a block that runs
  to the next `@Entity(` or the end of the file;
- every column has `@ColumnInfo(name = "<sql name>")`;
- delete-all is a set of `@Query("DELETE FROM <table>")` lines.

Exit status: 0 when no problem is found, 1 when a problem is found, 2 when the
paths cannot be worked out.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SCHEMA_RELATIVE = Path("schemas/civic_record/civic_record.schema.json")
MODULE_RELATIVE = Path("modules/data/local-storage")
MAP_NAME = "column_map.json"
KOTLIN_RELATIVE = Path("src/main/kotlin/org/civicwindow/data/localstorage")

_TABLE_NAME = re.compile(r'tableName\s*=\s*"([^"]+)"')
_COLUMN_NAME = re.compile(r'@ColumnInfo\(\s*name\s*=\s*"([^"]+)"')
_DELETE_QUERY = re.compile(
    r'@Query\(\s*"DELETE\s+FROM\s+([A-Za-z_][A-Za-z0-9_]*)\s*"\s*\)'
)


def find_repo_root(start: Path) -> Path | None:
    """Return the first folder at or above the start that holds the schema."""
    start = start.resolve()
    for folder in (start, *start.parents):
        if (folder / SCHEMA_RELATIVE).is_file():
            return folder
    return None


def _read_text(path: Path, problems: list[str]) -> str | None:
    """Read a text file, or record a problem and return None."""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        problems.append(f"unreadable: {path} ({exc})")
        return None


def _read_json(path: Path, problems: list[str]) -> object | None:
    """Read a JSON file, or record a problem and return None."""
    text = _read_text(path, problems)
    if text is None:
        return None
    try:
        return json.loads(text)
    except ValueError as exc:
        problems.append(f"not valid JSON: {path} ({exc})")
        return None


def _kotlin_entities(
    kotlin_dir: Path, problems: list[str]
) -> tuple[dict[str, set[str]], set[str], str]:
    """Return the entity columns, the delete-all tables and all Kotlin text."""
    entities: dict[str, set[str]] = {}
    deletes: set[str] = set()
    all_text = ""
    if not kotlin_dir.is_dir():
        problems.append(f"unreadable: {kotlin_dir} (not a folder)")
        return entities, deletes, all_text
    files = sorted(kotlin_dir.rglob("*.kt"))
    if not files:
        problems.append(f"no Kotlin source found: {kotlin_dir}")
    for path in files:
        text = _read_text(path, problems)
        if text is None:
            continue
        all_text += text + "\n"
        deletes.update(_DELETE_QUERY.findall(text))
        for block in text.split("@Entity(")[1:]:
            match = _TABLE_NAME.search(block)
            if match is None:
                problems.append(f"entity without a tableName in {path.name}")
                continue
            columns = entities.setdefault(match.group(1), set())
            columns.update(_COLUMN_NAME.findall(block))
    return entities, deletes, all_text


def _schema_parts(
    schema: object, schema_path: Path, problems: list[str]
) -> tuple[dict, set[str]]:
    """Return the schema's properties and its required names."""
    properties = schema.get("properties") if isinstance(schema, dict) else None
    if not isinstance(properties, dict):
        if schema is not None:
            problems.append(f"schema has no properties object: {schema_path}")
        return {}, set()
    return properties, set(schema.get("required", []))


def _map_parts(column_map: object, problems: list[str]) -> tuple[list[dict], dict]:
    """Return the map's table entries and its unmapped properties."""
    if column_map is None:
        return [], {}
    if not isinstance(column_map, dict):
        problems.append("column map is not a JSON object")
        return [], {}
    tables: list[dict] = []
    raw_tables = column_map.get("tables")
    if isinstance(raw_tables, list):
        tables = [t for t in raw_tables if isinstance(t, dict)]
    else:
        problems.append("column map has no tables list")
    unmapped = column_map.get("unmapped_properties", {})
    if not isinstance(unmapped, dict):
        problems.append("column map: unmapped_properties is not an object")
        unmapped = {}
    return tables, unmapped


def _check_column(
    table_name: str,
    column: object,
    properties: dict,
    entities: dict[str, set[str]],
    problems: list[str],
) -> set[str]:
    """Check one map column; return the schema property it maps, if any."""
    if not isinstance(column, dict) or not isinstance(column.get("column"), str):
        problems.append(f"column map: table {table_name} has a column with no name")
        return set()
    name = column["column"]
    label = f"{table_name}.{name}"
    prop = column.get("schema_property")
    reason = column.get("reason")
    mapped: set[str] = set()
    if prop is None:
        if not isinstance(reason, str) or not reason.strip():
            problems.append(f"column {label} has no schema property and no reason")
    elif prop not in properties:
        message = f"column {label} maps to {prop}, which the schema does not have"
        problems.append(message)
    else:
        mapped.add(prop)
    if table_name in entities and name not in entities[table_name]:
        problems.append(f"column {label} is missing from its entity")
    return mapped


def _check_table(
    table: dict,
    properties: dict,
    entities: dict[str, set[str]],
    problems: list[str],
) -> tuple[str | None, set[str]]:
    """Check one map table; return its name and the properties it maps."""
    name = table.get("table")
    if not isinstance(name, str) or not name:
        problems.append("column map: a table has no name")
        return None, set()
    mapped: set[str] = set()
    columns = table.get("columns")
    if not isinstance(columns, list):
        problems.append(f"column map: table {name} has no columns list")
        return name, mapped
    for column in columns:
        mapped |= _check_column(name, column, properties, entities, problems)
    if name not in entities:
        problems.append(f"table {name} has no @Entity declaration in the sources")
    return name, mapped


def _check_unmapped(unmapped: dict, properties: dict, problems: list[str]) -> set[str]:
    """Check the properties the map leaves without a column."""
    mapped: set[str] = set()
    for prop, reason in unmapped.items():
        if prop not in properties:
            problems.append(f"unmapped property {prop} is not in the L327 schema")
        elif not isinstance(reason, str) or not reason.strip():
            problems.append(f"unmapped property {prop} has no reason")
        else:
            mapped.add(prop)
    return mapped


def _coverage_problems(
    properties: dict, required: set[str], mapped: set[str]
) -> list[str]:
    """Return a problem for each schema property with no column and no reason."""
    problems: list[str] = []
    for prop in sorted(properties):
        if prop not in mapped:
            kind = "required" if prop in required else "optional"
            problems.append(f"{kind} L327 property {prop} has no column and no reason")
    return problems


def _table_set_problems(
    entities: dict[str, set[str]], map_tables: set[str], deletes: set[str]
) -> list[str]:
    """Return problems where the entity, map and delete-all table sets differ."""
    problems: list[str] = []
    for name in sorted(set(entities) - map_tables):
        problems.append(f"entity table {name} is not in the column map")
    for name in sorted(set(entities) - deletes):
        problems.append(f"delete-all does not delete table {name}")
    for name in sorted(deletes - set(entities)):
        problems.append(f"delete-all names {name}, which is not an entity")
    return problems


def _database_problems(kotlin_text: str) -> list[str]:
    """Return problems with the database declaration in the Kotlin text."""
    if not kotlin_text:
        return []
    if "@Database(" not in kotlin_text:
        return ["no @Database declaration in the Kotlin sources"]
    problems: list[str] = []
    if not re.search(r"exportSchema\s*=\s*true", kotlin_text):
        problems.append("the database does not declare exportSchema = true")
    if not re.search(r"version\s*=\s*1\b", kotlin_text):
        problems.append("the database does not declare version = 1")
    return problems


def check_spec(map_path: Path, schema_path: Path, kotlin_dir: Path) -> list[str]:
    """Return the problems found; an empty list means the three agree."""
    problems: list[str] = []
    column_map = _read_json(map_path, problems)
    schema = _read_json(schema_path, problems)
    entities, deletes, kotlin_text = _kotlin_entities(kotlin_dir, problems)
    properties, required = _schema_parts(schema, schema_path, problems)
    tables, unmapped = _map_parts(column_map, problems)

    mapped_properties: set[str] = set()
    map_tables: set[str] = set()
    for table in tables:
        name, mapped = _check_table(table, properties, entities, problems)
        mapped_properties |= mapped
        if name is not None:
            map_tables.add(name)
    mapped_properties |= _check_unmapped(unmapped, properties, problems)
    problems.extend(_coverage_problems(properties, required, mapped_properties))
    problems.extend(_table_set_problems(entities, map_tables, deletes))
    problems.extend(_database_problems(kotlin_text))
    return problems


def _option(argv: list[str], flag: str) -> Path | None:
    """Return the path that follows a flag, or None when it is absent."""
    if flag in argv:
        index = argv.index(flag)
        if index + 1 < len(argv):
            return Path(argv[index + 1])
    return None


def main(argv: list[str] | None = None) -> int:
    """Run the check and return the exit status."""
    argv = list(sys.argv[1:] if argv is None else argv)
    map_path = _option(argv, "--map")
    schema_path = _option(argv, "--schema")
    kotlin_dir = _option(argv, "--kotlin")

    if map_path is None or schema_path is None or kotlin_dir is None:
        root = find_repo_root(Path(__file__))
        if root is None:
            print("cannot find the repository root: give --map, --schema, --kotlin")
            return 2
        module = root / MODULE_RELATIVE
        map_path = map_path or module / MAP_NAME
        schema_path = schema_path or root / SCHEMA_RELATIVE
        kotlin_dir = kotlin_dir or module / KOTLIN_RELATIVE

    problems = check_spec(map_path, schema_path, kotlin_dir)
    if problems:
        for problem in problems:
            print(f"FAIL {problem}")
        return 1
    print("OK column map, L327 schema and Kotlin sources agree")
    return 0


if __name__ == "__main__":
    sys.exit(main())
