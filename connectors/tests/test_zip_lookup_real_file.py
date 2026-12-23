"""Offline tests of the real ZIP lookup file against the repository's own records.

Ticket L376. These tests open only files that the repository holds: the supported
jurisdiction decision record, the supported-set file and the built lookup. They read
no Census file, and no Census row, ZIP code or place code is typed here: every ZIP
code and place the tests use is read from the lookup itself. Any real network
connection fails the test.
"""

import importlib.util
import json
import re
import socket
import sys
from pathlib import Path

import pytest

CONNECTORS = Path(__file__).resolve().parent.parent
REPO = CONNECTORS.parent
REGISTRY = CONNECTORS / "registry"
DECISION_RECORD_PATH = "docs/adr/0010-supported-jurisdiction-set.md"
DECISION_RECORD = REPO / "docs" / "adr" / "0010-supported-jurisdiction-set.md"
SUPPORTED_FILE = REGISTRY / "zip_lookup_supported.json"
LOOKUP_FILE = REGISTRY / "zip_lookup.json"
MATCH = CONNECTORS / "zip_lookup_match.py"
BUILDER = CONNECTORS / "build_zip_lookup.py"

LIMITS_TEXT = (
    "A ZCTA approximates a ZIP code's area and is not the ZIP code. The match is "
    "approximate: for some addresses it can miss or add a jurisdiction. The manual "
    "list is always offered."
)
NOTICE_TEXT = (
    "Filtered to CivicWindow's supported jurisdictions; not produced or endorsed "
    "by the U.S. Census Bureau."
)
DIRECTORY_URL = "https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/"
LAYOUT_URL = (
    "https://www.census.gov/programs-surveys/geography/technical-documentation/"
    "records-layout/2020-zcta-record-layout.html"
)
PRODUCT = "2020 Census ZIP Code Tabulation Area Relationship Files"
EXPECTED_FILES = [
    {
        "author": "U.S. Census Bureau",
        "title": "2020 ZCTA to Place Relationship File",
        "file": "tab20_zcta520_place20_natl.txt",
        "product": PRODUCT,
        "vintage": "2020",
        "url": DIRECTORY_URL + "tab20_zcta520_place20_natl.txt",
        "accessed": "2026-12-18",
        "layout_url": LAYOUT_URL,
    },
    {
        "author": "U.S. Census Bureau",
        "title": "2020 ZCTA to County Relationship File",
        "file": "tab20_zcta520_county20_natl.txt",
        "product": PRODUCT,
        "vintage": "2020",
        "url": DIRECTORY_URL + "tab20_zcta520_county20_natl.txt",
        "accessed": "2026-12-18",
        "layout_url": LAYOUT_URL,
    },
]
EXPECTED_CREDITS = [
    (
        'Source: U.S. Census Bureau, "2020 ZCTA to Place Relationship File '
        '(tab20_zcta520_place20_natl.txt)," 2020 Census ZIP Code Tabulation Area '
        "Relationship Files, 2020, "
        "https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/"
        "tab20_zcta520_place20_natl.txt, accessed 2026-12-18."
    ),
    (
        'Source: U.S. Census Bureau, "2020 ZCTA to County Relationship File '
        '(tab20_zcta520_county20_natl.txt)," 2020 Census ZIP Code Tabulation Area '
        "Relationship Files, 2020, "
        "https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/"
        "tab20_zcta520_county20_natl.txt, accessed 2026-12-18."
    ),
]
PLACE_FIELDS = ("key", "name", "kind", "state")
MIN_SHARE = 0.001
MAX_SHARE = 1.0


def load_module(name, path):
    """Import a module from its file."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


twin = load_module("real_file_zip_lookup_match", MATCH)
builder = load_module("real_file_build_zip_lookup", BUILDER)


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


@pytest.fixture(scope="module")
def adr_text():
    """Return the text of the supported jurisdiction decision record."""
    return DECISION_RECORD.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def supported_data():
    """Return the parsed supported-set file."""
    return json.loads(SUPPORTED_FILE.read_text(encoding="ascii"))


@pytest.fixture(scope="module")
def lookup_data():
    """Return the parsed real lookup file."""
    return json.loads(LOOKUP_FILE.read_text(encoding="ascii"))


@pytest.fixture(scope="module")
def lookup(lookup_data):
    """Return the lookup that the Python reader builds from the real file."""
    return twin.lookup_from_data(lookup_data)


def top_zip(lookup_data, key):
    """Return the ZIP code where a place has its highest share, lowest on a tie."""
    best = None
    for zip_code, items in sorted(lookup_data["zips"].items()):
        for item in items:
            if item["j"] == key and (best is None or item["share"] > best[1]):
                best = (zip_code, item["share"])
    assert best is not None, key
    return best[0]


def cities_of(lookup_data):
    """Return the city entries of the real lookup."""
    return [place for place in lookup_data["jurisdictions"] if place["kind"] == "city"]


# --- R-1: the agreement with the decision record's table


def test_agreement_check_passes_on_the_real_files(adr_text, lookup_data):
    """Check that the decision record's table and the lookup name the same set."""
    assert builder.check_agreement(lookup_data["jurisdictions"], adr_text) == []


def test_agreement_check_fails_when_one_entry_is_removed(adr_text, lookup_data):
    """Check that dropping any one place from the lookup breaks the agreement."""
    places = lookup_data["jurisdictions"]
    assert places
    for index, place in enumerate(places):
        rest = places[:index] + places[index + 1 :]
        problems = builder.check_agreement(rest, adr_text)
        assert problems, place["key"]
        assert all(problem.startswith("adr_only: row ") for problem in problems)


def test_agreement_check_fails_when_a_place_is_added(adr_text, lookup_data):
    """Check that a place the decision record does not list breaks the agreement."""
    extra = {"key": "extra-place", "name": "Extra", "kind": "city", "state": "ZZ"}
    problems = builder.check_agreement([*lookup_data["jurisdictions"], extra], adr_text)
    assert problems == ["file_only: extra-place"]


def test_agreement_check_compares_the_set_and_not_the_blob(adr_text, lookup_data):
    """Check that the lookup's recorded blob id plays no part in the agreement."""
    changed = json.loads(json.dumps(lookup_data))
    changed["supported_set"]["blob"] = "0" * 40
    assert builder.check_agreement(changed["jurisdictions"], adr_text) == []
    assert lookup_data["supported_set"]["record"] == DECISION_RECORD_PATH
    assert DECISION_RECORD.is_file()


# --- R-2: the reader's and the builder's own checks, and the fixed texts


def test_reader_accepts_the_real_lookup(lookup_data, lookup):
    """Check that the Python reader keeps every place and ZIP code of the file."""
    assert len(lookup.jurisdictions) == len(lookup_data["jurisdictions"])
    assert len(lookup.zips) == len(lookup_data["zips"])
    assert lookup.zips


def test_builder_checks_accept_the_source_block(lookup_data):
    """Check that the builder's own check of the source block passes."""
    builder.check_source(lookup_data["source"])


def test_limits_and_notice_are_word_for_word(lookup_data):
    """Check that the limits and the notice are the fixed texts."""
    assert lookup_data["source"]["limits"] == LIMITS_TEXT
    assert lookup_data["source"]["notice"] == NOTICE_TEXT


def test_both_credit_lines_are_word_for_word(lookup_data):
    """Check that the place file's and the county file's credit lines are exact."""
    files = lookup_data["source"]["files"]
    assert [entry["credit"] for entry in files] == EXPECTED_CREDITS


def test_source_fields_and_addresses_are_the_expected_ones(lookup_data):
    """Check each source entry's fields, and so both addresses, word for word."""
    files = lookup_data["source"]["files"]
    assert len(files) == len(EXPECTED_FILES)
    for entry, expected in zip(files, EXPECTED_FILES, strict=True):
        shown = {name: entry[name] for name in expected}
        assert shown == expected
        assert re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])


def test_source_fields_agree_with_the_supported_set_file(lookup_data, supported_data):
    """Check that the credit fields are the ones the supported-set file gave."""
    given = supported_data["census_files"]
    files = lookup_data["source"]["files"]
    for entry, name in zip(files, ("place", "county"), strict=True):
        assert {key: entry[key] for key in given[name]} == given[name]


def test_the_file_is_what_the_builder_would_write(lookup_data):
    """Check that the file's bytes are the builder's encoding of its own data.

    A checkout may turn each newline into a carriage return and a newline, so the
    file is compared after that change is undone.
    """
    written = LOOKUP_FILE.read_bytes().replace(b"\r\n", b"\n")
    assert builder.encode_lookup(lookup_data) == written


# --- R-3: the places against the supported-set file


def test_jurisdictions_match_the_supported_set_file(lookup_data, supported_data):
    """Check the key, name, kind and state of each place against the input file."""
    entries = supported_data["entries"]
    wanted = [{name: entry[name] for name in PLACE_FIELDS} for entry in entries]
    wanted.sort(key=lambda row: row["key"])
    assert len(wanted) == 11
    assert lookup_data["jurisdictions"] == wanted


def test_supported_set_block_is_the_same_in_both_files(lookup_data, supported_data):
    """Check that both files record the same decision record, blob and status."""
    assert lookup_data["supported_set"] == supported_data["supported_set"]


def test_each_entry_names_its_own_row(adr_text, supported_data):
    """Check that each entry names its own row of the decision record."""
    lines = adr_text.splitlines()
    rows = {line.split("|")[1].strip() for line in lines if "| **Validated" in line}
    for entry in supported_data["entries"]:
        record, _, row = entry["source_line"].partition(", row: ")
        assert record == DECISION_RECORD_PATH, entry["key"]
        assert row in rows, entry["key"]
        assert entry["name"] in row, entry["key"]


def test_every_supported_place_has_a_zip_code(lookup_data):
    """Check that each place of the lookup is found in at least one ZIP code."""
    used = {item["j"] for items in lookup_data["zips"].values() for item in items}
    assert used == {place["key"] for place in lookup_data["jurisdictions"]}


# --- R-4: the match from each city's top ZIP code


def test_each_city_comes_back_from_its_top_zip_code(lookup_data, lookup):
    """Check that the match names each city for the ZIP code of its top share."""
    cities = cities_of(lookup_data)
    assert cities
    for city in cities:
        found = twin.match(top_zip(lookup_data, city["key"]), lookup)
        assert city["key"] in [item.key for item in found], city["key"]


def test_each_city_is_followed_by_its_own_state(lookup_data, lookup):
    """Check that a city's top ZIP code gives its own state too, after the city."""
    states = {
        place["state"]: place["key"]
        for place in lookup_data["jurisdictions"]
        if place["kind"] == "state"
    }
    cities = cities_of(lookup_data)
    assert cities
    for city in cities:
        found = twin.match(top_zip(lookup_data, city["key"]), lookup)
        keys = [item.key for item in found]
        own = states[city["state"]]
        shown = [item.key for item in found if item.kind == "state"]
        assert shown == [own], city["key"]
        assert keys.index(own) > keys.index(city["key"]), city["key"]


# --- R-5: every ZIP code and share


def test_every_zip_code_and_share_is_well_formed(lookup_data):
    """Check five-digit ZIP codes, shares from 0.001 to 1.0, no place twice."""
    keys = {place["key"] for place in lookup_data["jurisdictions"]}
    assert lookup_data["zips"]
    for zip_code, items in lookup_data["zips"].items():
        assert re.fullmatch(r"[0-9]{5}", zip_code), zip_code
        assert items, zip_code
        used = []
        for item in items:
            assert set(item) == {"j", "share"}, zip_code
            assert item["j"] in keys, zip_code
            share = item["share"]
            assert isinstance(share, float), zip_code
            assert MIN_SHARE <= share <= MAX_SHARE, zip_code
            assert round(share, 3) == share, zip_code
            used.append(item["j"])
        assert len(used) == len(set(used)), zip_code
