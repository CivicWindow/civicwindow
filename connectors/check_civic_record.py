"""Check civic records against the civic record schema, offline.

The checker reads files and prints results. It makes no network call, reads no
environment setting or key, and writes no file. Importing it does nothing.

It validates against a declared subset of JSON Schema keywords, in three
classes. Any keyword outside the three is a named failure, so the schema and
the checker cannot drift apart:

* structural: ``properties``, ``required``, ``additionalProperties``;
* validating: ``type`` (object, string, null), ``pattern``, ``enum``;
* annotation, read and ignored: ``description``, ``title``, ``$schema``,
  ``$id``.

A property listed in ``properties`` and not in ``required`` is optional. When
present it must satisfy its ``type`` and ``pattern``; ``null`` is invalid
unless the type lists ``null``. ``additionalProperties: false`` rejects any
name not in ``properties``. A ``pattern`` is searched for in the value, and a
final ``$`` means the end of the text, so a trailing line break does not pass.

The schema's version is the last path part of its ``$id``, for example
``v0.1``.

Run: python -I -B connectors/check_civic_record.py --schema <schema file>
<record files>. Exit code 0 only if the schema is usable and every record file
passes.
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

STRUCTURAL_KEYWORDS = ("properties", "required", "additionalProperties")
VALIDATING_KEYWORDS = ("type", "pattern", "enum")
ANNOTATION_KEYWORDS = ("description", "title", "$schema", "$id")
KNOWN_KEYWORDS = frozenset(
    STRUCTURAL_KEYWORDS + VALIDATING_KEYWORDS + ANNOTATION_KEYWORDS
)
TYPE_TESTS = {
    "object": lambda value: isinstance(value, dict),
    "string": lambda value: isinstance(value, str),
    "null": lambda value: value is None,
}
VERSION_PATTERN = re.compile(r"^v[0-9]+\.[0-9]+\Z")


@dataclass(frozen=True)
class Failure:
    """One named failure and the place it was found."""

    reason: str
    where: str

    def __str__(self):
        """Say the reason and the place."""
        return f"{self.reason} at {self.where}"


class CheckError(Exception):
    """A file or the schema could not be used."""

    def __init__(self, reason, where):
        """Keep the named reason and the place."""
        super().__init__(f"{reason}: {where}")
        self.reason = reason
        self.where = where


def load_json(path):
    """Read one JSON file, or raise CheckError naming what went wrong."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise CheckError("file_missing", str(path)) from None
    except (OSError, UnicodeDecodeError):
        raise CheckError("file_unreadable", str(path)) from None
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        raise CheckError("not_json", str(path)) from None


def compile_pattern(pattern):
    """Compile a schema pattern, reading a final ``$`` as the end of the text."""
    if not isinstance(pattern, str):
        raise TypeError("a pattern is text")
    if pattern.endswith("$") and not pattern.endswith("\\$"):
        pattern = pattern[:-1] + "\\Z"
    return re.compile(pattern)


def schema_version(schema):
    """Return the version, the last path part of ``$id``, or raise CheckError."""
    schema_id = schema.get("$id") if isinstance(schema, dict) else None
    if not isinstance(schema_id, str):
        raise CheckError("schema_version_missing", "$id")
    last = schema_id.rstrip("/").rsplit("/", 1)[-1]
    if VERSION_PATTERN.match(last) is None:
        raise CheckError("schema_version_missing", "$id")
    return last


def valid_type(spec):
    """Tell whether a ``type`` value names only supported types."""
    names = [spec] if isinstance(spec, str) else spec
    if not isinstance(names, list) or not names:
        return False
    return all(isinstance(name, str) and name in TYPE_TESTS for name in names)


def keyword_value_problems(schema, where):
    """List the keywords of one schema whose values are unusable."""
    bad = []
    if "type" in schema and not valid_type(schema["type"]):
        bad.append("type")
    if "pattern" in schema:
        try:
            compile_pattern(schema["pattern"])
        except (TypeError, re.error):
            bad.append("pattern")
    if "enum" in schema and not isinstance(schema["enum"], list):
        bad.append("enum")
    properties = schema.get("properties")
    if "properties" in schema and not isinstance(properties, dict):
        bad.append("properties")
    if "additionalProperties" in schema:
        if not isinstance(schema["additionalProperties"], bool):
            bad.append("additionalProperties")
    if "required" in schema:
        required = schema["required"]
        names_ok = isinstance(required, list) and all(
            isinstance(name, str) for name in required
        )
        if not names_ok:
            bad.append("required")
        elif isinstance(properties, dict) and any(
            name not in properties for name in required
        ):
            bad.append("required")
    return [Failure("schema_not_valid", f"{where}/{key}") for key in bad]


def schema_problems(schema, where="#"):
    """List every keyword outside the three classes and every unusable value."""
    if not isinstance(schema, dict):
        return [Failure("schema_not_valid", where)]
    problems = [
        Failure("schema_keyword_not_supported", f"{where}/{key}")
        for key in schema
        if key not in KNOWN_KEYWORDS
    ]
    problems += keyword_value_problems(schema, where)
    properties = schema.get("properties")
    if isinstance(properties, dict):
        for name, sub_schema in properties.items():
            problems += schema_problems(sub_schema, f"{where}/properties/{name}")
    return problems


def check_schema(schema):
    """List every reason the schema cannot be used, the version included."""
    problems = schema_problems(schema)
    try:
        schema_version(schema)
    except CheckError as error:
        problems.append(Failure(error.reason, error.where))
    return problems


def type_matches(spec, value):
    """Tell whether a value has one of the types a ``type`` value names."""
    names = [spec] if isinstance(spec, str) else spec
    return any(TYPE_TESTS[name](value) for name in names)


def check_object(schema, record, where):
    """Check the names of an object against ``required`` and ``properties``."""
    failures = []
    properties = schema.get("properties", {})
    for name in schema.get("required", []):
        if name not in record:
            failures.append(Failure("missing_required", f"{where}/{name}"))
    for name, value in record.items():
        if name in properties:
            failures += check_value(properties[name], value, f"{where}/{name}")
        elif schema.get("additionalProperties", True) is False:
            failures.append(Failure("unknown_field", f"{where}/{name}"))
    return failures


def check_value(schema, value, where):
    """Check one value against one schema and list every failure."""
    if "type" in schema and not type_matches(schema["type"], value):
        return [Failure("wrong_type", where)]
    failures = []
    if "enum" in schema and value not in schema["enum"]:
        failures.append(Failure("not_in_enum", where))
    if isinstance(value, str) and "pattern" in schema:
        if compile_pattern(schema["pattern"]).search(value) is None:
            failures.append(Failure("pattern_mismatch", where))
    if isinstance(value, dict):
        failures += check_object(schema, value, where)
    return failures


def check_record(schema, record):
    """List every failure of one record, or an empty list if it passes."""
    return check_value(schema, record, "#")


def main(argv=None):
    """Read the command line, check each record file and return an exit code."""
    parser = argparse.ArgumentParser(
        description="Check civic record files against the civic record schema."
    )
    parser.add_argument("--schema", required=True, type=Path)
    parser.add_argument("records", nargs="+", type=Path)
    arguments = parser.parse_args(argv)
    try:
        schema = load_json(arguments.schema)
    except CheckError as error:
        print(f"FAIL schema {error}")
        return 1
    problems = check_schema(schema)
    if problems:
        for problem in problems:
            print(f"FAIL schema {problem}")
        return 1
    version = schema_version(schema)
    exit_code = 0
    for path in arguments.records:
        try:
            record = load_json(path)
        except CheckError as error:
            print(f"FAIL {path} {error}")
            exit_code = 1
            continue
        failures = check_record(schema, record)
        if failures:
            print(f"FAIL {path} " + "; ".join(str(failure) for failure in failures))
            exit_code = 1
        else:
            print(f"OK {path} (schema {version})")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
