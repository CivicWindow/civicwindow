"""Check classifier and matcher results against the ML result contract, offline.

The checker reads the two schemas beside it and the result it is given. It makes
no network call and writes no file. Importing it does nothing.

Layer 1 is a declared subset of JSON Schema, plus the id rule of
``SCALAR_ID_PATHS``. Any keyword outside the subset is the named failure
``schema_keyword_not_supported``. Layer 2 holds the rules that need more than one
field; it runs only on a result that passed layer 1.

``check(result, kind, label_set)`` returns a list of ``(reason, json_path)``,
empty when the result passes.
"""

import json
import math
import re
from pathlib import Path

KINDS = {"classifier": "labels", "matcher": "matches"}
STATUSES_WITHOUT_MODEL = frozenset(
    ("model_missing", "model_incompatible", "model_hash_mismatch", "model_load_failed")
)
ANNOTATIONS = ("description", "title", "$schema", "$id")
KEYWORDS = frozenset(
    (
        "type",
        "properties",
        "required",
        "additionalProperties",
        "items",
        "minimum",
        "maximum",
        "maxItems",
        "minLength",
        "maxLength",
        "pattern",
        "enum",
    )
    + ANNOTATIONS
)
# Every record id and every label id, as JSON pointers; "*" stands for any index.
# A test keeps this list equal to the ids the two schemas hold (T-020 R5-2).
SCALAR_ID_PATHS = ("#/record/id", "#/labels/*/label_id", "#/matches/*/record/id")


def is_integer(value):
    """Tell whether a value is a whole number. A boolean is not a number."""
    return isinstance(value, int) and not isinstance(value, bool)


def is_number(value):
    """Tell whether a value is a finite number."""
    return is_integer(value) or (isinstance(value, float) and math.isfinite(value))


TYPE_TESTS = {
    "object": lambda value: isinstance(value, dict),
    "array": lambda value: isinstance(value, list),
    "string": lambda value: isinstance(value, str),
    "boolean": lambda value: isinstance(value, bool),
    "integer": is_integer,
    "number": is_number,
}


class ParseError(Exception):
    """A text that is not an acceptable JSON document."""

    def __init__(self, reason):
        """Keep the named reason."""
        super().__init__(reason)
        self.reason = reason


def _reject_constant(name):
    raise ParseError("not_json")


def _unique_names(pairs):
    names = [name for name, _ in pairs]
    if len(names) != len(set(names)):
        raise ParseError("duplicate_name")
    return dict(pairs)


def parse(text):
    """Read one JSON text; refuse NaN, infinities and repeated names."""
    try:
        return json.loads(
            text, parse_constant=_reject_constant, object_pairs_hook=_unique_names
        )
    except (ValueError, RecursionError):
        raise ParseError("not_json") from None


def load_schema(kind):
    """Read the schema of one kind from beside this file."""
    path = Path(__file__).with_name(f"{kind}_result.schema.json")
    return parse(path.read_text(encoding="utf-8"))


def schema_problems(schema, where="#"):
    """List every keyword this checker does not support."""
    if not isinstance(schema, dict):
        return [("schema_not_valid", where)]
    problems = [
        ("schema_keyword_not_supported", f"{where}/{key}")
        for key in schema
        if key not in KEYWORDS
    ]
    type_name = schema.get("type")
    if "type" in schema and not (
        isinstance(type_name, str) and type_name in TYPE_TESTS
    ):
        problems.append(("schema_not_valid", f"{where}/type"))
    if schema.get("additionalProperties", False) is not False:
        problems.append(("schema_not_valid", f"{where}/additionalProperties"))
    for name, sub_schema in schema.get("properties", {}).items():
        problems += schema_problems(sub_schema, f"{where}/properties/{name}")
    if "items" in schema:
        problems += schema_problems(schema["items"], f"{where}/items")
    return problems


def _pattern_found(pattern, value):
    # A final "$" means the end of the text, so a trailing line break fails.
    if pattern.endswith("$") and not pattern.endswith("\\$"):
        pattern = pattern[:-1] + "\\Z"
    return re.search(pattern, value) is not None


def _generic_path(where):
    # "#/labels/3/label_id" becomes "#/labels/*/label_id".
    return re.sub(r"/[0-9]+(?=/|$)", "/*", where)


def _holds_surrogate(value):
    # json.loads joins an escaped surrogate pair into one code point, so a code
    # point from U+D800 to U+DFFF left in a string is an unpaired surrogate.
    return any(0xD800 <= ord(char) <= 0xDFFF for char in value)


def _check_object(schema, value, where):
    failures = []
    properties = schema.get("properties", {})
    for name in schema.get("required", []):
        if name not in value:
            failures.append(("missing_required", f"{where}/{name}"))
    for name, item in value.items():
        if name in properties:
            failures += check_value(properties[name], item, f"{where}/{name}")
        elif schema.get("additionalProperties") is False:
            failures.append(("unknown_field", f"{where}/{name}"))
    return failures


def check_value(schema, value, where="#"):
    """Check one value against one schema and list every failure."""
    if "type" in schema and not TYPE_TESTS[schema["type"]](value):
        return [("wrong_type", where)]
    failures = []
    if "enum" in schema and value not in schema["enum"]:
        failures.append(("not_in_enum", where))
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            failures.append(("too_short", where))
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            failures.append(("too_long", where))
        if "pattern" in schema and not _pattern_found(schema["pattern"], value):
            failures.append(("pattern_mismatch", where))
        if _generic_path(where) in SCALAR_ID_PATHS and _holds_surrogate(value):
            failures.append(("id_not_scalar", where))
    if is_number(value):
        low = schema.get("minimum", value)
        high = schema.get("maximum", value)
        if not low <= value <= high:
            failures.append(("out_of_range", where))
    if isinstance(value, list):
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            failures.append(("too_many", where))
        for index, item in enumerate(value):
            failures += check_value(schema.get("items", {}), item, f"{where}/{index}")
    if isinstance(value, dict):
        failures += _check_object(schema, value, where)
    return failures


def status_rules(result, kind):
    """Apply the rules that depend on ``status``."""
    list_name = KINDS[kind]
    status = result["status"]
    failures = []
    if status == "ok":
        needed = ["model", list_name]
        if kind == "classifier":
            needed.append("taxonomy_version")
        failures += [
            ("missing_required", f"#/{name}") for name in needed if name not in result
        ]
    else:
        if list_name in result:
            failures.append(("list_on_failure", f"#/{list_name}"))
        if status in STATUSES_WITHOUT_MODEL and "model" in result:
            failures.append(("model_on_failure", "#/model"))
        if "unranked_count" in result:
            failures.append(("count_on_failure", "#/unranked_count"))
    return failures


def _first_out_of_order(keys):
    for index in range(1, len(keys)):
        if keys[index] < keys[index - 1]:
            return index
    return None


def label_rules(labels, label_set):
    """Apply the rules of a classifier's labels."""
    failures = []
    seen = set()
    for index, label in enumerate(labels):
        where = f"#/labels/{index}"
        if label["label_id"] not in label_set:
            failures.append(("label_unknown", f"{where}/label_id"))
        if label["label_id"] in seen:
            failures.append(("label_repeated", f"{where}/label_id"))
        seen.add(label["label_id"])
        if label["uncertain"] != (label["confidence"] < label["threshold"]):
            failures.append(("uncertain_mismatch", f"{where}/uncertain"))
    # UTF-16 code-unit order, as contract :98; reached only when every label
    # passed id_not_scalar (T-020 R5-3), so the encoding never meets a surrogate.
    keys = [
        (-label["confidence"], label["label_id"].encode("utf-16-be"))
        for label in labels
    ]
    wrong = _first_out_of_order(keys)
    if wrong is not None:
        failures.append(("order_wrong", f"#/labels/{wrong}"))
    return failures


def match_rules(matches):
    """Apply the rules of a matcher's list."""
    failures = []
    seen = set()
    for index, match in enumerate(matches):
        where = f"#/matches/{index}"
        key = match["record"]["id"]
        if key in seen:
            failures.append(("record_repeated", f"{where}/record"))
        seen.add(key)
        if ("threshold" in match) != ("uncertain" in match):
            failures.append(("pair_incomplete", where))
        elif "threshold" in match:
            if match["uncertain"] != (match["score"] < match["threshold"]):
                failures.append(("uncertain_mismatch", f"{where}/uncertain"))
    for index, match in enumerate(matches):
        if match["rank"] != index + 1:
            failures.append(("rank_wrong", f"#/matches/{index}/rank"))
            break
    # UTF-16 code-unit order, as Kotlin's String.compareTo (RSa1:6). Every id
    # passed id_not_scalar in layer 1, so the encoding never meets a surrogate.
    keys = [
        (-match["score"], match["record"]["id"].encode("utf-16-be"))
        for match in matches
    ]
    wrong = _first_out_of_order(keys)
    if wrong is not None:
        failures.append(("order_wrong", f"#/matches/{wrong}"))
    return failures


def check(result, kind, label_set):
    """List every ``(reason, json_path)`` failure of one result, text or object."""
    if kind not in KINDS:
        raise ValueError("kind is 'classifier' or 'matcher'")
    if isinstance(result, str):
        try:
            result = parse(result)
        except ParseError as error:
            return [(error.reason, "#")]
    schema = load_schema(kind)
    failures = schema_problems(schema) or check_value(schema, result)
    if failures:
        return failures
    failures = status_rules(result, kind)
    items = result.get(KINDS[kind])
    if result["status"] == "ok" and items is not None:
        if kind == "classifier":
            failures += label_rules(items, label_set)
        else:
            failures += match_rules(items)
    return failures
