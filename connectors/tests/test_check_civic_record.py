"""Offline tests for the civic record checker and the civic record schema.

Every example here is synthetic, so a pass shows behavior against made-up
records only. It shows nothing about any real source. Any real network
connection fails the test.
"""

import copy
import importlib.util
import json
import socket
import sys
from pathlib import Path

import pytest

CONNECTORS = Path(__file__).resolve().parent.parent
CHECKER = CONNECTORS / "check_civic_record.py"
SCHEMA_DIR = CONNECTORS.parent / "schemas" / "civic_record"
SCHEMA = SCHEMA_DIR / "civic_record.schema.json"
EXAMPLES = SCHEMA_DIR / "examples"

FOUR_OBSERVED_FIELDS = {"municipality", "source_id", "source_link", "retrieved_at"}
ROW_FIELDS = {
    "municipality",
    "jurisdiction_kind",
    "body_name",
    "source_id",
    "source_link",
    "official_page_link",
    "retrieved_at",
    "content_hash",
    "meeting_date",
    "item_identifier",
    "title",
    "text",
}
# Each invalid example has one defect, named by its file name and by the single
# failure the checker must give: (reason, place).
INVALID = {
    "missing_source_link": ("missing_required", "#/source_link"),
    "missing_source_id": ("missing_required", "#/source_id"),
    "missing_retrieved_at": ("missing_required", "#/retrieved_at"),
    "missing_municipality": ("missing_required", "#/municipality"),
    "link_not_https": ("pattern_mismatch", "#/source_link"),
    "empty_source_id": ("pattern_mismatch", "#/source_id"),
    "retrieved_at_not_utc": ("pattern_mismatch", "#/retrieved_at"),
    "unknown_field": ("unknown_field", "#/synthetic_extra_field"),
    "item_identifier_space": ("pattern_mismatch", "#/item_identifier"),
}


def load_checker():
    """Import the checker from its file."""
    spec = importlib.util.spec_from_file_location("check_civic_record", CHECKER)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


checker = load_checker()


def refuse_network(*args, **kwargs):
    """Fail any attempt to reach the network."""
    raise AssertionError("a test tried to use the network")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Block real connections and name lookups in every test."""
    monkeypatch.setattr(socket.socket, "connect", refuse_network)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse_network)
    monkeypatch.setattr(socket, "create_connection", refuse_network)
    monkeypatch.setattr(socket, "getaddrinfo", refuse_network)


def read(path):
    """Read one JSON file."""
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(name="schema")
def schema_fixture():
    """Return a fresh copy of the schema."""
    return copy.deepcopy(read(SCHEMA))


def example(name):
    """Read one example by the part of its file name after civic_record_."""
    return read(EXAMPLES / f"civic_record_{name}.json")


def reasons(failures):
    """List the (reason, place) pairs of failures."""
    return [(failure.reason, failure.where) for failure in failures]


def test_the_schema_is_usable_and_has_a_version(schema):
    """The shipped schema has no problem and its version is v0.2."""
    assert checker.check_schema(schema) == []
    assert checker.schema_version(schema) == "v0.2"


@pytest.mark.parametrize(
    "name",
    ["valid_api_source", "valid_document_source", "valid_item_identifier_space"],
)
def test_every_valid_example_passes(schema, name):
    """Every valid example passes."""
    assert checker.check_record(schema, example(name)) == []


def test_a_record_with_only_the_four_l323_fields_passes(schema):
    """A record with the four fields L323 stored passes."""
    record = example("valid_api_source")
    assert set(record) == FOUR_OBSERVED_FIELDS
    assert checker.check_record(schema, record) == []


def test_a_record_without_a_source_url_is_rejected(schema):
    """The row's check: no source URL, no pass."""
    record = example("valid_api_source")
    del record["source_link"]
    assert reasons(checker.check_record(schema, record)) == [
        ("missing_required", "#/source_link")
    ]


@pytest.mark.parametrize("name", sorted(INVALID))
def test_each_invalid_example_fails_for_its_named_reason(schema, name):
    """Each invalid example gives exactly its one named failure."""
    failures = checker.check_record(schema, example(f"invalid_{name}"))
    assert reasons(failures) == [INVALID[name]]


def test_every_invalid_file_on_disk_is_named_in_the_tests():
    """No invalid example is left without a named defect, and none is missing."""
    on_disk = {
        path.stem.removeprefix("civic_record_invalid_")
        for path in EXAMPLES.glob("civic_record_invalid_*.json")
    }
    assert on_disk == set(INVALID)


def test_examples_are_synthetic_and_use_a_reserved_host():
    """Every address in an example is on the reserved .invalid host."""
    for path in EXAMPLES.glob("*.json"):
        for value in read(path).values():
            if isinstance(value, str) and value.startswith("http"):
                assert "://example.invalid/" in value, path.name


def test_the_schema_lists_every_field_of_the_row(schema):
    """The schema holds the row's fields and the link rule's two required ones."""
    assert set(schema["properties"]) == ROW_FIELDS
    assert set(schema["required"]) == FOUR_OBSERVED_FIELDS
    assert schema["additionalProperties"] is False


def test_the_official_page_is_optional_and_open(schema):
    """The official page is not required, and a record passes with it."""
    assert "official_page_link" not in schema["required"]
    record = example("valid_api_source")
    record["official_page_link"] = "https://example.invalid/meetings/synthetic"
    assert checker.check_record(schema, record) == []


def test_every_field_cites_a_source_or_says_unsettled(schema):
    """Each field's description names its source line or says unsettled."""
    for name, field in schema["properties"].items():
        assert "source:" in field["description"].lower(), name
    unsettled = schema["properties"]["content_hash"]["description"].lower()
    assert "unsettled" in unsettled


@pytest.mark.parametrize("field", ["title", "content_hash", "official_page_link"])
def test_null_is_not_accepted_for_an_optional_field(schema, field):
    """An optional field holds its value or is absent; null is wrong."""
    record = example("valid_api_source")
    record[field] = None
    assert reasons(checker.check_record(schema, record)) == [
        ("wrong_type", f"#/{field}")
    ]


def test_a_pattern_ends_at_the_end_of_the_text(schema):
    """A trailing line break does not slip past a final dollar sign."""
    record = example("valid_api_source")
    record["source_id"] = "9000001\n"
    assert reasons(checker.check_record(schema, record)) == [
        ("pattern_mismatch", "#/source_id")
    ]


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
def test_an_item_identifier_takes_only_single_inner_spaces(schema, identifier):
    """Any space other than a single inner one is a pattern mismatch."""
    record = example("valid_api_source")
    record["item_identifier"] = identifier
    assert reasons(checker.check_record(schema, record)) == [
        ("pattern_mismatch", "#/item_identifier")
    ]


def test_a_bad_optional_value_is_rejected(schema):
    """An optional field that is present must still match its pattern."""
    record = example("valid_api_source")
    record["content_hash"] = "ABC"
    record["meeting_date"] = "01/02/2030"
    assert reasons(checker.check_record(schema, record)) == [
        ("pattern_mismatch", "#/content_hash"),
        ("pattern_mismatch", "#/meeting_date"),
    ]


def test_a_record_that_is_not_an_object_is_rejected(schema):
    """A list or text where a record belongs is a wrong type."""
    assert reasons(checker.check_record(schema, [])) == [("wrong_type", "#")]
    assert reasons(checker.check_record(schema, "text")) == [("wrong_type", "#")]


@pytest.mark.parametrize("keyword", ["minLength", "format", "items", "$ref", "allOf"])
def test_a_keyword_outside_the_three_classes_is_a_named_failure(schema, keyword):
    """The checker fails closed on any keyword it does not support."""
    schema["properties"]["title"][keyword] = 1
    problems = checker.check_schema(schema)
    assert ("schema_keyword_not_supported", f"#/properties/title/{keyword}") in (
        reasons(problems)
    )


def test_a_top_level_keyword_outside_the_classes_is_a_named_failure(schema):
    """The same rule holds at the top of the schema."""
    schema["oneOf"] = []
    assert ("schema_keyword_not_supported", "#/oneOf") in reasons(
        checker.check_schema(schema)
    )


def test_unusable_keyword_values_are_named_failures(schema):
    """A bad type, pattern or required list is a named failure."""
    schema["properties"]["title"]["type"] = "integer"
    schema["properties"]["text"]["pattern"] = "("
    schema["required"] = ["not_a_property"]
    found = reasons(checker.check_schema(schema))
    assert ("schema_not_valid", "#/properties/title/type") in found
    assert ("schema_not_valid", "#/properties/text/pattern") in found
    assert ("schema_not_valid", "#/required") in found


def test_a_missing_version_is_a_named_failure(schema):
    """A schema with no $id, or an $id with no version part, has no version."""
    del schema["$id"]
    assert ("schema_version_missing", "$id") in reasons(checker.check_schema(schema))
    schema["$id"] = "https://civicwindow.invalid/schemas/civic_record/"
    assert ("schema_version_missing", "$id") in reasons(checker.check_schema(schema))


def test_a_missing_file_is_a_named_failure_and_not_a_pass(tmp_path):
    """A file that is not there raises a named error."""
    with pytest.raises(checker.CheckError) as caught:
        checker.load_json(tmp_path / "nothing.json")
    assert caught.value.reason == "file_missing"


def test_an_unreadable_file_is_a_named_failure(tmp_path):
    """A folder in place of a file raises a named error."""
    with pytest.raises(checker.CheckError) as caught:
        checker.load_json(tmp_path)
    assert caught.value.reason == "file_unreadable"


def test_a_file_that_is_not_json_is_a_named_failure(tmp_path):
    """Text that is not JSON raises a named error."""
    path = tmp_path / "broken.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(checker.CheckError) as caught:
        checker.load_json(path)
    assert caught.value.reason == "not_json"


def test_the_command_passes_valid_records_and_prints_the_version(capsys):
    """The command exits 0 when every record passes."""
    valid = [
        str(EXAMPLES / "civic_record_valid_api_source.json"),
        str(EXAMPLES / "civic_record_valid_document_source.json"),
    ]
    assert checker.main(["--schema", str(SCHEMA), *valid]) == 0
    output = capsys.readouterr().out
    assert output.count("OK ") == 2
    assert "schema v0.2" in output


def test_the_command_fails_on_an_invalid_or_missing_record(capsys, tmp_path):
    """The command exits 1 if any record fails or any file is missing."""
    invalid = str(EXAMPLES / "civic_record_invalid_missing_source_link.json")
    missing = str(tmp_path / "nothing.json")
    code = checker.main(["--schema", str(SCHEMA), invalid, missing])
    output = capsys.readouterr().out
    assert code == 1
    assert "missing_required at #/source_link" in output
    assert "file_missing" in output


def test_the_command_fails_on_an_unusable_schema(capsys, tmp_path):
    """A schema with an unsupported keyword stops the command with exit 1."""
    broken = read(SCHEMA)
    broken["minimum"] = 1
    path = tmp_path / "broken.schema.json"
    path.write_text(json.dumps(broken), encoding="utf-8")
    record = str(EXAMPLES / "civic_record_valid_api_source.json")
    assert checker.main(["--schema", str(path), record]) == 1
    assert "schema_keyword_not_supported" in capsys.readouterr().out


def test_the_checker_has_no_network_environment_key_or_write_call():
    """The source has no call that reaches out, reads settings or writes."""
    text = CHECKER.read_text(encoding="utf-8")
    for word in (
        "socket",
        "urllib",
        "http.client",
        "requests",
        "subprocess",
        "os.environ",
        "getenv",
        "netrc",
        "Authorization",
        "write_text",
        "write_bytes",
        "open(",
    ):
        assert word not in text, word


def test_the_checker_uses_only_the_standard_library():
    """Every import in the checker is a standard library module."""
    names = set()
    for line in CHECKER.read_text(encoding="utf-8").splitlines():
        if line.startswith("import "):
            names.add(line.split()[1].split(".")[0])
        elif line.startswith("from "):
            names.add(line.split()[1].split(".")[0])
    assert names <= set(sys.stdlib_module_names)
