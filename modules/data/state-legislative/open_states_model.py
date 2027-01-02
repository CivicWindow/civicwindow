"""Reference model of the Open States connector's rules (ticket L331).

This is a model of the ticket's stated rules, not the Kotlin connector. It
asks the API for bills, falls back to the bulk file when the API answers HTTP
429, and maps each bill to a civic record (L327, v0.2). It works over a
transport and a key provider handed to it, so a test can run it on synthetic
replies. It makes no network call, reads no environment setting, key or file,
and uses only the standard library. Nothing happens on import.

Settled values and checks:

* The state (ADR 0010): ``WISCONSIN_2023_2024`` holds the entry's values. The
  model still takes its entry from the caller.
* The bulk CSV headers (docs/data/OPENSTATES_SOURCE_NOTES.md, lines 82, 84
  and 85): ``BULK_COLUMNS`` holds them. A file without one of them fails
  ``bulk_unmapped``. Most tests pass a synthetic map.
* Identifier whitespace (an item identifier may hold single inner spaces)
  and the shape of ``id``: checked, never repaired; a failure stops the run.
"""

import csv
import io
import json
import re
import urllib.parse

API_SCHEME = "https"
API_HOST = "v3.openstates.org"
API_ROOT = f"{API_SCHEME}://{API_HOST}"
BILLS_PATH = "/bills"
# The record address ("/bills/ocd-bill/{uuid}"), built, never fetched.
RECORD_LINK_PREFIX = f"{API_ROOT}/bills/"
# OI-5: the ``id`` shape is assumed from the record address above.
BILL_ID_PATTERN = re.compile(r"^ocd-bill/\S+\Z")
KEY_HEADER = "X-API-KEY"
JURISDICTION_KIND = "state"
# The API's ``per_page`` default is 10; no maximum is stated.
DEFAULT_PAGE_SIZE = 10

PATH_API = "api"
PATH_BULK = "bulk"
PATH_NONE = "none"

NO_KEY = "no_key"
REDIRECT_REFUSED = "redirect_refused"
NETWORK_ERROR = "network_error"
BAD_DATA = "bad_data"
UNEXPECTED_SHAPE = "unexpected_shape"
MISSING_FIELD = "missing_field"
DUPLICATE_IDS = "duplicate_ids"
IDENTIFIER_WHITESPACE = "identifier_whitespace"
BULK_UNMAPPED = "bulk_unmapped"
BAD_ENTRY = "bad_entry"
LIMITED_STATUS = 429
# 401 and 403 are key faults and never fall back.

# The CSV header of each field (OPENSTATES_SOURCE_NOTES.md, lines 82, 84, 85).
BULK_COLUMNS = {"id": "id", "identifier": "identifier", "title": "title"}
BULK_FIELDS = ("id", "identifier", "title")
# ``csv.field_size_limit()``'s default. The model doesn't set it (it
# is process-wide); the Kotlin's ``BulkReader.FIELD_LIMIT`` holds the same value.
BULK_FIELD_LIMIT = 131072

# The L327 v0.2 patterns this model writes (schema "pattern" values).
NO_SPACE = re.compile(r"^\S+\Z")
# An item identifier may hold single spaces between parts that have none.
ITEM_ID = re.compile(r"^\S+( \S+)*\Z")
TEXT_LINE = re.compile(r"^\S.*\Z")
UTC_SECOND = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z")
# The 29 code points of the shared title rule (L373), written out.
LISTED = frozenset(
    {*range(0x09, 0x0E), *range(0x1C, 0x21), 0x85, 0xA0, 0x1680}
    | {*range(0x2000, 0x200B), 0x2028, 0x2029, 0x202F, 0x205F, 0x3000}
)

ENTRY_KEYS = ("state_name", "jurisdiction", "session", "page_size")

# Wisconsin, 2023-2024 Regular Session (ADR 0010). The session value is the
# API's identifier in both L325 runs (run_report.json, line 10).
WISCONSIN_2023_2024 = {
    "state_name": "Wisconsin",
    "jurisdiction": "Wisconsin",
    "session": "2023",
    "page_size": 10,
}


class ConnectorError(Exception):
    """A failure the rules name. Its text is the class name only, never a key."""

    def __init__(self, failure_class):
        """Keep the failure class; nothing else enters the message."""
        super().__init__(failure_class)
        self.failure_class = failure_class


class TransportError(Exception):
    """Raised by a transport when no reply arrived. Its text is never read."""


class Request:
    """One request as the transport receives it."""

    def __init__(self, url, headers):
        """Keep the address and the headers."""
        self.url = url
        self.headers = headers

    def __repr__(self):
        """Show the address only, so a printed request never shows the key."""
        return f"Request({self.url!r})"


class Reply:
    """One reply: a status and a body. A redirect is a reply, not followed."""

    def __init__(self, status, body=b""):
        """Keep the status and the body bytes."""
        self.status = status
        self.body = body


class Result:
    """The end of one collection: records, a failure class or None, the path."""

    def __init__(self, records, failure_class, path):
        """Keep the three parts."""
        self.records = records
        self.failure_class = failure_class
        self.path = path

    def __repr__(self):
        """Show the counts and classes only."""
        count = len(self.records)
        return f"Result({count} records, {self.failure_class}, {self.path})"


class BulkFile:
    """The bulk file as the connector receives it: bytes and when obtained."""

    def __init__(self, data, obtained_at):
        """Keep the bytes and the UTC time the file was obtained (not parsed)."""
        self.data = data
        self.obtained_at = obtained_at


def check_entry(entry):
    """Raise ConnectorError unless the entry is complete."""
    if not isinstance(entry, dict) or set(entry) != set(ENTRY_KEYS):
        raise ConnectorError(BAD_ENTRY)
    for key in ("state_name", "jurisdiction", "session"):
        value = entry[key]
        if not isinstance(value, str) or TEXT_LINE.match(value) is None:
            raise ConnectorError(BAD_ENTRY)
    size = entry["page_size"]
    if type(size) is not int or size < 1:
        raise ConnectorError(BAD_ENTRY)


def http_failure_class(status):
    """Name the failure class of an HTTP status other than 200."""
    return f"http_{status}"


def is_redirect(status):
    """Tell whether a status asks the client to go elsewhere."""
    return 300 <= status < 400


def page_url(entry, page, per_page):
    """Form the address of one page of bills. No key is ever part of it."""
    query = urllib.parse.urlencode(
        [
            ("jurisdiction", entry["jurisdiction"]),
            ("session", entry["session"]),
            ("page", str(page)),
            ("per_page", str(per_page)),
        ],
        quote_via=urllib.parse.quote,
    )
    return f"{API_ROOT}{BILLS_PATH}?{query}"


def is_allowed_address(url):
    """Tell whether an address is HTTPS to the API host, with no key query."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != API_SCHEME or parts.hostname != API_HOST:
        return False
    if parts.port is not None or parts.username or parts.password:
        return False
    names = {name.lower() for name, _ in urllib.parse.parse_qsl(parts.query)}
    return "apikey" not in names


def parse_json(body):
    """Parse a reply body as UTF-8 JSON."""
    try:
        return json.loads(body.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise ConnectorError(BAD_DATA) from None


def read_text(bill, name, required):
    """Return one text field of a bill, or None when optional and absent."""
    if name not in bill or bill[name] is None:
        if required:
            raise ConnectorError(MISSING_FIELD)
        return None
    value = bill[name]
    if not isinstance(value, str):
        raise ConnectorError(UNEXPECTED_SHAPE)
    return value


def clean_title(*candidates):
    """Return the first candidate that isn't missing once cleaned, or None (L373).

    AI's rule, relayed by the PM, agreed by Data; a change needs both teams'
    agreement. Each run of listed characters becomes one U+0020, and a U+0020 at
    either end goes; nothing else changes. A candidate is missing when it is None,
    empty after cleaning, or holds half of a character pair.
    """
    for candidate in candidates:
        if candidate is None:
            continue
        out = []
        gap = False
        for char in candidate:
            if ord(char) in LISTED:
                gap = True
                continue
            if gap and out:
                out.append(" ")
            gap = False
            out.append(char)
        if out and not any(0xD800 <= ord(char) <= 0xDFFF for char in out):
            return "".join(out)
    return None


def map_bill(entry, bill, retrieved_at):
    """Map one bill to a civic record (L327 v0.2).

    Only a title is stripped or repaired: an identifier with whitespace other than
    single inner spaces stops the run, an ``id`` of another shape stops it (OI-5),
    and a title is cleaned by L373's shared rule and left out when missing.
    ``openstates_url`` is not written to ``official_page_link``.
    """
    if not isinstance(bill, dict):
        raise ConnectorError(UNEXPECTED_SHAPE)
    source_id = read_text(bill, "id", required=True)
    identifier = read_text(bill, "identifier", required=True)
    title = read_text(bill, "title", required=False)
    if NO_SPACE.match(source_id) is None or ITEM_ID.match(identifier) is None:
        raise ConnectorError(IDENTIFIER_WHITESPACE)
    if BILL_ID_PATTERN.match(source_id) is None:
        raise ConnectorError(UNEXPECTED_SHAPE)
    if UTC_SECOND.match(retrieved_at) is None:
        raise ConnectorError(BAD_ENTRY)
    record = {
        "municipality": entry["state_name"],
        "source_id": source_id,
        "source_link": RECORD_LINK_PREFIX + source_id,
        "retrieved_at": retrieved_at,
        "jurisdiction_kind": JURISDICTION_KIND,
        "item_identifier": identifier,
    }
    cleaned = clean_title(title)
    if cleaned is not None:
        record["title"] = cleaned
    return record


def add_record(records, seen, record):
    """Append a record unless its source ID was seen already."""
    if record["source_id"] in seen:
        raise ConnectorError(DUPLICATE_IDS)
    seen.add(record["source_id"])
    records.append(record)


def read_bulk(entry, bulk, wanted, columns):
    """Map the first ``wanted`` rows of the bulk CSV, in file order.

    Malformed rows (CONNECTOR_DESIGN.md §5): ``csv.DictReader``'s
    reading is the rule. An empty line is skipped; a short row's missing cells
    are None (no id or identifier: ``missing_field``; no title: left out);
    cells past the header are ignored.

    Parsing:

    * The reader is non-strict, so a quote left open takes in the rest of
      the text and is saved as the last field; the Kotlin does the same.
    * Each mapped name must appear exactly once in the header; a missing
      or repeated one is ``bulk_unmapped``, so no column is picked by position.
    * The header and every row are read inside one ``try``, before any
      row is mapped, so any ``csv.Error`` is ``bad_data`` wherever it lies,
      as in the Kotlin, which parses the whole text first. A field over
      ``BULK_FIELD_LIMIT`` code points is one such error, and the Kotlin
      refuses it too. Any other non-strict ``csv.Error`` is not known here
      [GK].
    """
    if not columns or set(columns) != set(BULK_FIELDS):
        raise ConnectorError(BULK_UNMAPPED)
    try:
        text = bulk.data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ConnectorError(BAD_DATA) from None
    reader = csv.DictReader(io.StringIO(text, newline=""))
    try:
        header = reader.fieldnames or []
        rows = list(reader)
    except csv.Error:
        raise ConnectorError(BAD_DATA) from None
    if any(header.count(columns[field]) != 1 for field in BULK_FIELDS):
        raise ConnectorError(BULK_UNMAPPED)
    records = []
    seen = set()
    for row in rows:
        if len(records) >= wanted:
            break
        bill = {field: row[columns[field]] for field in BULK_FIELDS}
        add_record(records, seen, map_bill(entry, bill, bulk.obtained_at))
    return records


class Connector:
    """The connector's rules, run over a key provider, a transport and a clock."""

    def __init__(self, entry, key_provider, transport, clock, columns=None):
        """Check the entry and keep the parts. ``columns`` defaults to BULK_COLUMNS."""
        check_entry(entry)
        self.entry = entry
        self._key_provider = key_provider
        self._transport = transport
        self._clock = clock
        self._columns = BULK_COLUMNS if columns is None else columns
        self.requests_sent = 0

    def _send(self, url, key):
        """Send one GET with the key in the header only, and return the body."""
        if not is_allowed_address(url):
            raise ConnectorError(UNEXPECTED_SHAPE)
        self.requests_sent += 1
        try:
            reply = self._transport(Request(url, {KEY_HEADER: key}))
        except TransportError:
            raise ConnectorError(NETWORK_ERROR) from None
        if is_redirect(reply.status):
            raise ConnectorError(REDIRECT_REFUSED)
        if reply.status != 200:
            raise ConnectorError(http_failure_class(reply.status))
        return reply.body

    def _read_api(self, key, wanted, records):
        """Page through the API into ``records`` until ``wanted`` or the end."""
        size = min(self.entry["page_size"], wanted)
        seen = set()
        page = 1
        while len(records) < wanted:
            body = self._send(page_url(self.entry, page, size), key)
            reply = parse_json(body)
            retrieved_at = self._clock()
            if not isinstance(reply, dict):
                raise ConnectorError(UNEXPECTED_SHAPE)
            results = reply.get("results")
            pagination = reply.get("pagination")
            if not isinstance(results, list) or not isinstance(pagination, dict):
                raise ConnectorError(UNEXPECTED_SHAPE)
            if len(results) > size:
                raise ConnectorError(UNEXPECTED_SHAPE)
            for bill in results[: wanted - len(records)]:
                add_record(records, seen, map_bill(self.entry, bill, retrieved_at))
            max_page = pagination.get("max_page")
            if not results or type(max_page) is not int or page >= max_page:
                break
            page += 1

    def collect(self, wanted, bulk=None):
        """Return a Result with at most ``wanted`` records.

        No key (absent, empty or whitespace only): ``no_key`` and no request.
        HTTP 429: no retry; the bulk bytes
        supply the records (path ``bulk``), or with none supplied the result is
        ``http_429`` with path ``none``. Any other failure keeps the API
        records found before it. An empty answer is a success with no records.
        """
        key = self._key_provider()
        if not isinstance(key, str) or key.strip() == "":
            return Result([], NO_KEY, PATH_NONE)
        if wanted < 1:
            return Result([], None, PATH_API)
        records = []
        try:
            self._read_api(key, wanted, records)
        except ConnectorError as error:
            if error.failure_class != http_failure_class(LIMITED_STATUS):
                return Result(records, error.failure_class, PATH_API)
            if bulk is None:
                return Result([], error.failure_class, PATH_NONE)
            try:
                found = read_bulk(self.entry, bulk, wanted, self._columns)
            except ConnectorError as bulk_error:
                return Result([], bulk_error.failure_class, PATH_BULK)
            return Result(found, None, PATH_BULK)
        return Result(records, None, PATH_API)
