"""Check the L340 jurisdiction filter offline (draft, never run).

Standard library only, offline, no network, no environment variable, no write.
Read these files:

- fixtures/filter_fixtures.json (made-up records and the expected result of each
  case),
- column_map.json (the L329 column map, unchanged by L340),
- the Kotlin sources, as text.

A pass shows only that the fixtures and the stated filter rules agree, that the
query names only mapped tables and columns, and that the sources import no
network class. It does not show that the SQL returns the right rows, that Room
accepts it, that an empty result raises no error, or that the Kotlin compiles.

Without arguments the check looks for its files next to itself (the module
folder), as T-009r1 and the PM's ruling for L329 place it. With --module
<folder> it uses that folder instead.

The text read of the query: tables come from `FROM <table> AS <alias>` and
`JOIN <table> AS <alias>`. Columns are read only when written as
`<alias>.<column>`, so every column in the query must be qualified. A form the
check cannot read is a named failure.

Exit status: 0 when no problem is found, 1 when a problem is found.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

MAP_NAME = "column_map.json"
FIXTURES_RELATIVE = Path("fixtures/filter_fixtures.json")
KOTLIN_RELATIVE = Path("src/main/kotlin/org/civicwindow/data/localstorage")
FILTER_DAO_NAME = "FilterDao.kt"

_NETWORK_IMPORT = re.compile(
    r"^\s*import\s+(java\.net|javax\.net|android\.net|okhttp3|retrofit2|io\.ktor"
    r"|org\.apache\.http)\b",
    re.MULTILINE,
)
_QUERY_TRIPLE = re.compile(r'@Query\(\s*"""(.*?)"""\s*,?\s*\)', re.DOTALL)
_QUERY_PLAIN = re.compile(r'@Query\(\s*"((?:[^"\\]|\\.)*)"\s*,?\s*\)')
_TABLE_REF = re.compile(
    r"\b(?:FROM|JOIN)\s+([A-Za-z_]\w*)(?:\s+AS\s+([A-Za-z_]\w*))?", re.IGNORECASE
)
_QUALIFIED = re.compile(r"\b([A-Za-z_]\w*)\.([A-Za-z_]\w*)\b")
_WRITE_WORD = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE)\b", re.IGNORECASE
)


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


def model_filter(records: list[dict], filter_: object) -> list[str]:
    """Return the source IDs the jurisdiction rule keeps, in storage order.

    The rule is exact, case-sensitive name equality. An unset filter keeps all.
    """
    name = filter_.get("jurisdiction_name") if isinstance(filter_, dict) else None
    return [
        r["source_id"]
        for r in records
        if name is None or r["municipality"] == name
    ]


def _is_dict_list(value: object) -> bool:
    """Return True when the value is a non-empty list of objects."""
    if not isinstance(value, list) or not value:
        return False
    return all(isinstance(item, dict) for item in value)


def _host(record: dict) -> str:
    """Return the host of the record's HTTPS source link, or an empty string."""
    link = str(record.get("source_link", ""))
    parts = link.split("/")
    return parts[2] if link.startswith("https://") and len(parts) > 2 else ""


def _check_records(records: list[dict]) -> list[str]:
    """Check that every fixture record is synthetic and uses a reserved host."""
    problems: list[str] = []
    for record in records:
        source_id = record.get("source_id")
        if record.get("synthetic") is not True:
            problems.append(f"record {source_id} is not marked synthetic")
        if not _host(record).endswith(".invalid"):
            problems.append(f"record {source_id}: link host is not a .invalid host")
        if "municipality" not in record or "source_id" not in record:
            problems.append(f"record {source_id} lacks municipality or source_id")
    ids = [record.get("source_id") for record in records]
    if len(set(ids)) != len(ids):
        problems.append("fixture source_id values are not unique")
    return problems


def _is_unset(case: dict) -> bool:
    """Return True when the case sets no jurisdiction filter."""
    filter_ = case.get("filter")
    return isinstance(filter_, dict) and filter_.get("jurisdiction_name") is None


def _check_cases(records: list[dict], cases: list[dict]) -> list[str]:
    """Check the fixture cases against the jurisdiction rule."""
    problems: list[str] = []
    if len({record["municipality"] for record in records}) < 2:
        problems.append("fixtures have fewer than two jurisdictions")
    if not any(case.get("expected_source_ids") == [] for case in cases):
        problems.append("fixtures have no empty-result case")
    if not any(_is_unset(case) for case in cases):
        problems.append("fixtures have no no-filter case")
    for case in cases:
        expected = case.get("expected_source_ids")
        actual = model_filter(records, case.get("filter"))
        if expected != actual:
            name = case.get("name")
            problems.append(f"case {name!r}: expected {expected} but got {actual}")
    return problems


def check_fixtures(fixtures: object) -> list[str]:
    """Check the fixture records and cases against the jurisdiction rule."""
    if not isinstance(fixtures, dict):
        return ["fixtures are not a JSON object"]
    records = fixtures.get("records")
    cases = fixtures.get("cases")
    if not _is_dict_list(records):
        return ["fixtures have no records list"]
    if not _is_dict_list(cases):
        return ["fixtures have no cases list"]
    problems = _check_records(records)
    if problems:
        return problems
    return _check_cases(records, cases)


def _map_tables(column_map: object, problems: list[str]) -> dict[str, set[str]]:
    """Return the column names of each table in the column map."""
    tables: dict[str, set[str]] = {}
    entries = column_map.get("tables") if isinstance(column_map, dict) else None
    if not isinstance(entries, list):
        problems.append("column map has no tables list")
        return tables
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("table"), str):
            continue
        columns = entry.get("columns")
        columns = columns if isinstance(columns, list) else []
        names = {c.get("column") for c in columns if isinstance(c, dict)}
        tables[entry["table"]] = {n for n in names if isinstance(n, str)}
    return tables


def check_query(sql: str, tables: dict[str, set[str]]) -> list[str]:
    """Check that one query is a read-only SELECT over mapped names only."""
    problems: list[str] = []
    if not re.match(r"\s*SELECT\b", sql, re.IGNORECASE):
        problems.append("the filter query does not start with SELECT")
    if _WRITE_WORD.search(sql):
        problems.append("the filter query contains a write keyword")
    aliases: dict[str, str] = {}
    refs = _TABLE_REF.findall(sql)
    if not refs:
        problems.append("the filter query names no table the check can read")
    for table, alias in refs:
        if table not in tables:
            problems.append(f"table {table} is not in the column map")
            continue
        aliases[alias or table] = table
        aliases[table] = table
    for alias, column in _QUALIFIED.findall(sql):
        table = aliases.get(alias)
        if table is None:
            problems.append(f"query uses {alias}.{column}, whose alias cannot be read")
        elif column not in tables[table]:
            problems.append(f"column {table}.{column} is not in the column map")
    return problems


def _check_filter_dao(text: str, tables: dict[str, set[str]]) -> list[str]:
    """Check that FilterDao.kt holds exactly one readable, mapped query."""
    queries = _QUERY_TRIPLE.findall(text) + _QUERY_PLAIN.findall(text)
    if text.count("@Query(") != len(queries):
        return [f"{FILTER_DAO_NAME} has a @Query form the check cannot read"]
    if len(queries) != 1:
        return [f"{FILTER_DAO_NAME} has {len(queries)} queries; expected exactly one"]
    return check_query(queries[0], tables)


def check_kotlin(kotlin_dir: Path, tables: dict[str, set[str]]) -> list[str]:
    """Check the Kotlin sources for network imports and the filter query."""
    if not kotlin_dir.is_dir():
        return [f"unreadable: {kotlin_dir} (not a folder)"]
    problems: list[str] = []
    files = sorted(kotlin_dir.rglob("*.kt"))
    if not files:
        problems.append(f"no Kotlin source found: {kotlin_dir}")
    for path in files:
        text = _read_text(path, problems)
        if text is None:
            continue
        for match in _NETWORK_IMPORT.finditer(text):
            problems.append(f"{path.name} imports a network class: {match.group(1)}")
        if path.name == FILTER_DAO_NAME:
            problems.extend(_check_filter_dao(text, tables))
    if not any(path.name == FILTER_DAO_NAME for path in files):
        problems.append(f"{FILTER_DAO_NAME} not found in {kotlin_dir}")
    return problems


def check_filter_spec(module_dir: Path) -> list[str]:
    """Return the problems found in the module folder; none means a pass."""
    problems: list[str] = []
    fixtures = _read_json(module_dir / FIXTURES_RELATIVE, problems)
    column_map = _read_json(module_dir / MAP_NAME, problems)
    if fixtures is not None:
        problems.extend(check_fixtures(fixtures))
    tables = _map_tables(column_map, problems) if column_map is not None else {}
    problems.extend(check_kotlin(module_dir / KOTLIN_RELATIVE, tables))
    return problems


def main(argv: list[str] | None = None) -> int:
    """Run the check and return the exit status."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--module" in argv and argv.index("--module") + 1 < len(argv):
        module_dir = Path(argv[argv.index("--module") + 1])
    else:
        module_dir = Path(__file__).resolve().parent
    problems = check_filter_spec(module_dir)
    if problems:
        for problem in problems:
            print(f"FAIL {problem}")
        return 1
    print("OK fixtures, column map and Kotlin sources agree")
    return 0


if __name__ == "__main__":
    sys.exit(main())
