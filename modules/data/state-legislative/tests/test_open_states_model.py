"""Test open_states_model.py.

The cases are the ticket's test list, run offline over synthetic fixtures. A green
test shows only that the stated rules agree with the synthetic cases and that
the mapped records pass the L327 checker's rules. It says nothing about the
real API or whether the Kotlin compiles.
No key is used: the value below is a placeholder, not key-shaped.
"""

from __future__ import annotations

import csv
import importlib.util
import json
import re
import sys
import urllib.parse
from pathlib import Path

import pytest

MODULE_NAME = "open_states_model"
MODULE_DIR = Path(__file__).resolve().parent.parent
MODEL_PATH = MODULE_DIR / "open_states_model.py"
SCHEMA_RELATIVE = Path("schemas/civic_record/civic_record.schema.json")
CHECKER_RELATIVE = Path("connectors/check_civic_record.py")
KOTLIN_DIR = MODULE_DIR / "src/main/kotlin/org/civicwindow/data/statelegislative"

_spec = importlib.util.spec_from_file_location(MODULE_NAME, MODEL_PATH)
assert _spec is not None
assert _spec.loader is not None
model = importlib.util.module_from_spec(_spec)
sys.modules[MODULE_NAME] = model
_spec.loader.exec_module(model)

PLACEHOLDER = "placeholder-for-tests-only"
CLOCK_TIME = "2026-12-01T10:00:00Z"


def fixture(name):
    """Read one fixture file."""
    text = (MODULE_DIR / "fixtures" / name).read_text(encoding="utf-8")
    return json.loads(text)


BILLS = fixture("open_states_synthetic_bills.json")
BULK = fixture("open_states_synthetic_bulk.json")
BULK_I3 = fixture("open_states_synthetic_bulk_i3.json")
ENTRY = BILLS["entry"]


def bulk_file():
    """Return the synthetic bulk file as the connector receives it."""
    return model.BulkFile(BULK["csv_text"].encode("utf-8"), BULK["obtained_at"])


class Pages:
    """A transport that serves the synthetic bills by page and notes each call."""

    def __init__(self, bills, first=None):
        """Keep the bills; ``first`` replaces the first reply when given."""
        self.bills = bills
        self.first = first
        self.calls = []

    def __call__(self, request):
        """Answer one request from the bills, by its page and per_page."""
        self.calls.append(request)
        if self.first is not None and len(self.calls) == 1:
            if isinstance(self.first, Exception):
                raise self.first
            return self.first
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(request.url).query))
        page, size = int(query["page"]), int(query["per_page"])
        start = (page - 1) * size
        results = self.bills[start : start + size]
        max_page = max(1, -(-len(self.bills) // size))
        body = {
            "results": results,
            "pagination": {
                "per_page": size,
                "page": page,
                "max_page": max_page,
                "total_items": len(self.bills),
            },
        }
        return model.Reply(200, json.dumps(body).encode("utf-8"))


def connector(transport, key=PLACEHOLDER, columns=None):
    """Build a connector over a transport, a fixed key provider and clock."""
    if columns is None:
        columns = BULK["columns"]
    return model.Connector(ENTRY, lambda: key, transport, lambda: CLOCK_TIME, columns)


@pytest.mark.parametrize("missing", [None, ""])
def test_no_key_is_a_named_error_and_sends_nothing(missing):
    """AC 1: no key gives ``no_key``, no crash and no request."""
    pages = Pages(BILLS["bills"])
    made = connector(pages, key=missing)
    result = made.collect(10, bulk_file())
    assert (result.records, result.failure_class, result.path) == ([], "no_key", "none")
    assert pages.calls == []
    assert made.requests_sent == 0


def test_blank_key_is_a_named_error_and_sends_nothing():
    """A whitespace-only key is no key: ``no_key`` and no request."""
    pages = Pages(BILLS["bills"])
    made = connector(pages, key=" \t")
    result = made.collect(10, bulk_file())
    assert (result.records, result.failure_class, result.path) == ([], "no_key", "none")
    assert pages.calls == []
    assert made.requests_sent == 0


def test_key_travels_in_the_header_only():
    """The key is in ``X-API-KEY`` and never in an address."""
    pages = Pages(BILLS["bills"])
    connector(pages).collect(12)
    assert pages.calls
    for request in pages.calls:
        assert request.headers == {"X-API-KEY": PLACEHOLDER}
        assert PLACEHOLDER not in request.url
        assert "apikey" not in request.url.lower()
        assert request.url.startswith("https://v3.openstates.org/bills?")
        assert PLACEHOLDER not in repr(request)


@pytest.mark.parametrize(
    "first",
    [
        model.Reply(401),
        model.Reply(403),
        model.Reply(500),
        model.Reply(302),
        model.Reply(200, b"not json"),
        model.TransportError(f"failure text that holds {PLACEHOLDER}"),
    ],
    ids=["401", "403", "500", "302", "bad_json", "transport"],
)
def test_error_text_never_contains_the_key(first):
    """No failure class, result text or error text carries the key."""
    result = connector(Pages(BILLS["bills"], first)).collect(10)
    assert result.failure_class is not None
    assert PLACEHOLDER not in result.failure_class
    assert PLACEHOLDER not in repr(result)
    assert PLACEHOLDER not in str(model.ConnectorError(result.failure_class))


def test_redirect_is_refused_and_not_followed():
    """A 3xx reply ends the run; no second request goes out."""
    pages = Pages(BILLS["bills"], model.Reply(302))
    result = connector(pages).collect(10, bulk_file())
    assert (result.failure_class, result.path) == ("redirect_refused", "api")
    assert len(pages.calls) == 1


def test_429_goes_to_bulk_without_retry():
    """HTTP 429: one request, then the bulk bytes supply the records."""
    pages = Pages(BILLS["bills"], model.Reply(429))
    result = connector(pages).collect(10, bulk_file())
    assert (result.failure_class, result.path) == (None, "bulk")
    assert len(pages.calls) == 1
    assert len(result.records) == 10
    assert {r["retrieved_at"] for r in result.records} == {BULK["obtained_at"]}


@pytest.mark.parametrize("status", [401, 403])
def test_401_and_403_do_not_fall_back(status):
    """A key fault is reported, never hidden behind the bulk file."""
    pages = Pages(BILLS["bills"], model.Reply(status))
    result = connector(pages).collect(10, bulk_file())
    assert result.records == []
    assert (result.failure_class, result.path) == (f"http_{status}", "api")
    assert len(pages.calls) == 1


def test_429_without_bulk_bytes_gives_the_429_class_and_path_none():
    """F-3: no bulk bytes after a 429."""
    pages = Pages(BILLS["bills"], model.Reply(429))
    result = connector(pages).collect(10)
    assert (result.records, result.failure_class, result.path) == (
        [],
        "http_429",
        "none",
    )


def test_the_default_columns_read_the_real_headers():
    """The module's own column map reads a file with the real headers."""
    bulk = model.BulkFile(BULK_I3["csv_text"].encode("utf-8"), BULK_I3["obtained_at"])
    pages = Pages(BILLS["bills"], model.Reply(429))
    made = model.Connector(ENTRY, lambda: PLACEHOLDER, pages, lambda: CLOCK_TIME)
    result = made.collect(10, bulk)
    assert (result.failure_class, result.path) == (None, "bulk")
    rows = [(r["source_id"], r["item_identifier"], r["title"]) for r in result.records]
    assert rows == [
        ("ocd-bill/synthetic-0001", "SYN1", "A synthetic bill one"),
        ("ocd-bill/synthetic-0002", "SYN2", "A synthetic bill two"),
    ]


def test_the_default_columns_refuse_other_headers():
    """A file without the mapped names is refused, never read by position."""
    pages = Pages(BILLS["bills"], model.Reply(429))
    made = model.Connector(ENTRY, lambda: PLACEHOLDER, pages, lambda: CLOCK_TIME)
    result = made.collect(10, bulk_file())
    assert (result.records, result.failure_class) == ([], "bulk_unmapped")


def test_the_settled_entry_is_complete():
    """The Wisconsin entry passes the model's own check."""
    model.check_entry(model.WISCONSIN_2023_2024)


def test_kotlin_holds_the_same_entry_and_columns():
    """The settled entry and the bulk columns are the same text in the Kotlin."""
    text = (KOTLIN_DIR / "OpenStatesPorts.kt").read_text(encoding="utf-8")
    entry = model.WISCONSIN_2023_2024
    names = '", "'.join([entry["state_name"], entry["jurisdiction"], entry["session"]])
    assert f'OpenStatesEntry("{names}", {entry["page_size"]})' in text
    columns = '", "'.join(model.BULK_COLUMNS[field] for field in model.BULK_FIELDS)
    assert f'BulkColumns("{columns}")' in text


def test_fewer_bills_than_wanted_is_a_success():
    """Twelve bills for fifty wanted: all twelve, no failure, three pages."""
    pages = Pages(BILLS["bills"])
    result = connector(pages).collect(50)
    assert (len(result.records), result.failure_class, result.path) == (12, None, "api")
    assert len(pages.calls) == 3


def test_collection_stops_at_the_wanted_count():
    """Seven wanted with pages of five: two requests, seven records."""
    pages = Pages(BILLS["bills"])
    result = connector(pages).collect(7)
    assert len(result.records) == 7
    assert len(pages.calls) == 2


def test_empty_answer_is_a_success_with_no_records():
    """The source answered with nothing."""
    pages = Pages([])
    result = connector(pages).collect(10)
    assert (result.records, result.failure_class, result.path) == ([], None, "api")
    assert len(pages.calls) == 1


def test_api_and_bulk_give_the_same_ten_identifiers():
    """AC 2 on synthetic data: the same ten (source_id, identifier) pairs."""
    from_api = connector(Pages(BILLS["bills"])).collect(10)
    limited = Pages(BILLS["bills"], model.Reply(429))
    from_bulk = connector(limited).collect(10, bulk_file())
    pairs_api = [(r["source_id"], r["item_identifier"]) for r in from_api.records]
    pairs_bulk = [(r["source_id"], r["item_identifier"]) for r in from_bulk.records]
    assert len(pairs_api) == 10
    assert pairs_api == pairs_bulk


def test_a_single_inner_space_is_kept_by_api_and_bulk():
    """An identifier with one inner space is kept as written by both paths."""
    bill = dict(BILLS["bills"][0], identifier="AB 1")
    from_api = connector(Pages([bill])).collect(1).records[0]
    row = f"{bill['id']},AB 1,{bill['title']},x\r\n"
    bulk = model.BulkFile((BULK_HEADER + row).encode("utf-8"), BULK["obtained_at"])
    limited = Pages([bill], model.Reply(429))
    from_bulk = connector(limited).collect(1, bulk).records[0]
    assert from_api["item_identifier"] == "AB 1"
    assert from_bulk["item_identifier"] == "AB 1"
    path = repo_file(Path("modules/data/normalization/normalization_model.py"))
    assert path is not None
    spec = importlib.util.spec_from_file_location("normalization_copy", path)
    assert spec is not None
    assert spec.loader is not None
    normalization = importlib.util.module_from_spec(spec)
    sys.modules["normalization_copy"] = normalization
    spec.loader.exec_module(normalization)
    hash_api = normalization.content_hash(from_api)
    assert hash_api == normalization.content_hash(from_bulk)
    closed_up = dict(from_api, item_identifier="AB1")
    assert normalization.content_hash(closed_up) != hash_api


def test_mapping_fields_and_link():
    """The ticket's mapping: link built from id, no official page."""
    record = connector(Pages(BILLS["bills"])).collect(1).records[0]
    assert record == {
        "municipality": "Synthetic State",
        "source_id": "ocd-bill/synthetic-0001",
        "source_link": "https://v3.openstates.org/bills/ocd-bill/synthetic-0001",
        "retrieved_at": CLOCK_TIME,
        "jurisdiction_kind": "state",
        "item_identifier": "AB1",
        "title": "A synthetic bill one",
    }


def test_absent_title_is_left_out():
    """A bill with no title gives a record with no title key."""
    records = connector(Pages(BILLS["bills"])).collect(12).records
    assert "title" not in records[11]


@pytest.mark.parametrize(
    ("field", "value", "failure"),
    [
        ("identifier", "AB  1", "identifier_whitespace"),
        ("identifier", " AB1", "identifier_whitespace"),
        ("identifier", "AB1 ", "identifier_whitespace"),
        # [GK]: a no-break space and U+001F are whitespace to `\S`.
        ("identifier", "AB" + chr(0xA0) + "1", "identifier_whitespace"),
        ("identifier", "AB" + chr(0x1F) + "1", "identifier_whitespace"),
        ("id", "ocd-bill/synthetic 1", "identifier_whitespace"),
        ("id", "synthetic-0001", "unexpected_shape"),
    ],
)
def test_nothing_is_repaired(field, value, failure):
    """OI-3 and OI-5: an identifier or id the schema refuses stops the run."""
    bill = dict(BILLS["bills"][0], **{field: value})
    result = connector(Pages([bill])).collect(1)
    assert (result.records, result.failure_class) == ([], failure)


@pytest.mark.parametrize(
    "title",
    ["one\rtwo", "one" + chr(0x2028) + "two", "one" + chr(0x85) + "two"],
    ids=["cr", "u2028", "u0085"],
)
def test_line_breaks_other_than_newline_become_one_space_in_a_title(title):
    """L373: a line break other than a newline becomes one space; the record is kept."""
    bill = dict(BILLS["bills"][0], title=title)
    result = connector(Pages([bill])).collect(1)
    assert result.failure_class is None
    assert result.records[0]["title"] == "one two"


@pytest.mark.parametrize(
    ("title", "cleaned"),
    [(" leading space", "leading space"), ("two\nlines", "two lines")],
    ids=["leading_space", "newline"],
)
def test_an_odd_title_is_cleaned_and_later_bills_are_kept(title, cleaned):
    """L373: the record is kept with its cleaned title and the run goes on."""
    bills = [dict(BILLS["bills"][0], title=title), BILLS["bills"][1]]
    result = connector(Pages(bills)).collect(2)
    assert result.failure_class is None
    titles = [record["title"] for record in result.records]
    assert titles == [cleaned, BILLS["bills"][1]["title"]]


@pytest.mark.parametrize("path", ["api", "bulk"])
def test_a_title_left_empty_keeps_its_record_on_both_paths(path):
    """L373: the second title holds only listed characters; three records come back."""
    titles = ["first", "\u0020\u0085\u00a0", "third"]
    bills = [dict(BILLS["bills"][n], title=title) for n, title in enumerate(titles)]
    if path == "api":
        result = connector(Pages(bills)).collect(3)
    else:
        rows = "".join(
            f"{bill['id']},{bill['identifier']},{bill['title']},x\r\n" for bill in bills
        )
        bulk = model.BulkFile((BULK_HEADER + rows).encode("utf-8"), BULK["obtained_at"])
        result = connector(Pages(bills, model.Reply(429))).collect(3, bulk)
    assert result.failure_class is None
    titles = [record.get("title") for record in result.records]
    assert titles == ["first", None, "third"]


def test_a_title_that_is_a_number_still_stops_the_api_run():
    """L373: a title that isn't a string stays a stop: the source's format changed."""
    result = connector(Pages([dict(BILLS["bills"][0], title=5)])).collect(1)
    assert (result.records, result.failure_class) == ([], "unexpected_shape")


SPACES = frozenset(code for code in range(0x110000) if chr(code).isspace())
# AI's cases 1 to 14, a low surrogate on its own, then the fallback cases F-15 to F-18
# and F-21. Every title is made up and every unusual character is an escape.
CLEAN_CASES = [
    (("Budget hearing",), "Budget hearing"),
    (("  Budget hearing ",), "Budget hearing"),
    (("Budget\u0020\u0020\u0020hearing",), "Budget hearing"),
    (("Budget\u000d\u000ahearing",), "Budget hearing"),
    (("Budget\u0085hearing",), "Budget hearing"),
    (("Budget\u2028\u2029hearing",), "Budget hearing"),
    (("\u001fBudget\u00a0hearing\u3000",), "Budget hearing"),
    (("Budget\u0009\u0020\u000b\u000chearing",), "Budget hearing"),
    (("Budget\u200bhearing",), "Budget\u200bhearing"),
    (("BUDGET - Hearing, No. 2",), "BUDGET - Hearing, No. 2"),
    (("Park \U0001f333 plan",), "Park \U0001f333 plan"),
    (("\u0020\u0085\u00a0",), None),
    (("",), None),
    (("Budget \ud83c hearing",), None),
    (("Budget \udf33 hearing",), None),
    ((None, "Road\u000arepair"), "Road repair"),
    (("\u0085", "Road repair"), "Road repair"),
    ((" Zoning ", "Road repair"), "Zoning"),
    (("\u000a", " "), None),
    (("Budget \ud83c hearing", "Road repair"), "Road repair"),
]
CLEANED_TITLES = [result for _, result in CLEAN_CASES if result is not None] + ["A B"]


@pytest.mark.parametrize(("candidates", "expected"), CLEAN_CASES)
def test_clean_title(candidates, expected):
    """L373: a title is cleaned; a missing candidate falls back to the next."""
    assert model.clean_title(*candidates) == expected


def test_clean_title_turns_each_listed_character_into_one_space():
    """L373: the list is str.isspace()'s 29, and cleaning twice changes nothing."""
    assert len(SPACES) == 29
    assert model.LISTED == SPACES
    for code in SPACES:
        assert model.clean_title("A" + chr(code) + "B") == "A B"
    for title in CLEANED_TITLES:
        assert model.clean_title(title) == title


def test_only_the_listed_characters_are_cleaned_or_refused_as_a_first_character():
    """L373: shown by result for U+0000 to U+FFFF, without the surrogates."""
    codes = [code for code in range(0x10000) if not 0xD800 <= code <= 0xDFFF]
    turned = {c for c in codes if model.clean_title("A" + chr(c) + "B") == "A B"}
    refused = {c for c in codes if model.TEXT_LINE.match(chr(c) + "x") is None}
    assert turned == SPACES
    assert refused == SPACES


def test_clean_title_results_pass_both_title_patterns():
    """L373: no second check can refuse a result of the rule."""
    path = repo_file(Path("modules/data/normalization/normalization_model.py"))
    assert path is not None
    spec = importlib.util.spec_from_file_location("normalization_titles", path)
    assert spec is not None
    assert spec.loader is not None
    normalization = importlib.util.module_from_spec(spec)
    sys.modules["normalization_titles"] = normalization
    spec.loader.exec_module(normalization)
    for title in CLEANED_TITLES:
        assert model.TEXT_LINE.match(title) is not None
        assert re.fullmatch(normalization.PATTERNS["title"], title) is not None


def test_duplicate_ids_stop_the_run():
    """The same id twice in one run is a named failure."""
    bills = [BILLS["bills"][0], BILLS["bills"][0]]
    result = connector(Pages(bills)).collect(2)
    assert result.failure_class == "duplicate_ids"


BULK_HEADER = (
    "synthetic_bill_id,synthetic_identifier,synthetic_title,synthetic_extra\r\n"
)


@pytest.mark.parametrize(
    ("rows", "failure", "title"),
    [
        ("\r\nocd-bill/synthetic-0001,AB1,t,x\r\n", None, "t"),
        ("ocd-bill/synthetic-0001,AB1,t,x,extra\r\n", None, "t"),
        ("ocd-bill/synthetic-0001,AB1\r\n", None, None),
        ("ocd-bill/synthetic-0001\r\n", "missing_field", None),
        # An open quote takes in the rest of the text and is saved.
        ('ocd-bill/synthetic-0001,AB1,"open title', None, "open title"),
        ('ocd-bill/synthetic-0001,AB1,"open title\r\n', None, "open title"),
        (
            'ocd-bill/synthetic-0001,AB1,t,x\r\nocd-bill/synthetic-0002,AB2,"open\r\n',
            None,
            "t",
        ),
        # The field limit, and a bad field after the wanted row still fails.
        (
            "ocd-bill/synthetic-0001,AB1," + "a" * model.BULK_FIELD_LIMIT + ",x\r\n",
            None,
            "a" * model.BULK_FIELD_LIMIT,
        ),
        (
            "ocd-bill/synthetic-0001,AB1,"
            + "a" * (model.BULK_FIELD_LIMIT + 1)
            + ",x\r\n",
            "bad_data",
            None,
        ),
        (
            "ocd-bill/synthetic-0001,AB1,t,x\r\n"
            + "ocd-bill/synthetic-0002,AB2,"
            + "a" * (model.BULK_FIELD_LIMIT + 1)
            + ",x\r\n",
            "bad_data",
            None,
        ),
    ],
    ids=[
        "blank_line_skipped",
        "long_row",
        "short_row_no_title",
        "short_row_no_identifier",
        "open_quote_at_end",
        "open_quote_takes_the_line_break",
        "open_quote_after_the_wanted_row",
        "field_at_the_limit",
        "field_over_the_limit",
        "field_over_the_limit_after_the_wanted_row",
    ],
)
def test_malformed_bulk_rows(rows, failure, title):
    """Design §5: csv.DictReader's non-strict reading is the rule."""
    bulk = model.BulkFile((BULK_HEADER + rows).encode("utf-8"), BULK["obtained_at"])
    limited = Pages(BILLS["bills"], model.Reply(429))
    result = connector(limited).collect(1, bulk)
    assert (result.failure_class, result.path) == (failure, "bulk")
    if failure is None:
        assert result.records[0].get("title") == title
    else:
        assert result.records == []


@pytest.mark.parametrize(
    ("header", "failure"),
    [
        (
            "synthetic_bill_id,synthetic_identifier,synthetic_title,synthetic_title\r\n",
            "bulk_unmapped",
        ),
        ("synthetic_bill_id,synthetic_identifier,synthetic_title,x,x\r\n", None),
    ],
    ids=["mapped_name_repeated", "unmapped_name_repeated"],
)
def test_a_repeated_mapped_header_name_is_refused(header, failure):
    """A mapped name must appear exactly once; others may repeat."""
    text = header + "ocd-bill/synthetic-0001,AB1,t,t\r\n"
    bulk = model.BulkFile(text.encode("utf-8"), BULK["obtained_at"])
    limited = Pages(BILLS["bills"], model.Reply(429))
    result = connector(limited).collect(1, bulk)
    assert (result.failure_class, result.path) == (failure, "bulk")


def test_the_field_limit_is_pythons_default():
    """The model's stated limit is the csv module's (read, not set)."""
    assert csv.field_size_limit() == model.BULK_FIELD_LIMIT


@pytest.mark.parametrize(
    "url",
    [
        "http://v3.openstates.org/bills",
        "https://openstates.org/bills",
        "https://v3.openstates.org:8443/bills",
        "https://v3.openstates.org/bills?apikey=x",
    ],
)
def test_only_https_to_the_api_host_is_allowed(url):
    """The address guard refuses other schemes, hosts, ports and key queries."""
    assert not model.is_allowed_address(url)


def repo_file(relative):
    """Return a repository file above this module, or None before it lands."""
    for folder in MODULE_DIR.parents:
        if (folder / relative).is_file():
            return folder / relative
    return None


def test_mapped_records_pass_the_l327_checker():
    """AC 5: API and bulk records pass check_civic_record.py's rules."""
    schema_file = repo_file(SCHEMA_RELATIVE)
    checker_file = repo_file(CHECKER_RELATIVE)
    if schema_file is None or checker_file is None:
        pytest.skip("the L327 schema or checker is not above the module: not landed")
    spec = importlib.util.spec_from_file_location("check_civic_record", checker_file)
    assert spec is not None
    assert spec.loader is not None
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    schema = json.loads(schema_file.read_text(encoding="utf-8"))
    assert checker.check_schema(schema) == []
    from_api = connector(Pages(BILLS["bills"])).collect(12).records
    limited = Pages(BILLS["bills"], model.Reply(429))
    from_bulk = connector(limited).collect(12, bulk_file()).records
    assert len(from_api) == len(from_bulk) == 12
    for record in from_api + from_bulk:
        assert checker.check_record(schema, record) == []


def test_kotlin_text_carries_the_same_names():
    """The header, host, link prefix and failure classes appear in the Kotlin."""
    text = "\n".join(
        path.read_text(encoding="utf-8") for path in sorted(KOTLIN_DIR.glob("*.kt"))
    )
    for value in (
        model.KEY_HEADER,
        model.API_HOST,
        model.RECORD_LINK_PREFIX,
        model.JURISDICTION_KIND,
        model.NO_KEY,
        model.REDIRECT_REFUSED,
        model.NETWORK_ERROR,
        model.BAD_DATA,
        model.UNEXPECTED_SHAPE,
        model.MISSING_FIELD,
        model.DUPLICATE_IDS,
        model.IDENTIFIER_WHITESPACE,
        model.BULK_UNMAPPED,
    ):
        assert f'"{value}"' in text
