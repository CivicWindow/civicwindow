"""Validate the Open States API and bulk data for one state (tickets L325, L365).

This is a validation script, not the runtime connector. One run checks a bulk
file the owner downloaded, retrieves 50 bills of one session through the API
and compares ten of them with the bulk rows. The owner runs it twice and then
compares the two runs' identifiers. It uses only the standard library.

It reads one environment variable, the owner's own API key, and sends it only
in a request header to one host. The key is never printed, logged or written.
It reads no key file and no settings file.

Each state has one row in STATES. A row whose pinned bulk file or column
mapping is still empty is refused before the key is read.

Nothing happens on import. A live run makes network requests and is started by
the owner::

    python -I -B connectors/validate_openstates.py
        --state <state> --bulk-file <file> --out-dir <folder>

Both paths must be outside the repository. The bulk file is third-party data:
it is read in memory, never unpacked to disk, and nothing in it is run.
Without --state the state is Wisconsin.

The comparison of two runs reads no variable and makes no request::

    python -I -B connectors/validate_openstates.py
        --compare <stamp> <stamp> --run-root docs/data/L365_run/<state>
"""

import argparse
import csv
import hashlib
import http.client
import io
import json
import os
import platform
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

API_ROOT = "https://v3.openstates.org"
API_HOST = "v3.openstates.org"
KEY_VARIABLE = "OPENSTATES_API_KEY"
KEY_HEADER = "X-API-KEY"
JURISDICTION_NAME = "Wisconsin"
SESSION_NAME = "2023-2024 Regular Session"
BATCH_SIZE = 10
BATCHES = 5
BILL_COUNT = BATCH_SIZE * BATCHES
SAMPLE_POSITIONS = (1, 6, 11, 16, 21, 26, 31, 36, 41, 46)
MAX_REQUESTS = 20
# No rate limit is given in the saved pages. This spacing has no source.
PAUSE_SECONDS = 6.0
MAX_RETRIES = 2
TIMEOUT_SECONDS = 30.0
MAX_BODY_BYTES = 5_000_000
USER_AGENT = "openstates-source-validation-script/1.0"
RETRIED_CLASSES = ("timeout", "network_error", "incomplete_response")
REQUIRED_BILL_KEYS = ("id", "identifier", "session")
STAMP_PATTERN = re.compile(r"\d{8}T\d{6}Z")


@dataclass(frozen=True)
class BulkPin:
    """The size and sha256 the bulk file must have."""

    size: int
    sha256: str


@dataclass(frozen=True)
class Mapping:
    """Which bulk member is read and how its columns map to Bill fields."""

    member_suffix: str
    identifier_column: str
    session_column: str
    fields: tuple
    max_members: int
    max_unpacked_bytes: int


def build_mapping(sizes, member_suffix, identifier_column, session_column, fields):
    """Make the mapping table from the listing, or None while any part is empty.

    The sizes are the unpacked size of every listed member. Their number and
    their sum become the two limits.
    """
    if not all((sizes, member_suffix, identifier_column, session_column, fields)):
        return None
    return Mapping(
        member_suffix,
        identifier_column,
        session_column,
        tuple(fields),
        len(sizes),
        sum(sizes),
    )


BULK_PIN = BulkPin(
    22477044, "d97e29a3e6ac0990060abc0c9b769a734530409595be07c29acb04b753894c4d"
)
# The parts of the one mapping table, filled from the listing of the pinned bulk
# file's members and header rows (docs/data/OPENSTATES_SOURCE_NOTES.md, "Field
# mapping"). No whole member name is kept here, only the ending that picks the
# one member. If any part is emptied the script stops before it reads the key
# or sends a request.
# The unpacked size of every listed member, in listed order.
MEMBER_SIZES = (
    114,
    545997,
    7283011,
    407276,
    4256132,
    1613174,
    327628,
    2020719,
    1029766,
    618201,
    3547541,
    422815,
    322425,
    80303,
)
MEMBER_SUFFIX = "_bills.csv"
IDENTIFIER_COLUMN = "identifier"
SESSION_COLUMN = "session_identifier"
# Pairs of (column name, Bill field name): each column whose name is a Bill
# field name. Values are compared as given; nothing is normalized.
COMPARED_FIELDS = (
    ("id", "id"),
    ("title", "title"),
    ("classification", "classification"),
    ("subject", "subject"),
    ("jurisdiction", "jurisdiction"),
)
MAPPING = build_mapping(
    MEMBER_SIZES, MEMBER_SUFFIX, IDENTIFIER_COLUMN, SESSION_COLUMN, COMPARED_FIELDS
)


@dataclass(frozen=True)
class StateRow:
    """One state's session, run folder, pinned bulk file and column mapping.

    The name is the jurisdiction asked for and the prefix removed from session
    names. The folder is below docs/data. The parts after it stay empty until
    that state's own bulk file and zip listing are read.
    """

    name: str
    session_name: str
    folder: str
    bulk_size: int = 0
    bulk_sha256: str = ""
    member_sizes: tuple = ()
    member_suffix: str = ""
    identifier_column: str = ""
    session_column: str = ""
    compared_fields: tuple = ()

    def pin(self):
        """Return the pinned bulk file, or None while a part is empty."""
        if not (self.bulk_size and self.bulk_sha256):
            return None
        return BulkPin(self.bulk_size, self.bulk_sha256)

    def mapping(self):
        """Return the mapping table, or None while a part is empty."""
        return build_mapping(
            self.member_sizes,
            self.member_suffix,
            self.identifier_column,
            self.session_column,
            self.compared_fields,
        )


WISCONSIN = StateRow(
    JURISDICTION_NAME,
    SESSION_NAME,
    "L325_run",
    BULK_PIN.size,
    BULK_PIN.sha256,
    MEMBER_SIZES,
    MEMBER_SUFFIX,
    IDENTIFIER_COLUMN,
    SESSION_COLUMN,
    COMPARED_FIELDS,
)
# The unpacked size of every member of each further state's pinned bulk file.
# The files do not all hold the same members.
WASHINGTON_MEMBER_SIZES = (
    119,
    541210,
    8508588,
    463971,
    4486191,
    394745,
    575141,
    1340690,
    1988300,
    586275,
    27395348,
    701961,
    484691,
    66708,
)
GEORGIA_MEMBER_SIZES = (
    117,
    796890,
    1918032,
    4755039,
    2078141,
    4293990,
    1240841,
    1160889,
    557363,
    39174300,
    640972,
    356771,
    84751,
)
NORTH_CAROLINA_MEMBER_SIZES = (
    114,
    811958,
    3644394,
    256529,
    3650076,
    540445,
    855860,
    177325,
    10192375,
    360301,
    123142,
    77559,
)
TEXAS_MEMBER_SIZES = (
    112,
    4036994,
    28980463,
    3954243,
    441425,
    5189981,
    1991879,
    2387194,
    2626358,
    7095078,
    63584,
)
FLORIDA_MEMBER_SIZES = (
    114,
    281504,
    935066,
    6149329,
    260308,
    1095137,
    850771,
    346060,
    1000546,
    777829,
    807476,
    16009754,
    897009,
    568079,
    32441,
)
# Two Texas member names end in MEMBER_SUFFIX, so its row's ending is longer and
# only the bills member has it.
TEXAS_MEMBER_SUFFIX = "_88_bills.csv"
# The sessions of the five further states are chosen from the owner's saved
# session listing (docs/data/OPENSTATES_SOURCE_NOTES.md). Their pins and member
# sizes are their own; the columns they are read by are present in each header.
STATES = {
    "wisconsin": WISCONSIN,
    "washington": StateRow(
        "Washington",
        "2023-2024 Regular Session",
        "L365_run/washington",
        47536140,
        "7957bb5d614246d7f5236a75aff605faa7abec7d1eb4713e9f9183199e158f3b",
        WASHINGTON_MEMBER_SIZES,
        MEMBER_SUFFIX,
        IDENTIFIER_COLUMN,
        SESSION_COLUMN,
        COMPARED_FIELDS,
    ),
    "georgia": StateRow(
        "Georgia",
        "2023-2024 Regular Session",
        "L365_run/georgia",
        57060028,
        "da2dc819ae05a0af7b1f7b97445b6e205fa574b7339d6773ce542cec95e45b8a",
        GEORGIA_MEMBER_SIZES,
        MEMBER_SUFFIX,
        IDENTIFIER_COLUMN,
        SESSION_COLUMN,
        COMPARED_FIELDS,
    ),
    "north_carolina": StateRow(
        "North Carolina",
        "2023-2024 Session",
        "L365_run/north_carolina",
        20691722,
        "22a26e28ad410e6075f1be3c5a59f57f26245e12ef3ded076922427c8c028002",
        NORTH_CAROLINA_MEMBER_SIZES,
        MEMBER_SUFFIX,
        IDENTIFIER_COLUMN,
        SESSION_COLUMN,
        COMPARED_FIELDS,
    ),
    "texas": StateRow(
        "Texas",
        "88th Legislature (2023)",
        "L365_run/texas",
        56768783,
        "9712b355665973d9415e2da190029f0cfd2792154ef2d7dac5902aecdd704698",
        TEXAS_MEMBER_SIZES,
        TEXAS_MEMBER_SUFFIX,
        IDENTIFIER_COLUMN,
        SESSION_COLUMN,
        COMPARED_FIELDS,
    ),
    "florida": StateRow(
        "Florida",
        "2023 Regular Session",
        "L365_run/florida",
        30013509,
        "29e7079937a2c4919e66652bbe9d1d3521c989d822152b779861b3d286dea2a8",
        FLORIDA_MEMBER_SIZES,
        MEMBER_SUFFIX,
        IDENTIFIER_COLUMN,
        SESSION_COLUMN,
        COMPARED_FIELDS,
    ),
}


class StepError(Exception):
    """A step that failed, named by its failure class."""

    def __init__(self, failure_class, status=None, retry_after=None):
        """Keep the class, the HTTP status and any Retry-After value."""
        super().__init__(failure_class)
        self.failure_class = failure_class
        self.status = status
        self.retry_after = retry_after


class StopRunError(Exception):
    """End the run early. The failure is already in the report."""


@dataclass(frozen=True)
class Response:
    """One HTTP response."""

    status: int
    body: bytes


def utc_now():
    """Return the current time in UTC."""
    return datetime.now(timezone.utc)


def iso_time(moment):
    """Format a UTC time as ISO 8601."""
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_hex(data):
    """Return the sha256 of some bytes."""
    return hashlib.sha256(data).hexdigest()


def is_inside(path, folder):
    """Tell whether a path is a folder or lies below it."""
    child = Path(os.path.normcase(path.resolve()))
    parent = Path(os.path.normcase(folder.resolve()))
    return child == parent or parent in child.parents


def read_key(environ):
    """Read the one key variable, remove it and return the key.

    The mapping to read is passed in. No other name is read. The messages of
    the failures hold no part of the value.
    """
    value = environ.get(KEY_VARIABLE)
    if not value:
        raise StepError("key_missing")
    environ.pop(KEY_VARIABLE, None)
    if not (value.isascii() and value.isprintable()) or " " in value:
        raise StepError("key_refused")
    return value


def check_address(url):
    """Refuse any address that is not HTTPS to the one API host."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.netloc != API_HOST:
        raise StepError("wrong_host")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Follow no redirect, since a header could be carried to its target."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Fail by name instead of following."""
        raise StepError("redirect", code)


def build_request(url, key):
    """Build a GET request that carries the key in its header only."""
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        KEY_HEADER: key,
    }
    return urllib.request.Request(url, headers=headers, method="GET")


def build_opener():
    """Build an opener with no proxy lookup and no redirect following."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def status_failure_class(status):
    """Name the failure class of an HTTP status other than 200."""
    if status in (401, 403):
        return "bad_key"
    if status == 429:
        return "quota"
    if 300 <= status < 400:
        return "redirect"
    return f"http_{status}"


def urllib_transport(url, key, timeout):
    """Request an address over the network and return its response."""
    check_address(url)
    try:
        with build_opener().open(build_request(url, key), timeout=timeout) as reply:
            body = reply.read(MAX_BODY_BYTES + 1)
            unread = getattr(reply, "length", None)
            status = reply.status
    except urllib.error.HTTPError as error:
        retry_after = None
        if error.code == 429 and error.headers:
            retry_after = error.headers.get("Retry-After")
        raise StepError(
            status_failure_class(error.code), error.code, retry_after
        ) from None
    except urllib.error.URLError as error:
        timed_out = isinstance(error.reason, TimeoutError)
        raise StepError("timeout" if timed_out else "network_error") from None
    except TimeoutError:
        raise StepError("timeout") from None
    except (OSError, http.client.HTTPException):
        raise StepError("network_error") from None
    if len(body) > MAX_BODY_BYTES:
        raise StepError("response_too_large", status)
    if unread:
        raise StepError("incomplete_response", status)
    return Response(status, body)


def is_retryable(error):
    """Tell whether a failed request may be tried again.

    A 429 is not retried: it is a quota signal for a keyed API.
    """
    if error.failure_class in RETRIED_CLASSES:
        return True
    return error.status is not None and error.status >= 500


def holds_key(data, key):
    """Tell whether some bytes hold the key as it is."""
    return bool(key) and key.encode("ascii") in data


class Fetcher:
    """Send requests one at a time, spaced, counted and retried within bounds."""

    def __init__(self, transport, sleep, key):
        """Take the transport, the sleep function and the key."""
        self._transport = transport
        self._sleep = sleep
        self._key = key
        self.requests_sent = 0

    def fetch(self, url):
        """Return a status 200 response or raise StepError."""
        check_address(url)
        attempt = 0
        while True:
            if self.requests_sent >= MAX_REQUESTS:
                raise StepError("request_limit")
            if self.requests_sent:
                self._sleep(PAUSE_SECONDS)
            self.requests_sent += 1
            try:
                response = self._transport(url, self._key, TIMEOUT_SECONDS)
                if response.status != 200:
                    raise StepError(
                        status_failure_class(response.status), response.status
                    )
                if holds_key(response.body, self._key):
                    raise StepError("key_echoed", response.status)
                return response
            except StepError as error:
                if attempt >= MAX_RETRIES or not is_retryable(error):
                    raise
                attempt += 1


class Output:
    """Write every file of a run, after the key check."""

    def __init__(self):
        """Start with no key to look for."""
        self.key = None

    def write(self, path, data):
        """Write a new file. Write nothing if the content holds the key."""
        if holds_key(data, self.key):
            raise StepError("key_echoed")
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "xb") as handle:
            handle.write(data)

    def write_json(self, path, value):
        """Write a JSON file in UTF-8 with LF line ends."""
        self.write(path, (json.dumps(value, indent=2) + "\n").encode("utf-8"))


def is_safe_member_name(name):
    """Tell whether a zip member name is a plain relative path."""
    if not name or "\\" in name or "\x00" in name or ":" in name:
        return False
    if name.startswith("/"):
        return False
    return ".." not in name.split("/")


def check_pin(data, pin):
    """Refuse a bulk file that is not the pinned one."""
    if len(data) != pin.size or sha256_hex(data) != pin.sha256:
        raise StepError("bad_bulk_file")


def read_member(archive, mapping):
    """Check every member of the zip and return the bytes of the one mapped."""
    members = archive.infolist()
    names = [member.filename for member in members]
    if (
        len(members) > mapping.max_members
        or len(set(names)) != len(names)
        or not all(is_safe_member_name(name) for name in names)
        or any(member.flag_bits & 0x1 for member in members)
        or sum(member.file_size for member in members) > mapping.max_unpacked_bytes
    ):
        raise StepError("bad_bulk_file")
    wanted = [name for name in names if name.endswith(mapping.member_suffix)]
    if len(wanted) != 1:
        raise StepError("bad_bulk_file")
    with archive.open(wanted[0]) as member:
        data = member.read(mapping.max_unpacked_bytes + 1)
    if len(data) > mapping.max_unpacked_bytes:
        raise StepError("bad_bulk_file")
    return data


def parse_rows(data, mapping):
    """Read the bills CSV.

    Return the rows by identifier and the one session value the rows hold.
    """
    try:
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
        header = reader.fieldnames or []
        needed = [mapping.identifier_column, mapping.session_column]
        needed += [column for column, _ in mapping.fields]
        if not set(needed) <= set(header):
            raise StepError("missing_field")
        rows = {}
        sessions = set()
        for row in reader:
            identifier = row[mapping.identifier_column]
            ragged = None in row or None in row.values()
            if not identifier or identifier in rows or ragged:
                raise StepError("bad_data")
            rows[identifier] = row
            sessions.add(row[mapping.session_column])
    except (UnicodeDecodeError, csv.Error):
        raise StepError("bad_data") from None
    if len(sessions) != 1 or "" in sessions:
        raise StepError("bulk_session_differs")
    return rows, sessions.pop()


def read_bulk(path, mapping, pin):
    """Check the bulk file and return its rows and its session value."""
    try:
        data = path.read_bytes()
    except OSError:
        raise StepError("bad_bulk_file") from None
    check_pin(data, pin)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            member = read_member(archive, mapping)
    except (zipfile.BadZipFile, NotImplementedError, OSError, RuntimeError):
        raise StepError("bad_bulk_file") from None
    return parse_rows(member, mapping)


def parse_page(body):
    """Parse one API answer into its results and its pagination."""
    try:
        value = json.loads(body.decode("utf-8-sig"))
        results = value["results"]
        pagination = value["pagination"]
        max_page = pagination["max_page"]
        total_items = pagination["total_items"]
    except (ValueError, RecursionError, KeyError, TypeError):
        raise StepError("bad_data", 200) from None
    if (
        not isinstance(results, list)
        or not all(isinstance(item, dict) for item in results)
        or type(max_page) is not int
        or type(total_items) is not int
    ):
        raise StepError("bad_data", 200)
    return results, max_page, total_items


def jurisdictions_url(page):
    """Form the address of one page of the state jurisdictions."""
    query = urllib.parse.urlencode(
        [
            ("classification", "state"),
            ("include", "legislative_sessions"),
            ("page", str(page)),
        ]
    )
    return f"{API_ROOT}/jurisdictions?{query}"


def select_identifiers(identifiers):
    """Pick the 50 identifiers to retrieve from the bulk identifiers.

    Exact duplicates are dropped and the rest sorted. Of N identifiers, the
    ones at positions floor(i * N / 50) for i = 0 to 49 are taken. This reads
    no variable and sends nothing.
    """
    ordered = sorted(set(identifiers))
    count = len(ordered)
    if count < BILL_COUNT:
        raise StepError("fewer_than_50")
    return [ordered[i * count // BILL_COUNT] for i in range(BILL_COUNT)]


def batch_url(session, identifiers, jurisdiction=JURISDICTION_NAME):
    """Form the address of one batch: one identifier pair per selected bill."""
    query = urllib.parse.urlencode(
        {
            "jurisdiction": jurisdiction,
            "session": session,
            "identifier": list(identifiers),
            "per_page": str(BATCH_SIZE),
            "page": "1",
        },
        doseq=True,
    )
    return f"{API_ROOT}/bills?{query}"


def session_matches(name, state=WISCONSIN):
    """Tell whether a session name is the wanted one, with or without the state."""
    return name.removeprefix(f"{state.name} ") == state.session_name


def text_of(value):
    """Turn an API value into the text that is compared.

    A string stays as it is, an absent value is empty and any other value is
    compact JSON. Nothing is trimmed or rewritten.
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compare_value(api_text, bulk_text):
    """Name the result of one field of a bill that the bulk data holds."""
    if api_text == bulk_text:
        return "same"
    if bulk_text == "":
        return "missing_in_bulk"
    if api_text == "":
        return "missing_in_api"
    return "differs"


def sample_identifiers(identifiers):
    """Return the identifiers at the ten sample positions of the sorted list."""
    ordered = sorted(identifiers)
    return [ordered[position - 1] for position in SAMPLE_POSITIONS]


def compare_sample(bills, rows, mapping):
    """Compare the sample bills.

    Return the entries to commit, which hold hashes only, and the values that
    stay outside the repository.
    """
    by_identifier = {bill["identifier"]: bill for bill in bills}
    entries = []
    values = []
    for identifier in sample_identifiers(by_identifier):
        bill = by_identifier[identifier]
        row = rows.get(identifier)
        for column, field in mapping.fields:
            api_text = text_of(bill.get(field))
            bulk_text = None if row is None else row[column]
            if row is None:
                result = "missing_in_bulk"
                bulk_hash = None
            else:
                result = compare_value(api_text, bulk_text)
                bulk_hash = sha256_hex(bulk_text.encode("utf-8"))
            entries.append(
                {
                    "identifier": identifier,
                    "field": field,
                    "result": result,
                    "live_sha256": sha256_hex(api_text.encode("utf-8")),
                    "bulk_sha256": bulk_hash,
                }
            )
            values.append(
                {
                    "identifier": identifier,
                    "field": field,
                    "api": api_text,
                    "bulk": bulk_text,
                }
            )
    return entries, values


class Run:
    """One retrieval pass and the files it writes."""

    def __init__(self, bulk_file, out_dir, clone_root, stamp, clock, state=WISCONSIN):
        """Set the folders of this run and an empty report."""
        self.bulk_file = bulk_file
        self.state = state
        self.run_dir = clone_root / "docs" / "data" / state.folder / stamp
        self.held_dir = out_dir / stamp
        self.clock = clock
        self.output = Output()
        self.fetcher = None
        self.report = {
            "script_sha256": sha256_hex(Path(__file__).read_bytes()),
            "python_version": platform.python_version(),
            "stamp": stamp,
            "started_at": iso_time(clock()),
            "ended_at": None,
            "outcome": "failure",
            "jurisdiction": state.name,
            "session_name": state.session_name,
            "session_identifier": None,
            "selection": "bulk_identifiers",
            "batch_size": BATCH_SIZE,
            "batches": BATCHES,
            "bulk_identifier_count": None,
            "selected_identifiers": [],
            "bulk": None,
            "steps": {
                "mapping": "not_run",
                "bulk_file": "not_run",
                "selection": "not_run",
                "key": "not_run",
                "session": "not_run",
                "bills": "not_run",
                "comparison": "not_run",
            },
            "counts": {},
            "lookup_miss": None,
            "selection_mismatch": None,
            "retry_after": None,
            "failures": [],
        }

    def fail(self, step, failure_class):
        """Record one failure and say it plainly."""
        self.report["failures"].append({"step": step, "failure_class": failure_class})
        print(f"FAILED step={step} class={failure_class}", file=sys.stderr)

    def step(self, name, action, *arguments):
        """Do one step, and end the run if it fails."""
        try:
            value = action(*arguments)
        except StepError as error:
            self.report["steps"][name] = "failure"
            if error.status == 429 and error.retry_after is not None:
                self.report["retry_after"] = error.retry_after
            self.fail(name, error.failure_class)
            raise StopRunError from None
        self.report["steps"][name] = "success"
        return value

    def check_mapping(self, mapping, pin):
        """Stop while the mapping table or the pinned bulk file is empty."""
        if mapping is None or not mapping.fields:
            raise StepError("mapping_not_fixed")
        if pin is None or not (pin.size and pin.sha256):
            raise StepError("pin_not_fixed")

    def check_bulk(self, mapping, pin):
        """Read the bulk rows, and record the file's size and sha256 only."""
        rows, session_value = read_bulk(self.bulk_file, mapping, pin)
        self.report["bulk"] = {"size": pin.size, "sha256": pin.sha256}
        self.report["counts"]["bulk_bills"] = len(rows)
        return rows, session_value

    def select(self, rows):
        """Pick the 50 identifiers from the bulk rows and record them."""
        self.report["bulk_identifier_count"] = len(set(rows))
        selected = select_identifiers(rows)
        self.report["selected_identifiers"] = selected
        return selected

    def keep(self, name, response):
        """Hold one raw answer outside the repository."""
        self.output.write(self.held_dir / "api" / f"{name}.json", response.body)

    def find_session(self, bulk_session):
        """Return the API's identifier of the wanted session."""
        page = 1
        names = []
        while True:
            response = self.fetcher.fetch(jurisdictions_url(page))
            self.keep(f"jurisdictions_{page}", response)
            results, max_page, _ = parse_page(response.body)
            found = [r for r in results if r.get("name") == self.state.name]
            names += [r.get("name") for r in results]
            if found or page >= max_page:
                break
            page += 1
        if len(found) != 1:
            self.report["lookup_miss"] = {"jurisdiction_names": names}
            raise StepError("jurisdiction_not_found")
        sessions = found[0].get("legislative_sessions")
        if not isinstance(sessions, list) or not all(
            isinstance(item, dict)
            and isinstance(item.get("name"), str)
            and isinstance(item.get("identifier"), str)
            for item in sessions
        ):
            raise StepError("bad_data", 200)
        matches = [s for s in sessions if session_matches(s["name"], self.state)]
        if len(matches) != 1:
            self.report["lookup_miss"] = {
                "sessions": [
                    {"name": item["name"], "identifier": item["identifier"]}
                    for item in sessions
                ]
            }
            raise StepError("session_not_unique" if matches else "session_not_found")
        match = matches[0]
        identifier = match["identifier"]
        self.report["session_identifier"] = identifier
        if bulk_session not in (identifier, match["name"]) and not session_matches(
            bulk_session, self.state
        ):
            raise StepError("bulk_session_differs")
        return identifier

    def retrieve_bills(self, session, selected):
        """Retrieve the selected bills, five batches of ten by identifier.

        A bill seen in an earlier batch stops the run first. Then the batch
        must hold exactly the identifiers asked for, on one page. Each batch
        is sorted by identifier; the order of the rows in an answer is not used.
        """
        bills = []
        seen_ids = set()
        seen_identifiers = set()
        for batch in range(BATCHES):
            requested = selected[batch * BATCH_SIZE : (batch + 1) * BATCH_SIZE]
            url = batch_url(session, requested, self.state.name)
            response = self.fetcher.fetch(url)
            self.keep(f"bills_{batch + 1}", response)
            results, max_page, total_items = parse_page(response.body)
            for bill in results:
                if not all(
                    isinstance(bill.get(key), str) and bill[key]
                    for key in REQUIRED_BILL_KEYS
                ):
                    raise StepError("missing_field", 200)
                if bill["session"] != session:
                    raise StepError("bad_data", 200)
                if bill["id"] in seen_ids or bill["identifier"] in seen_identifiers:
                    raise StepError("repeated_bill", 200)
                seen_ids.add(bill["id"])
                seen_identifiers.add(bill["identifier"])
            returned = sorted(bill["identifier"] for bill in results)
            if (
                returned != sorted(requested)
                or len(results) != BATCH_SIZE
                or max_page != 1
                or total_items != BATCH_SIZE
            ):
                self.report["selection_mismatch"] = {
                    "batch": batch + 1,
                    "requested": sorted(requested),
                    "returned": returned,
                }
                raise StepError("selection_mismatch", 200)
            bills += sorted(results, key=lambda bill: bill["identifier"])
        self.report["counts"]["api_bills"] = len(bills)
        return bills

    def compare_and_write(self, bills, rows, mapping):
        """Compare the sample and write the outputs of a complete retrieval."""
        entries, values = compare_sample(bills, rows, mapping)
        identifiers = sorted(bill["identifier"] for bill in bills)
        ids = "".join(f"{identifier}\n" for identifier in identifiers).encode("utf-8")
        results = [entry["result"] for entry in entries]
        missing = sorted(
            {e["identifier"] for e in entries if e["identifier"] not in rows}
        )
        summary = {
            "api_bills": len(bills),
            "ids_sha256": sha256_hex(ids),
            "sample_bills": len(SAMPLE_POSITIONS),
            "sample_missing_in_bulk": missing,
            "result_counts": {r: results.count(r) for r in sorted(set(results))},
        }
        self.output.write_json(self.held_dir / "sample_values.json", values)
        self.output.write(self.run_dir / "ids.txt", ids)
        self.output.write_json(self.run_dir / "sample_comparison.json", entries)
        self.output.write_json(self.run_dir / "run_summary.json", summary)

    def execute(self, mapping, pin, environ, transport, sleep):
        """Do the steps in order. The key is read only after the checks."""
        self.step("mapping", self.check_mapping, mapping, pin)
        rows, bulk_session = self.step("bulk_file", self.check_bulk, mapping, pin)
        selected = self.step("selection", self.select, rows)
        key = self.step("key", read_key, environ)
        self.output.key = key
        self.fetcher = Fetcher(transport, sleep, key)
        session = self.step("session", self.find_session, bulk_session)
        bills = self.step("bills", self.retrieve_bills, session, selected)
        self.step("comparison", self.compare_and_write, bills, rows, mapping)

    def write_report(self):
        """Close the report and write it, without anything that holds the key."""
        self.report["ended_at"] = iso_time(self.clock())
        if self.fetcher is not None:
            self.report["counts"]["requests"] = self.fetcher.requests_sent
        if not self.report["failures"] and all(
            state == "success" for state in self.report["steps"].values()
        ):
            self.report["outcome"] = "success"
        try:
            self.output.write_json(self.run_dir / "run_report.json", self.report)
        except StepError:
            self.report["outcome"] = "failure"
            self.report["lookup_miss"] = None
            self.report["selection_mismatch"] = None
            self.report["retry_after"] = None
            self.report["session_identifier"] = None
            self.fail("report", "key_echoed")
            self.output.write_json(self.run_dir / "run_report.json", self.report)


def run(
    bulk_file,
    out_dir,
    clone_root,
    mapping,
    pin,
    environ,
    transport,
    sleep,
    clock,
    state=WISCONSIN,
):
    """Do one retrieval pass and return its exit code: 0 only if all passed."""
    if is_inside(bulk_file, clone_root):
        print("FAILED step=arguments class=bulk_file_inside_clone", file=sys.stderr)
        return 1
    if is_inside(out_dir, clone_root):
        print("FAILED step=arguments class=out_dir_inside_clone", file=sys.stderr)
        return 1
    stamp = clock().strftime("%Y%m%dT%H%M%SZ")
    current = Run(bulk_file, out_dir, clone_root, stamp, clock, state)
    if current.run_dir.exists() or current.held_dir.exists():
        print("FAILED step=arguments class=stamp_folder_exists", file=sys.stderr)
        return 1
    try:
        current.run_dir.mkdir(parents=True)
    except OSError:
        print("FAILED step=arguments class=run_folder_unwritable", file=sys.stderr)
        return 1
    try:
        current.execute(mapping, pin, environ, transport, sleep)
    except StopRunError:
        pass
    except KeyboardInterrupt:
        current.fail("run", "interrupted")
    except Exception as error:
        current.fail("run", f"internal_error:{type(error).__name__}")
    finally:
        try:
            current.write_report()
        except (OSError, StepError):
            current.report["outcome"] = "failure"
            print("FAILED step=report class=report_unwritable", file=sys.stderr)
    return 0 if current.report["outcome"] == "success" else 1


def compare_runs(clone_root, first, second, run_root=None):
    """Record whether two runs hold the same identifiers.

    This reads two committed files of each run. It reads no variable and makes
    no request. Return 0 only if both runs succeeded and the identifiers are
    the same. The run root is the folder that holds both runs; it must be
    below the clone's docs/data, and without one it is Wisconsin's.
    """
    for stamp in (first, second):
        if not STAMP_PATTERN.fullmatch(stamp):
            print("FAILED step=compare class=bad_stamp", file=sys.stderr)
            return 1
    data = clone_root / "docs" / "data"
    folder = data / WISCONSIN.folder if run_root is None else clone_root / run_root
    if not is_inside(folder, data):
        print("FAILED step=compare class=bad_run_root", file=sys.stderr)
        return 1
    target = folder / f"compare_{first}_{second}.json"
    if first == second or target.exists():
        print("FAILED step=compare class=compare_refused", file=sys.stderr)
        return 1
    sets = []
    succeeded = []
    try:
        for stamp in (first, second):
            report_text = (folder / stamp / "run_report.json").read_bytes()
            succeeded.append(json.loads(report_text)["outcome"] == "success")
            ids = (folder / stamp / "ids.txt").read_text(encoding="utf-8")
            sets.append(set(ids.splitlines()))
    except (OSError, ValueError, KeyError, TypeError):
        print("FAILED step=compare class=run_unreadable", file=sys.stderr)
        return 1
    differing = sorted(sets[0] ^ sets[1])
    result = {
        "stamps": [first, second],
        "runs_succeeded": succeeded,
        "id_counts": [len(ids) for ids in sets],
        "same_identifiers": not differing,
        "differing_identifiers": differing,
    }
    try:
        Output().write_json(target, result)
    except OSError:
        print("FAILED step=compare class=compare_unwritable", file=sys.stderr)
        return 1
    return 0 if all(succeeded) and not differing else 1


def main(argv=None):
    """Read the command line, then compare two runs or start a live run."""
    parser = argparse.ArgumentParser(
        description="Validate the Open States source for one state."
    )
    parser.add_argument(
        "--state", choices=list(STATES), help="with a run; without it, wisconsin"
    )
    parser.add_argument("--bulk-file", type=Path)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--compare", nargs=2, metavar=("STAMP_A", "STAMP_B"))
    parser.add_argument(
        "--run-root",
        type=Path,
        help="with --compare: the folder of the two runs, below docs/data",
    )
    arguments = parser.parse_args(argv)
    clone_root = Path(__file__).resolve().parent.parent
    if arguments.compare:
        if arguments.state:
            parser.error("--state is for a run; a comparison takes --run-root")
        return compare_runs(clone_root, *arguments.compare, arguments.run_root)
    if arguments.run_root:
        parser.error("--run-root is used with --compare only")
    if arguments.bulk_file is None or arguments.out_dir is None:
        parser.error("a run needs --bulk-file and --out-dir")
    row = STATES[arguments.state or "wisconsin"]
    return run(
        arguments.bulk_file,
        arguments.out_dir,
        clone_root,
        row.mapping(),
        row.pin(),
        os.environ,
        urllib_transport,
        time.sleep,
        utc_now,
        row,
    )


if __name__ == "__main__":
    sys.exit(main())
