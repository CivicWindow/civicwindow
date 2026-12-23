"""Offline tests for the ZIP lookup builder and match rule (ticket L376).

Every place, ZIP code, GEOID and name here is made up, and no real Census row is
copied. The shared match cases are in contracts/src/test/resources/zip_lookup_cases.tsv;
the Kotlin tests are to read it when the Kotlin side is built, so the two cannot drift
apart (Z-16). The builder runs here only through its functions and main(argv), never
from the command line. Any real network connection fails the test.
"""

import ast
import hashlib
import importlib.util
import json
import re
import socket
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

CONNECTORS = Path(__file__).resolve().parent.parent
REPO = CONNECTORS.parent
MATCH = CONNECTORS / "zip_lookup_match.py"
BUILDER = CONNECTORS / "build_zip_lookup.py"
FORMAT_NOTE = CONNECTORS / "registry" / "zip_lookup_format.md"
RESOURCES = REPO / "contracts" / "src" / "test" / "resources"
SHARED_CASES = RESOURCES / "zip_lookup_cases.tsv"

LIMITS_TEXT = (
    "A ZCTA approximates a ZIP code's area and is not the ZIP code. The match is "
    "approximate: for some addresses it can miss or add a jurisdiction. The manual "
    "list is always offered."
)
NOTICE_TEXT = (
    "Filtered to CivicWindow's supported jurisdictions; not produced or endorsed "
    "by the U.S. Census Bureau."
)
PLACE_CREDIT = (
    'Source: U.S. Census Bureau, "2020 ZCTA to Place Relationship File '
    '(tab20_zcta520_place20_natl.txt)," 2020 Census ZIP Code Tabulation Area '
    "Relationship Files, 2020, https://example.invalid/place, accessed 2030-01-01."
)
CREDIT_TEMPLATE = (
    'Source: {author}, "{title} ({file})," {product}, {vintage}, {url}, '
    "accessed {accessed}."
)
NAME_RULE = (
    "A name never changes while its place is supported, and no two places share one."
)
FILE_RULE = "An unreadable or empty file never means that a place was dropped."
CREDIT_FIELDS = (
    "author",
    "title",
    "file",
    "product",
    "vintage",
    "url",
    "accessed",
    "layout_url",
)
OPTIONS = ("--place-file", "--county-file", "--supported-file", "--out")
CASE_PREFIXES = ("z1_", "z2_", "z3_", "z4_", "z6_", "z7_", "z8_", "z9_", "z10_")


def load_module(name, path):
    """Import a module from its file."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


twin = load_module("zip_lookup_match", MATCH)
builder = load_module("build_zip_lookup", BUILDER)


def refuse_network(*args, **kwargs):
    """Fail any attempt to reach the network."""
    raise AssertionError("a test tried to use the network")


def refuse_io(*args, **kwargs):
    """Fail any attempt to open a file."""
    raise AssertionError("the match tried to open a file")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Block real connections and name lookups in every test."""
    monkeypatch.setattr(socket.socket, "connect", refuse_network)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse_network)
    monkeypatch.setattr(socket, "create_connection", refuse_network)
    monkeypatch.setattr(socket, "getaddrinfo", refuse_network)


# --- The shared cases of the match rule (Z-1 to Z-10, and the Python half of Z-16)

ESCAPE = re.compile(r"\\u([0-9a-fA-F]{4})")


def unescape(text):
    """Turn each backslash-u escape of the case file into its character."""
    return ESCAPE.sub(lambda hit: chr(int(hit.group(1), 16)), text)


def parse_expected(text):
    """Turn the expected field of a case into a comparable value."""
    if text == "input_invalid":
        return text
    if text == "-":
        return []
    result = []
    for item in text.split(","):
        key, share, partial = item.split(":")
        result.append((key, float(share), partial == "true"))
    return result


def outcome(result):
    """Turn a match result into the comparable form of a case."""
    if isinstance(result, str):
        return result
    return [(item.key, item.share, item.partial) for item in result]


def read_shared_cases():
    """Read the shared case file into a lookup and its cases."""
    jurisdictions = {}
    zips = {}
    cases = []
    for line in SHARED_CASES.read_text(encoding="ascii").splitlines():
        if line == "" or line.startswith("#"):
            continue
        fields = line.split("\t")
        record = fields[0]
        if record == "J":
            key, name, kind, state = fields[1:]
            jurisdictions[key] = twin.Jurisdiction(key, name, kind, state)
        elif record == "Z":
            zip_code, key, share = fields[1:]
            zips.setdefault(zip_code, []).append((key, float(share)))
        elif record == "T":
            name, text, expected = fields[1:]
            cases.append((name, unescape(text), parse_expected(expected)))
        else:
            raise AssertionError("an unknown record type in the case file")
    frozen = {zip_code: tuple(pairs) for zip_code, pairs in zips.items()}
    return twin.Lookup(jurisdictions, frozen), cases


LOOKUP, CASES = read_shared_cases()
CASE_IDS = [case[0] for case in CASES]


@pytest.mark.parametrize(("name", "text", "expected"), CASES, ids=CASE_IDS)
def test_shared_cases(name, text, expected):
    """Check that the match gives each shared case its expected result (Z-16)."""
    result = twin.match(text, LOOKUP)
    assert outcome(result) == expected
    if expected == "input_invalid":
        assert result is twin.INPUT_INVALID


def test_shared_cases_cover_every_ticket_case():
    """Check that the case file holds a case for each of Z-1 to Z-10."""
    for prefix in CASE_PREFIXES:
        assert any(name.startswith(prefix) for name in CASE_IDS), prefix
    assert len(CASE_IDS) == len(set(CASE_IDS))
    for name in (
        "cut_just_below_0_01_is_dropped",
        "cut_at_0_01_is_kept",
        "partial_just_below_0_99",
        "partial_at_0_99_is_whole",
    ):
        assert name in CASE_IDS


def test_whole_city_in_an_unsupported_state_carries_its_state():
    """Check Z-1 and Z-5: one city, whole, with its state set and no state entry."""
    result = twin.match("00002", LOOKUP)
    assert [(item.key, item.kind, item.state) for item in result] == [
        ("synthetic-city-c", "city", "SB")
    ]
    assert result[0].partial is False


def test_match_holds_the_name_kind_and_state_of_the_file():
    """Check Z-4: a city and then its state, each with the file's own fields."""
    city, state = twin.match("00004", LOOKUP)
    assert (city.key, city.name, city.kind, city.state) == (
        "synthetic-city-a",
        "Synthetic City A",
        "city",
        "SA",
    )
    assert (state.key, state.name, state.kind, state.state) == (
        "synthetic-state-sa",
        "Synthetic State SA",
        "state",
        "SA",
    )


def small_lookup(share):
    """Return a lookup whose one ZIP code holds one city at the given share."""
    city = twin.Jurisdiction("synthetic-city-a", "Synthetic City A", "city", "SA")
    return twin.Lookup(
        {city.key: city},
        {"00001": ((city.key, share),)},
    )


@pytest.mark.parametrize(
    ("share", "kept", "partial"),
    [
        (0.009, False, None),
        (0.0099, False, None),
        (0.01, True, True),
        (0.5, True, True),
        (0.989, True, True),
        (0.9899, True, True),
        (0.99, True, False),
        (1.0, True, False),
    ],
)
def test_the_two_cuts_sit_at_0_01_and_0_99(share, kept, partial):
    """Check that a share is kept from 0.01 and is partial below 0.99 (A-5)."""
    result = twin.match("00001", small_lookup(share))
    if not kept:
        assert result == []
        return
    assert [(item.share, item.partial) for item in result] == [(share, partial)]


def test_there_is_no_cap_on_the_number_of_matches():
    """Check A-5: a ZIP code with many places gets all of them, in name order."""
    cities = {}
    pairs = []
    for number in range(25):
        key = f"synthetic-city-{number:02d}"
        name = f"Synthetic City {number:02d}"
        cities[key] = twin.Jurisdiction(key, name, "city", "SA")
        pairs.append((key, 0.04))
    lookup = twin.Lookup(cities, {"00001": tuple(pairs)})
    result = twin.match("00001", lookup)
    assert [item.key for item in result] == sorted(cities)


def test_zip_plus_four_is_the_same_as_its_first_five_digits():
    """Check Z-9: a ZIP+4 gives the list of its first five digits."""
    for zip_code in ("00001", "00003", "00099"):
        assert twin.match(f"{zip_code}-1234", LOOKUP) == twin.match(zip_code, LOOKUP)


def test_equal_shares_keep_the_same_order_on_every_run():
    """Check Z-10: equal shares are ordered by name, whatever the file's order."""
    keys = ["synthetic-city-d", "synthetic-city-b", "synthetic-city-a"]
    first = [item.key for item in twin.match("00011", LOOKUP)]
    assert first == sorted(keys)
    for _ in range(5):
        assert [item.key for item in twin.match("00011", LOOKUP)] == first
    reordered = twin.Lookup(
        LOOKUP.jurisdictions,
        {"00011": tuple((key, 0.5) for key in keys)},
    )
    assert [item.key for item in twin.match("00011", reordered)] == first


REFUSED_INPUTS = [
    "1234",
    "123456",
    "12a45",
    " 12345",
    "12345 ",
    "12345\n",
    "12345\t",
    "\n12345",
    "12\n345",
    "",
    " ",
    "\u0660\u0660\u0660\u0660\u0661",
    "\uff10\uff10\uff10\uff10\uff11",
    "00001-123",
    "00001-12345",
    "00001-",
    "-12345",
    "00001--1234",
    "00001-1234-5678",
    "1" * 100000,
]
NOT_TEXT = [
    None,
    12345,
    1.5,
    True,
    b"12345",
    bytearray(b"12345"),
    ["00001"],
    ("00001",),
]
REFUSED = REFUSED_INPUTS + NOT_TEXT


@pytest.mark.parametrize(
    "text", REFUSED, ids=[f"input_{number}" for number in range(len(REFUSED))]
)
def test_refused_input_is_one_fixed_code_and_leaves_no_trace(text, caplog, capsys):
    """Check Z-8: the fixed code, no part of the input, no log and no output."""
    result = twin.match(text, LOOKUP)
    assert result is twin.INPUT_INVALID
    assert result == "input_invalid"
    assert caplog.records == []
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_refused_input_never_comes_back_in_any_text_of_the_twin():
    """Check Z-8: no function of the twin builds a text from the input."""
    tree = ast.parse(MATCH.read_text(encoding="utf-8"))
    joined = [node for node in ast.walk(tree) if isinstance(node, ast.JoinedStr)]
    formats = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and node.attr in {"format", "format_map"}
    ]
    assert joined == []
    assert formats == []


# --- Z-11: the match makes no network call and writes no file and no log

BANNED_CALLS = {
    "open",
    "print",
    "input",
    "exec",
    "eval",
    "compile",
    "__import__",
    "getLogger",
    "basicConfig",
    "read_text",
    "write_text",
    "read_bytes",
    "write_bytes",
    "write",
    "read",
    "debug",
    "info",
    "warning",
    "error",
    "exception",
    "critical",
}


def imports_and_calls(path):
    """Return the module names a file imports and the call names it uses."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported = set()
    called = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                called.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                called.add(node.func.attr)
    return imported, called


def test_twin_imports_nothing_that_could_reach_the_outside():
    """Check Z-11: the twin imports only dataclasses and re, and calls no I/O."""
    imported, called = imports_and_calls(MATCH)
    assert imported <= {"dataclasses", "re"}
    assert called.isdisjoint(BANNED_CALLS)


def test_match_opens_no_file_and_writes_no_log_or_output(
    tmp_path, monkeypatch, caplog, capsys
):
    """Check Z-11: during the match, no file opens and nothing is logged or shown."""
    monkeypatch.chdir(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr("builtins.open", refuse_io)
        patch.setattr("io.open", refuse_io)
        for text in ("00001", "00001-1234", "00003", "00099", "bad", "", None):
            twin.match(text, LOOKUP)
    assert list(tmp_path.iterdir()) == []
    assert caplog.records == []
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", "")


def test_match_does_not_change_the_lookup_or_the_input():
    """Check that a match leaves its lookup as it was, so a rerun gives the same."""
    before = (dict(LOOKUP.jurisdictions), dict(LOOKUP.zips))
    first = twin.match("00003", LOOKUP)
    second = twin.match("00003", LOOKUP)
    assert first == second
    assert (dict(LOOKUP.jurisdictions), dict(LOOKUP.zips)) == before


# --- A-6: an unreadable or empty file never reads as "a place was dropped"


def entry(key, name, kind="city", state="SA"):
    """Return one jurisdiction as the file holds it."""
    return {"key": key, "name": name, "kind": kind, "state": state}


def item(key, share):
    """Return one ZIP-code item as the file holds it."""
    return {"j": key, "share": share}


def good_data():
    """Return fresh lookup data of the shape the builder writes."""
    state = entry("synthetic-state-sa", "Synthetic State SA", "state")
    return {
        "format": twin.LOOKUP_FORMAT,
        "version": twin.LOOKUP_VERSION,
        "jurisdictions": [entry("synthetic-city-a", "Synthetic City A"), state],
        "zips": {"00001": [item("synthetic-city-a", 1.0), item(state["key"], 1.0)]},
    }


def broken_data(label):
    """Return lookup data with one fault, named by its label."""
    data = good_data()
    if label == "wrong_format":
        data["format"] = "other"
    elif label == "wrong_version":
        data["version"] = "v9"
    elif label == "no_jurisdictions":
        data["jurisdictions"] = []
    elif label == "no_zips":
        data["zips"] = {}
    elif label == "dangling_key":
        data["zips"]["00002"] = [item("missing", 1.0)]
    elif label == "bad_zip_code":
        data["zips"]["1234"] = [item("synthetic-city-a", 1.0)]
    elif label == "zero_share":
        data["zips"]["00002"] = [item("synthetic-city-a", 0.0)]
    elif label == "share_over_one":
        data["zips"]["00002"] = [item("synthetic-city-a", 1.5)]
    elif label == "share_is_true":
        data["zips"]["00002"] = [item("synthetic-city-a", True)]
    elif label == "share_is_text":
        data["zips"]["00002"] = [item("synthetic-city-a", "0.5")]
    elif label == "empty_item_list":
        data["zips"]["00002"] = []
    elif label == "item_without_share":
        data["zips"]["00002"] = [{"j": "synthetic-city-a"}]
    elif label == "duplicate_key":
        data["jurisdictions"].append(entry("synthetic-city-a", "Synthetic City X"))
    elif label == "duplicate_name_in_any_case":
        data["jurisdictions"].append(entry("synthetic-city-x", "SYNTHETIC CITY A"))
    elif label == "bad_kind":
        data["jurisdictions"].append(entry("synthetic-city-x", "X", kind="county"))
    elif label == "empty_name":
        data["jurisdictions"].append(entry("synthetic-city-x", ""))
    elif label == "missing_state":
        del data["jurisdictions"][0]["state"]
    elif label == "jurisdictions_not_a_list":
        data["jurisdictions"] = "synthetic-city-a"
    elif label == "zips_not_an_object":
        data["zips"] = [["00001"]]
    return data


BROKEN_LABELS = [
    "wrong_format",
    "wrong_version",
    "no_jurisdictions",
    "no_zips",
    "dangling_key",
    "bad_zip_code",
    "zero_share",
    "share_over_one",
    "share_is_true",
    "share_is_text",
    "empty_item_list",
    "item_without_share",
    "duplicate_key",
    "duplicate_name_in_any_case",
    "bad_kind",
    "empty_name",
    "missing_state",
    "jurisdictions_not_a_list",
    "zips_not_an_object",
]


def test_good_lookup_data_is_read():
    """Check that data of the right shape becomes a lookup the match can use."""
    lookup = twin.lookup_from_data(good_data())
    result = twin.match("00001", lookup)
    assert [item.key for item in result] == ["synthetic-city-a", "synthetic-state-sa"]


@pytest.mark.parametrize("label", BROKEN_LABELS)
def test_a_faulty_lookup_is_unavailable_not_empty(label):
    """Check A-6: a faulty or empty file raises lookup_unavailable, never []."""
    with pytest.raises(ValueError) as caught:
        twin.lookup_from_data(broken_data(label))
    assert str(caught.value) == twin.LOOKUP_UNAVAILABLE


@pytest.mark.parametrize("data", [None, [], {}, "text", 7, [good_data()]])
def test_data_that_is_not_a_lookup_is_unavailable(data):
    """Check A-6: data that is not a lookup object raises lookup_unavailable."""
    with pytest.raises(ValueError) as caught:
        twin.lookup_from_data(data)
    assert str(caught.value) == twin.LOOKUP_UNAVAILABLE


def test_an_empty_lookup_cannot_be_made_directly():
    """Check A-6: no Lookup holds no places or no ZIP codes."""
    city = twin.Jurisdiction("synthetic-city-a", "Synthetic City A", "city", "SA")
    for jurisdictions, zips in (
        ({}, {"00001": (("synthetic-city-a", 1.0),)}),
        ({city.key: city}, {}),
        ({}, {}),
    ):
        with pytest.raises(ValueError) as caught:
            twin.Lookup(jurisdictions, zips)
        assert str(caught.value) == twin.LOOKUP_UNAVAILABLE


# --- The builder: made-up input files

SOURCE_LINE = "docs/adr/synthetic-record.md, row: Synthetic City A"
ADR_RECORD = {
    "record": "docs/adr/synthetic-record.md",
    "blob": "a" * 40,
    "status": "Proposed",
}
CENSUS_META = {
    "place": {
        "author": "U.S. Census Bureau",
        "title": "2020 ZCTA to Place Relationship File",
        "file": "tab20_zcta520_place20_natl.txt",
        "product": "2020 Census ZIP Code Tabulation Area Relationship Files",
        "vintage": "2020",
        "url": "https://example.invalid/place",
        "accessed": "2030-01-01",
        "layout_url": "https://example.invalid/layout",
    },
    "county": {
        "author": "U.S. Census Bureau",
        "title": "2020 ZCTA to County Relationship File",
        "file": "tab20_zcta520_county20_natl.txt",
        "product": "2020 Census ZIP Code Tabulation Area Relationship Files",
        "vintage": "2020",
        "url": "https://example.invalid/county",
        "accessed": "2030-01-01",
        "layout_url": "https://example.invalid/layout",
    },
}
PLACE_HEADER = (
    "OID_ZCTA5_20",
    "GEOID_ZCTA5_20",
    "NAMELSAD_ZCTA5_20",
    "AREALAND_ZCTA5_20",
    "AREAWATER_ZCTA5_20",
    "MTFCC_ZCTA5_20",
    "CLASSFP_ZCTA5_20",
    "FUNCSTAT_ZCTA5_20",
    "OID_PLACE_20",
    "GEOID_PLACE_20",
    "NAMELSAD_PLACE_20",
    "AREALAND_PLACE_20",
    "AREAWATER_PLACE_20",
    "MTFCC_PLACE_20",
    "CLASSFP_PLACE_20",
    "FUNCSTAT_PLACE_20",
    "AREALAND_PART",
    "AREAWATER_PART",
)
COUNTY_HEADER = tuple(name.replace("_PLACE_", "_COUNTY_") for name in PLACE_HEADER)


def census_line(header, **values):
    """Return one data line with the given columns filled and the rest empty."""
    return "|".join(values.get(name, "") for name in header)


def place_row(zcta, total, geoid, part):
    """Return one made-up line of the ZCTA-to-place file."""
    return census_line(
        PLACE_HEADER,
        GEOID_ZCTA5_20=zcta,
        AREALAND_ZCTA5_20=total,
        GEOID_PLACE_20=geoid,
        AREALAND_PART=part,
    )


def county_row(zcta, total, geoid, part):
    """Return one made-up line of the ZCTA-to-county file."""
    return census_line(
        COUNTY_HEADER,
        GEOID_ZCTA5_20=zcta,
        AREALAND_ZCTA5_20=total,
        GEOID_COUNTY_20=geoid,
        AREALAND_PART=part,
    )


# Made-up GEOIDs: places 9101001 (city A), 9101002 (city B), 9201001 (city C) and
# 9109999 (not supported); counties 91001 to 91003 (state SA), 92001 and 93001 (not).
PLACE_LINES = [
    place_row("00001", "1000", "9101001", "1000"),
    place_row("00002", "3000", "9101001", "2000"),
    place_row("00002", "3000", "9101002", "1000"),
    place_row("00003", "8000", "9101001", "1000"),
    place_row("00004", "2000", "9101001", "1005"),
    place_row("00005", "1000", "9101002", "5"),
    place_row("00006", "400", "", ""),
    place_row("00007", "500", "9201001", "500"),
    place_row("00008", "700", "9109999", "700"),
    place_row("00008", "700", "9109999", "not a number"),
    place_row("00009", "100", "9101001", "0"),
    place_row("00011", "1000000", "9101001", "1"),
    place_row("", "", "9101001", "999"),
    place_row("", "", "9101002", "5"),
]
COUNTY_LINES = [
    county_row("00001", "1000", "91001", "1000"),
    county_row("00002", "3000", "91001", "1000"),
    county_row("00002", "3000", "91002", "1000"),
    county_row("00004", "2000", "91001", "1005"),
    county_row("00006", "400", "93001", "400"),
    county_row("00010", "900", "91003", "900"),
    county_row("", "", "91001", "55"),
]
EXPECTED_ZIPS = {
    "00001": [("synthetic-city-a", 1.0), ("synthetic-state-sa", 1.0)],
    "00002": [
        ("synthetic-city-a", 0.667),
        ("synthetic-city-b", 0.333),
        ("synthetic-state-sa", 0.667),
    ],
    "00003": [("synthetic-city-a", 0.125)],
    "00004": [("synthetic-city-a", 0.503), ("synthetic-state-sa", 0.503)],
    "00005": [("synthetic-city-b", 0.005)],
    "00007": [("synthetic-city-c", 1.0)],
    "00010": [("synthetic-state-sa", 1.0)],
}


def supported_row(key, name, kind, state, geoid):
    """Return one entry of the made-up supported-set file."""
    return {
        "key": key,
        "name": name,
        "kind": kind,
        "state": state,
        "geoid": geoid,
        "source_line": SOURCE_LINE,
    }


SUPPORTED_PLACES = (
    ("synthetic-city-a", "Synthetic City A", "city", "SA", "9101001"),
    ("synthetic-city-b", "Synthetic City B", "city", "SA", "9101002"),
    ("synthetic-city-c", "Synthetic City C", "city", "SB", "9201001"),
    ("synthetic-state-sa", "Synthetic State SA", "state", "SA", "91"),
)


def supported_data():
    """Return a fresh made-up supported-set file."""
    return {
        "format": builder.SUPPORTED_SET_FORMAT,
        "version": builder.SUPPORTED_SET_VERSION,
        "supported_set": dict(ADR_RECORD),
        "census_files": {
            "place": dict(CENSUS_META["place"]),
            "county": dict(CENSUS_META["county"]),
        },
        "entries": [supported_row(*place) for place in SUPPORTED_PLACES],
    }


def write_census(path, header, lines, delimiter="|", encoding="utf-8"):
    """Write a made-up Census file as bytes, so its line ends never change."""
    text = "\n".join(["|".join(header), *lines]) + "\n"
    path.write_bytes(text.replace("|", delimiter).encode(encoding))


def write_json(path, data):
    """Write a JSON file as UTF-8 bytes."""
    path.write_bytes(json.dumps(data, indent=2).encode("utf-8"))


def make_inputs(tmp_path, supported=None):
    """Write a full set of made-up input files and name the output path."""
    inputs = SimpleNamespace(
        place=tmp_path / "place.txt",
        county=tmp_path / "county.txt",
        supported=tmp_path / "supported.json",
        out=tmp_path / "zip_lookup.json",
    )
    write_census(inputs.place, PLACE_HEADER, PLACE_LINES)
    write_census(inputs.county, COUNTY_HEADER, COUNTY_LINES)
    write_json(inputs.supported, supported or supported_data())
    return inputs


def argv_of(inputs, leave_out=None):
    """Return the four options of the builder, less the one left out."""
    values = {
        "--place-file": inputs.place,
        "--county-file": inputs.county,
        "--supported-file": inputs.supported,
        "--out": inputs.out,
    }
    argv = []
    for option, value in values.items():
        if option != leave_out:
            argv += [option, str(value)]
    return argv


def pairs_of(lookup):
    """Turn the zips of a built lookup into plain (key, share) pairs."""
    result = {}
    for zip_code, items in lookup["zips"].items():
        result[zip_code] = [(one["j"], one["share"]) for one in items]
    return result


def build(inputs, supported=None):
    """Run the builder's function on the made-up files."""
    return builder.build_lookup(
        inputs.place, inputs.county, supported or supported_data()
    )


@pytest.mark.parametrize(
    ("part", "total", "expected"),
    [
        (1, 1, 1.0),
        (1005, 2000, 0.503),
        (1, 16, 0.063),
        (1, 2000, 0.001),
        (2, 3, 0.667),
        (1, 3, 0.333),
        (5, 1000, 0.005),
        (989, 1000, 0.989),
        (99, 100, 0.99),
        (1, 8, 0.125),
        (1, 1000000, 0.0),
        (0, 100, 0.0),
    ],
)
def test_share_is_rounded_half_up_to_three_places(part, total, expected):
    """Check Z-13: the share is part over total, rounded half up to 3 places."""
    assert builder.share_of(part, total) == expected


def test_builder_writes_the_hand_computed_lookup(tmp_path):
    """Check Z-13: shares, rounding, the state sum and rows left out, by hand."""
    built = build(make_inputs(tmp_path))
    assert pairs_of(built.lookup) == EXPECTED_ZIPS
    assert list(built.lookup["zips"]) == sorted(EXPECTED_ZIPS)


def test_state_share_is_summed_before_it_is_rounded(tmp_path):
    """Check Z-13: two counties of 1000 in 3000 give 0.667, not 0.333 twice."""
    built = build(make_inputs(tmp_path))
    state = [one for one in built.lookup["zips"]["00002"] if one["j"].endswith("sa")]
    assert [one["share"] for one in state] == [0.667]


def test_builder_writes_no_row_outside_the_input_set(tmp_path):
    """Check Z-15: no key, ZIP code or place outside the supported set appears."""
    inputs = make_inputs(tmp_path)
    built = build(inputs)
    keys = {row["key"] for row in supported_data()["entries"]}
    used = {one["j"] for items in built.lookup["zips"].values() for one in items}
    assert used <= keys
    assert {row["key"] for row in built.lookup["jurisdictions"]} == keys
    for absent in ("00006", "00008", "00009", "00011"):
        assert absent not in built.lookup["zips"]
    text = builder.encode_lookup(built.lookup).decode("ascii")
    for geoid in ("9109999", "93001", "92001"):
        assert geoid not in text


def test_a_zero_part_is_not_a_pair(tmp_path):
    """Check that a place with no overlapping land gives no pair for the ZIP code."""
    built = build(make_inputs(tmp_path))
    assert "00009" not in built.lookup["zips"]


def test_slivers_stay_in_the_file_and_are_listed_for_review(tmp_path, capsys):
    """Check Z-7 and W-2: the file keeps a sliver and the builder lists each one."""
    inputs = make_inputs(tmp_path)
    built = build(inputs)
    assert ("00005", "synthetic-city-b", 0.005) in built.review
    assert built.review == [
        ("00005", "synthetic-city-b", 0.005),
        ("00011", "synthetic-city-a", 0.0),
    ]
    assert builder.main(argv_of(inputs)) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "00005 synthetic-city-b 0.005" in lines
    assert "00011 synthetic-city-a 0.000" in lines


def test_no_state_entry_means_one_file_and_no_county_read(tmp_path):
    """Check Z-15: with no state source, the county file is not read or recorded."""
    inputs = make_inputs(tmp_path)
    data = supported_data()
    data["entries"] = [row for row in data["entries"] if row["kind"] == "city"]
    built = builder.build_lookup(inputs.place, tmp_path / "missing.txt", data)
    files = built.lookup["source"]["files"]
    assert [one["file"] for one in files] == ["tab20_zcta520_place20_natl.txt"]
    assert built.skipped == {"place": 2, "county": None}
    kinds = {row["kind"] for row in built.lookup["jurisdictions"]}
    assert kinds == {"city"}
    used = {one["j"] for items in built.lookup["zips"].values() for one in items}
    assert not any(key.startswith("synthetic-state") for key in used)


def test_a_state_entry_records_both_files_place_first(tmp_path):
    """Check that a build with a state source records the place and county files."""
    built = build(make_inputs(tmp_path))
    files = built.lookup["source"]["files"]
    assert [one["file"] for one in files] == [
        "tab20_zcta520_place20_natl.txt",
        "tab20_zcta520_county20_natl.txt",
    ]


def test_columns_are_found_by_name_not_by_position(tmp_path):
    """Check that a file whose columns are in another order gives the same lookup."""
    inputs = make_inputs(tmp_path)
    plain = build(inputs)
    flipped_place = ["|".join(reversed(line.split("|"))) for line in PLACE_LINES]
    flipped_county = ["|".join(reversed(line.split("|"))) for line in COUNTY_LINES]
    write_census(inputs.place, PLACE_HEADER[::-1], flipped_place)
    write_census(inputs.county, COUNTY_HEADER[::-1], flipped_county)
    assert pairs_of(build(inputs).lookup) == pairs_of(plain.lookup)


def test_a_byte_order_mark_at_the_start_of_a_file_is_ignored(tmp_path):
    """Check that a file with a byte-order mark gives the same lookup as one without."""
    inputs = make_inputs(tmp_path)
    plain = build(inputs)
    write_census(inputs.place, PLACE_HEADER, PLACE_LINES, encoding="utf-8-sig")
    write_census(inputs.county, COUNTY_HEADER, COUNTY_LINES, encoding="utf-8-sig")
    assert inputs.place.read_bytes().startswith(b"\xef\xbb\xbf")
    assert pairs_of(build(inputs).lookup) == pairs_of(plain.lookup)


def test_rows_with_an_empty_zip_column_are_skipped_and_counted(tmp_path):
    """Check that rows with an empty GEOID_ZCTA5_20 are skipped."""
    built = build(make_inputs(tmp_path))
    assert built.skipped == {"place": 2, "county": 1}
    assert pairs_of(built.lookup) == EXPECTED_ZIPS


# --- Z-14: a wrong file stops the build with bad_data and writes nothing

HEADER_FAULTS = [
    "place_missing_column",
    "place_repeated_column",
    "place_wrong_delimiter",
    "place_first_data_row_as_header",
    "place_empty_file",
    "place_gets_the_county_header",
    "county_missing_column",
    "county_wrong_delimiter",
    "county_empty_file",
    "county_gets_the_place_header",
]


def apply_header_fault(label, inputs):
    """Replace one made-up file with a file whose header is wrong."""
    if label == "place_missing_column":
        header = [name for name in PLACE_HEADER if name != "AREALAND_PART"]
        write_census(inputs.place, header, PLACE_LINES)
    elif label == "place_repeated_column":
        write_census(inputs.place, [*PLACE_HEADER, "GEOID_PLACE_20"], PLACE_LINES)
    elif label == "place_wrong_delimiter":
        write_census(inputs.place, PLACE_HEADER, PLACE_LINES, delimiter=",")
    elif label == "place_first_data_row_as_header":
        first = place_row("SENTINEL_A", "SENTINEL_B", "9101001", "SENTINEL_C")
        write_census(inputs.place, first.split("|"), PLACE_LINES)
    elif label == "place_empty_file":
        inputs.place.write_bytes(b"")
    elif label == "place_gets_the_county_header":
        write_census(inputs.place, COUNTY_HEADER, PLACE_LINES)
    elif label == "county_missing_column":
        header = [name for name in COUNTY_HEADER if name != "GEOID_COUNTY_20"]
        write_census(inputs.county, header, COUNTY_LINES)
    elif label == "county_wrong_delimiter":
        write_census(inputs.county, COUNTY_HEADER, COUNTY_LINES, delimiter=",")
    elif label == "county_empty_file":
        inputs.county.write_bytes(b"")
    elif label == "county_gets_the_place_header":
        write_census(inputs.county, PLACE_HEADER, COUNTY_LINES)


ROW_FAULTS = [
    ("place", "row_too_short", ["SENTINEL_A|SENTINEL_B"]),
    ("place", "row_too_long", [place_row("00020", "100", "9101001", "5") + "|S_C"]),
    ("place", "area_not_a_number", [place_row("00020", "SENTINEL_D", "9101001", "5")]),
    (
        "place",
        "part_not_a_number",
        [place_row("00020", "100", "9101001", "SENTINEL_E")],
    ),
    ("place", "area_with_a_sign", [place_row("00020", "-100", "9101001", "5")]),
    ("place", "area_with_a_decimal", [place_row("00020", "100.5", "9101001", "5")]),
    ("place", "zip_not_five_digits", [place_row("SENTINEL_F", "100", "9101001", "5")]),
    ("place", "zip_four_digits", [place_row("1234", "100", "9101001", "5")]),
    ("place", "part_over_total", [place_row("00020", "100", "9101001", "101")]),
    ("place", "total_zero", [place_row("00020", "0", "9101001", "0")]),
    (
        "place",
        "total_differs_between_rows",
        [place_row("00001", "1001", "9101001", "1")],
    ),
    (
        "place",
        "place_code_wrong_length",
        [place_row("00020", "100", "SENTINEL_G", "5")],
    ),
    ("place", "place_code_not_digits", [place_row("00020", "100", "91X1001", "5")]),
    ("county", "county_row_too_short", ["SENTINEL_H|SENTINEL_I"]),
    (
        "county",
        "county_code_wrong_length",
        [county_row("00020", "100", "SENTINEL_J", "5")],
    ),
    (
        "county",
        "state_sum_over_total",
        [
            county_row("00020", "100", "91001", "60"),
            county_row("00020", "100", "91002", "60"),
        ],
    ),
]
ROW_FAULT_IDS = [fault[1] for fault in ROW_FAULTS]


def check_stops(inputs, capsys):
    """Run main and check that it stops with bad_data and writes nothing."""
    code = builder.main(argv_of(inputs))
    captured = capsys.readouterr()
    assert code == 1
    assert captured.err.startswith("bad_data: ")
    assert "SENTINEL" not in captured.err + captured.out
    assert not inputs.out.exists()
    return captured.err


@pytest.mark.parametrize("label", HEADER_FAULTS)
def test_wrong_header_stops_with_bad_data_and_writes_nothing(label, tmp_path, capsys):
    """Check Z-14: a wrong header stops the build, shows no row, writes nothing."""
    inputs = make_inputs(tmp_path)
    apply_header_fault(label, inputs)
    message = check_stops(inputs, capsys)
    assert "header" in message


def test_build_lookup_raises_bad_data_on_a_wrong_header(tmp_path):
    """Check Z-14: the function raises BadDataError, whose text starts with bad_data."""
    inputs = make_inputs(tmp_path)
    apply_header_fault("place_missing_column", inputs)
    with pytest.raises(builder.BadDataError) as caught:
        build(inputs)
    assert str(caught.value).startswith("bad_data: ")
    assert "AREALAND_PART" in str(caught.value)


@pytest.mark.parametrize(("which", "label", "lines"), ROW_FAULTS, ids=ROW_FAULT_IDS)
def test_a_bad_row_stops_with_bad_data_and_shows_no_value(
    which, label, lines, tmp_path, capsys
):
    """Check that a bad row stops the build, with no row value in the text."""
    inputs = make_inputs(tmp_path)
    if which == "place":
        write_census(inputs.place, PLACE_HEADER, [*PLACE_LINES, *lines])
    else:
        write_census(inputs.county, COUNTY_HEADER, [*COUNTY_LINES, *lines])
    message = check_stops(inputs, capsys)
    for value in ("91X1001", "1001", "100.5", "-100", "1234"):
        assert value not in message


def test_a_missing_or_unreadable_census_file_stops_with_bad_data(tmp_path, capsys):
    """Check that a file that is not there, or not UTF-8 text, stops the build."""
    inputs = make_inputs(tmp_path)
    inputs.place.unlink()
    assert "--place-file" in check_stops(inputs, capsys)
    inputs = make_inputs(tmp_path)
    inputs.county.write_bytes(b"\xff\xfe\x00\x80 SENTINEL")
    assert "--county-file" in check_stops(inputs, capsys)


def test_a_result_with_no_zip_codes_is_bad_data_not_an_empty_file(tmp_path, capsys):
    """Check A-6: files that match no supported place never give an empty lookup."""
    inputs = make_inputs(tmp_path)
    unmatched_place = [place_row("00008", "700", "9109999", "7")]
    unmatched_county = [county_row("00006", "4", "93001", "4")]
    write_census(inputs.place, PLACE_HEADER, unmatched_place)
    write_census(inputs.county, COUNTY_HEADER, unmatched_county)
    check_stops(inputs, capsys)


# --- The supported-set input file (W-3)

SUPPORTED_FAULTS = [
    "not_an_object",
    "wrong_format",
    "wrong_version",
    "no_entries",
    "entries_not_a_list",
    "entry_not_an_object",
    "missing_geoid",
    "empty_name",
    "extra_field",
    "bad_kind",
    "bad_state_code",
    "city_geoid_short",
    "city_geoid_not_digits",
    "state_geoid_long",
    "duplicate_key",
    "duplicate_name_in_any_case",
    "duplicate_geoid",
    "two_state_entries_for_one_state",
    "key_with_a_space",
    "empty_source_line",
    "no_record",
    "empty_blob",
    "no_census_files",
    "no_place_file_record",
    "no_county_file_record_for_a_state",
    "census_file_not_an_object",
    "census_file_unknown_field",
    "accessed_not_a_date",
]


def break_supported(label):
    """Return supported-set data with one fault, named by its label."""
    data = supported_data()
    entries = data["entries"]
    if label == "not_an_object":
        return ["SENTINEL"]
    if label == "wrong_format":
        data["format"] = "SENTINEL"
    elif label == "wrong_version":
        data["version"] = "SENTINEL"
    elif label == "no_entries":
        data["entries"] = []
    elif label == "entries_not_a_list":
        data["entries"] = {"SENTINEL": 1}
    elif label == "entry_not_an_object":
        entries[0] = "SENTINEL"
    elif label == "missing_geoid":
        del entries[0]["geoid"]
    elif label == "empty_name":
        entries[0]["name"] = ""
    elif label == "extra_field":
        entries[0]["SENTINEL"] = "x"
    elif label == "bad_kind":
        entries[0]["kind"] = "SENTINEL"
    elif label == "bad_state_code":
        entries[0]["state"] = "sa"
    elif label == "city_geoid_short":
        entries[0]["geoid"] = "910100"
    elif label == "city_geoid_not_digits":
        entries[0]["geoid"] = "91SENT1"
    elif label == "state_geoid_long":
        entries[3]["geoid"] = "910"
    elif label == "duplicate_key":
        entries[1]["key"] = entries[0]["key"]
    elif label == "duplicate_name_in_any_case":
        entries[1]["name"] = entries[0]["name"].upper()
    elif label == "duplicate_geoid":
        entries[1]["geoid"] = entries[0]["geoid"]
    elif label == "two_state_entries_for_one_state":
        second = dict(entries[3])
        second["key"] = "synthetic-state-other"
        second["name"] = "Synthetic State Other"
        second["geoid"] = "93"
        entries.append(second)
    elif label == "key_with_a_space":
        entries[0]["key"] = "SENTINEL KEY"
    elif label == "empty_source_line":
        entries[0]["source_line"] = ""
    elif label == "no_record":
        del data["supported_set"]["record"]
    elif label == "empty_blob":
        data["supported_set"]["blob"] = ""
    elif label == "no_census_files":
        del data["census_files"]
    elif label == "no_place_file_record":
        del data["census_files"]["place"]
    elif label == "no_county_file_record_for_a_state":
        del data["census_files"]["county"]
    elif label == "census_file_not_an_object":
        data["census_files"]["place"] = "SENTINEL"
    elif label == "census_file_unknown_field":
        data["census_files"]["place"]["SENTINEL"] = "x"
    elif label == "accessed_not_a_date":
        data["census_files"]["place"]["accessed"] = "SENTINEL"
    return data


def test_a_good_supported_set_passes_its_checks():
    """Check W-3: the made-up supported-set file passes the builder's checks."""
    builder.check_supported_set(supported_data())


@pytest.mark.parametrize("label", SUPPORTED_FAULTS)
def test_a_faulty_supported_set_is_bad_data_with_no_value_shown(label):
    """Check W-3: each fault in the supported-set file is bad_data, echoing nothing."""
    with pytest.raises(builder.BadDataError) as caught:
        builder.check_supported_set(break_supported(label))
    assert str(caught.value).startswith("bad_data: ")
    assert "SENTINEL" not in str(caught.value)


@pytest.mark.parametrize("label", ["not_an_object", "wrong_format", "no_entries"])
def test_a_faulty_supported_file_stops_the_build_and_writes_nothing(
    label, tmp_path, capsys
):
    """Check that main stops on a faulty supported-set file and writes nothing."""
    inputs = make_inputs(tmp_path, break_supported(label))
    check_stops(inputs, capsys)


def test_a_supported_file_that_is_not_json_stops_the_build(tmp_path, capsys):
    """Check that a supported-set file that is not JSON stops with bad_data."""
    inputs = make_inputs(tmp_path)
    inputs.supported.write_bytes(b"{ SENTINEL")
    check_stops(inputs, capsys)
    inputs.supported.unlink()
    assert "--supported-file" in check_stops(inputs, capsys)


# --- Z-12: the agreement test, against a synthetic ADR table

ADR_TEXT = """\
# Synthetic record

## Decision outcome

| Entry | Pattern | Validation state |
|---|---|---|
| Synthetic City A | a pattern | **Validated.** |
| Synthetic City B | a pattern | **Validated.** |
| Synthetic City C | a pattern | **Validated (L900).** |
| State source: Synthetic Source, Synthetic State SA 2023-2024 | x | **Validated.** |

**Count today:** four.
"""
ROW_A = "| Synthetic City A | a pattern | **Validated.** |\n"
ROW_B = "| Synthetic City B | a pattern | **Validated.** |\n"
ROW_C = "| Synthetic City C | a pattern | **Validated (L900).** |\n"
ROW_SA = (
    "| State source: Synthetic Source, Synthetic State SA 2023-2024 | x |"
    " **Validated.** |\n"
)
COUNTED = "| Synthetic City E | x | **Counted. Not yet supported.** |\n"
OWNER_ADDED = "| Synthetic City F | x | **Owner-added, not yet validated.** |\n"
NOT_IN_FILE = "| Synthetic City G | x | **Validated.** |\n"
UNKNOWN = "| Synthetic City H | x | **Proposed.** |\n"
PROBLEM = re.compile(
    r"file_only: [a-z-]+|adr_only: row [0-9]+|adr_state_unknown: row [0-9]+"
    r"|adr_table_not_found|adr_table_empty"
)


def built_jurisdictions(tmp_path):
    """Return the jurisdictions of a made-up build."""
    return build(make_inputs(tmp_path)).lookup["jurisdictions"]


def test_agreement_passes_on_the_matching_table(tmp_path):
    """Check Z-12: the file's jurisdictions equal the ADR's supported rows."""
    assert builder.check_agreement(built_jurisdictions(tmp_path), ADR_TEXT) == []


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (ROW_B, "", ["file_only: synthetic-city-b"]),
        (ROW_C, ROW_C + NOT_IN_FILE, ["adr_only: row 4"]),
        (
            "| Synthetic City B |",
            "| Synthetic City Bee |",
            ["file_only: synthetic-city-b", "adr_only: row 2"],
        ),
        (
            "State source: Synthetic Source, Synthetic State SA 2023-2024",
            "Synthetic State SA",
            ["file_only: synthetic-state-sa", "adr_only: row 4"],
        ),
        ("## Decision outcome", "## Another heading", ["adr_table_not_found"]),
        (ROW_A + ROW_B + ROW_C + ROW_SA, "", ["adr_table_empty"]),
        # A counted or owner-added row is known and is left out of the set.
        (ROW_C, ROW_C + COUNTED + OWNER_ADDED, []),
        # A place whose row is only counted is not supported.
        (
            ROW_B,
            ROW_B.replace("**Validated.**", "**Counted.**"),
            ["file_only: synthetic-city-b"],
        ),
        # A supported row keeps its number in the whole table.
        (ROW_A, ROW_A + COUNTED + NOT_IN_FILE, ["adr_only: row 3"]),
        (ROW_C, ROW_C + UNKNOWN, ["adr_state_unknown: row 4"]),
        (
            ROW_B,
            ROW_B.replace("**Validated.**", "Validated."),
            ["adr_state_unknown: row 2", "file_only: synthetic-city-b"],
        ),
        # Only the whole label counts: more words in it make the state unknown.
        (
            ROW_B,
            ROW_B.replace("**Validated.**", "**Validated, then withdrawn.**"),
            ["adr_state_unknown: row 2", "file_only: synthetic-city-b"],
        ),
        (
            ROW_B,
            ROW_B.replace("**Validated.**", "**Validated (withdrawn).**"),
            ["adr_state_unknown: row 2", "file_only: synthetic-city-b"],
        ),
        ("| Validation state |", "| State |", ["adr_table_not_found"]),
        ("**Validated", "**Counted", ["adr_table_empty"]),
    ],
)
def test_agreement_fails_on_a_changed_table(old, new, expected, tmp_path):
    """Check Z-12: a changed table fails, with keys and row numbers only."""
    assert old in ADR_TEXT
    problems = builder.check_agreement(
        built_jurisdictions(tmp_path), ADR_TEXT.replace(old, new)
    )
    assert problems == expected
    assert all(PROBLEM.fullmatch(problem) for problem in problems)


# --- Z-17: credit and notice (a), (b) and (d); (c) is a recorded search, not a test


def run_main(inputs):
    """Run the builder's main on made-up files and return its exit code."""
    return builder.main(argv_of(inputs))


def test_built_file_has_its_credit_notice_and_limits(tmp_path):
    """Check Z-17 (a) and (b): fields, the credit line, the notice and the limits."""
    inputs = make_inputs(tmp_path)
    assert run_main(inputs) == 0
    source = json.loads(inputs.out.read_bytes())["source"]
    assert source["notice"] == NOTICE_TEXT
    assert source["limits"] == LIMITS_TEXT
    assert len(source["files"]) == 2
    for one in source["files"]:
        for name in CREDIT_FIELDS:
            assert isinstance(one[name], str) and one[name] != "", name
        assert one["credit"] == CREDIT_TEMPLATE.format(**one)
    assert source["files"][0]["credit"] == PLACE_CREDIT


def test_each_file_entry_holds_the_sha256_of_its_local_copy(tmp_path):
    """Check that the builder computes each file's sha256 from the file it read."""
    inputs = make_inputs(tmp_path)
    built = build(inputs)
    first, second = built.lookup["source"]["files"]
    assert first["sha256"] == hashlib.sha256(inputs.place.read_bytes()).hexdigest()
    assert second["sha256"] == hashlib.sha256(inputs.county.read_bytes()).hexdigest()


def test_the_credit_line_is_built_from_the_fields(tmp_path):
    """Check that the credit is never typed by hand, and a matching one is accepted."""
    inputs = make_inputs(tmp_path)
    data = supported_data()
    data["census_files"]["place"]["credit"] = PLACE_CREDIT
    assert build(inputs, data).lookup["source"]["files"][0]["credit"] == PLACE_CREDIT
    assert builder.credit_line(CENSUS_META["place"]) == PLACE_CREDIT


@pytest.mark.parametrize("field", CREDIT_FIELDS)
@pytest.mark.parametrize("bad", ["", "   ", None, 7])
def test_an_empty_credit_field_stops_the_build(field, bad, tmp_path, capsys):
    """Check Z-17 (d): an entry with an empty field stops with bad_data, no output."""
    data = supported_data()
    data["census_files"]["place"][field] = bad
    inputs = make_inputs(tmp_path, data)
    message = check_stops(inputs, capsys)
    assert field in message
    assert "example.invalid" not in message


def test_a_credit_that_does_not_match_its_fields_stops_the_build(tmp_path, capsys):
    """Check Z-17: a credit that differs from the fields' form stops the build."""
    data = supported_data()
    data["census_files"]["place"]["credit"] = "Source: SENTINEL."
    inputs = make_inputs(tmp_path, data)
    assert "credit" in check_stops(inputs, capsys)


def built_source(tmp_path):
    """Return the source block of a made-up build."""
    return build(make_inputs(tmp_path)).lookup["source"]


def test_check_source_accepts_what_the_builder_wrote(tmp_path):
    """Check that the check on the written file passes the builder's own output."""
    builder.check_source(built_source(tmp_path))


@pytest.mark.parametrize(
    "label",
    [
        "limits_changed",
        "notice_changed",
        "no_files",
        "credit_changed",
        "credit_empty",
        "sha256_short",
        "sha256_not_hex",
        "url_emptied",
    ],
)
def test_check_source_refuses_a_changed_source_block(label, tmp_path):
    """Check Z-17: the check on the written file refuses each change to the block."""
    source = built_source(tmp_path)
    first = source["files"][0]
    if label == "limits_changed":
        source["limits"] = "SENTINEL"
    elif label == "notice_changed":
        source["notice"] = "SENTINEL"
    elif label == "no_files":
        source["files"] = []
    elif label == "credit_changed":
        first["credit"] = "SENTINEL"
    elif label == "credit_empty":
        first["credit"] = ""
    elif label == "sha256_short":
        first["sha256"] = "abc"
    elif label == "sha256_not_hex":
        first["sha256"] = "g" * 64
    elif label == "url_emptied":
        first["url"] = ""
    with pytest.raises(builder.BadDataError) as caught:
        builder.check_source(source)
    assert str(caught.value).startswith("bad_data: ")
    assert "SENTINEL" not in str(caught.value)


# --- The command line is exactly four options, run through main(argv)


def test_all_four_options_write_the_expected_file(tmp_path, capsys):
    """Check that four options give exit 0 and the function's own output."""
    inputs = make_inputs(tmp_path)
    assert builder.main(argv_of(inputs)) == 0
    written = json.loads(inputs.out.read_bytes())
    expected = build(inputs).lookup
    assert written == expected
    assert written["format"] == "civicwindow-zip-lookup"
    assert written["version"] == "v0.1"
    assert pairs_of(written) == EXPECTED_ZIPS
    captured = capsys.readouterr()
    assert captured.err == ""


def test_the_skipped_row_counts_are_printed_for_each_file(tmp_path, capsys):
    """Check that the number of skipped rows is printed for each file."""
    assert builder.main(argv_of(make_inputs(tmp_path))) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "place file: rows skipped for an empty GEOID_ZCTA5_20: 2" in lines
    assert "county file: rows skipped for an empty GEOID_ZCTA5_20: 1" in lines


@pytest.mark.parametrize("option", OPTIONS)
def test_leaving_out_one_option_exits_2_and_writes_nothing(option, tmp_path, capsys):
    """Check that each option is required, so a missing one stops it."""
    inputs = make_inputs(tmp_path)
    assert builder.main(argv_of(inputs, leave_out=option)) == 2
    capsys.readouterr()
    assert not inputs.out.exists()


@pytest.mark.parametrize(
    "extra",
    [
        ["--extra", "x"],
        ["--extra=x"],
        ["-h"],
        ["--help"],
        ["--place", "x"],
        ["--build-record", "x"],
        ["stray"],
    ],
)
def test_an_unknown_option_exits_2_and_writes_nothing(extra, tmp_path, capsys):
    """Check that there is no fifth option, no help option and no abbreviation."""
    inputs = make_inputs(tmp_path)
    assert builder.main([*argv_of(inputs), *extra]) == 2
    capsys.readouterr()
    assert not inputs.out.exists()


def test_no_arguments_exits_2(capsys):
    """Check that the options have no defaults, so none at all is a usage error."""
    assert builder.main([]) == 2
    capsys.readouterr()


def test_bad_data_through_main_exits_1_and_writes_nothing(tmp_path, capsys):
    """Check that bad_data gives an exit other than 0 and no file."""
    inputs = make_inputs(tmp_path)
    apply_header_fault("place_missing_column", inputs)
    assert builder.main(argv_of(inputs)) != 0
    assert capsys.readouterr().err.startswith("bad_data: ")
    assert not inputs.out.exists()


def test_the_builder_declares_exactly_the_four_options():
    """Check that the builder's own list of options is the four, in this order."""
    assert tuple(builder.OPTIONS) == OPTIONS


def test_an_output_that_cannot_be_written_stops_with_exit_1(tmp_path, capsys):
    """Check that a failed write gives an exit other than 0 and names no path."""
    inputs = make_inputs(tmp_path)
    inputs.out = tmp_path / "no_such_folder" / "zip_lookup.json"
    assert builder.main(argv_of(inputs)) == 1
    assert "no_such_folder" not in capsys.readouterr().err


def test_the_written_file_is_the_same_bytes_on_every_run(tmp_path, capsys):
    """Check that two runs write the same bytes: ASCII, newline ends, one at the end."""
    inputs = make_inputs(tmp_path)
    assert builder.main(argv_of(inputs)) == 0
    first = inputs.out.read_bytes()
    inputs.out.unlink()
    assert builder.main(argv_of(inputs)) == 0
    capsys.readouterr()
    assert inputs.out.read_bytes() == first
    assert first.isascii()
    assert b"\r" not in first
    assert first.endswith(b"}\n")


def test_what_the_builder_writes_is_what_the_match_reads(tmp_path):
    """Check that the twin reads a built file and gives the ticket's results."""
    inputs = make_inputs(tmp_path)
    assert builder.main(argv_of(inputs)) == 0
    lookup = twin.lookup_from_data(json.loads(inputs.out.read_bytes()))
    assert outcome(twin.match("00004", lookup)) == [
        ("synthetic-city-a", 0.503, True),
        ("synthetic-state-sa", 0.503, True),
    ]
    assert outcome(twin.match("00005", lookup)) == []
    assert outcome(twin.match("00001-9999", lookup)) == [
        ("synthetic-city-a", 1.0, False),
        ("synthetic-state-sa", 1.0, False),
    ]
    assert outcome(twin.match("00006", lookup)) == []


# --- The builder and the twin hold the same fixed values


def test_builder_and_twin_agree_on_their_fixed_values():
    """Check that the two modules share the same cuts, names and texts."""
    assert builder.REVIEW_BELOW == twin.MIN_SHARE == 0.01
    assert twin.PARTIAL_BELOW == 0.99
    assert builder.LOOKUP_FORMAT == twin.LOOKUP_FORMAT == "civicwindow-zip-lookup"
    assert builder.LOOKUP_VERSION == twin.LOOKUP_VERSION == "v0.1"
    assert builder.CITY == twin.CITY == "city"
    assert builder.STATE == twin.STATE == "state"
    assert builder.LIMITS == LIMITS_TEXT
    assert builder.NOTICE == NOTICE_TEXT


def test_the_builder_uses_the_standard_library_and_no_network_module():
    """Check W-2: standard library only, and nothing that opens a connection."""
    imported, called = imports_and_calls(BUILDER)
    assert imported <= set(sys.stdlib_module_names)
    network = {"socket", "urllib", "http", "ssl", "ftplib", "smtplib", "asyncio"}
    assert imported.isdisjoint(network)
    assert imported.isdisjoint({"requests", "subprocess", "logging"})
    assert "urlopen" not in called


# --- W-1: the format note


def test_the_format_note_states_the_limits_the_cuts_and_the_rules():
    """Check W-1: the note holds the ZCTA limits, both cuts and the three A-6 rules."""
    note = FORMAT_NOTE.read_text(encoding="utf-8")
    flat = " ".join(note.split())
    assert LIMITS_TEXT in flat
    assert NAME_RULE in flat
    assert FILE_RULE in flat
    assert "0.01" in note
    assert "0.99" in note
    assert "zip_lookup_supported.json" in note
    assert "civicwindow-zip-lookup" in note
    assert "civicwindow-zip-supported-set" in note
    for option in OPTIONS:
        assert option in note


def test_the_format_note_has_a_complete_synthetic_example():
    """Check that the note's example block is valid JSON the twin can read."""
    note = FORMAT_NOTE.read_text(encoding="utf-8")
    blocks = re.findall(r"```json\n(.*?)\n```", note, flags=re.DOTALL)
    parsed = [json.loads(block) for block in blocks]
    lookups = [one for one in parsed if one.get("format") == twin.LOOKUP_FORMAT]
    set_format = builder.SUPPORTED_SET_FORMAT
    supported_files = [one for one in parsed if one.get("format") == set_format]
    assert lookups
    assert supported_files
    for lookup in lookups:
        twin.lookup_from_data(lookup)
        builder.check_source(lookup["source"])
    for supported in supported_files:
        builder.check_supported_set(supported)
