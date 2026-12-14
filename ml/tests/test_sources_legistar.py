"""Tests for ml/sources/legistar.py (T-025, AC-1 to AC-8 and AC-11 to AC-14).

No test opens a socket. Every token here is a fake: a random 32-character string
made by `secrets.token_hex(16)`.
"""

from __future__ import annotations

import ast
import email.message
import hashlib
import http.client
import importlib.util
import io
import json
import logging
import re
import secrets
import socket
import sys
import traceback
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
ML_DIR = TESTS_DIR.parent
REPO_DIR = ML_DIR.parent
SOURCE_FILE = ML_DIR / "sources" / "legistar.py"
FIXTURES = TESTS_DIR / "fixtures" / "legistar"
TERMS_FILE = REPO_DIR / "docs" / "ai-ml" / "source_terms.md"
TOKEN_ENV = "LEGISTAR_TOKEN_NYC"

CLIENT_LIST = {
    "madison",
    "seattle",
    "atlantaga",
    "charlottenc",
    "wake",
    "austintexas",
    "harriscountytx",
    "houstonisd",
    "miamidade",
    "nyc",
}


def _load_module():
    # ml/ has no package setting for pytest, so the module is loaded from its path.
    spec = importlib.util.spec_from_file_location(
        "civicwindow_ml_sources_legistar",
        SOURCE_FILE,
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


legistar = _load_module()


# AC-5: no network. Every socket open fails the test, and any attempt is also caught
# after each test, in case code under test swallowed the error.


class NetworkBlockedError(AssertionError):
    """Raised on any socket open.

    Not an OSError, so no transport can turn it into its own error.
    """


_ATTEMPTS: list[str] = []


def _refuse(*args, **kwargs):
    _ATTEMPTS.append("socket")
    raise NetworkBlockedError("a test tried to open a socket")


@pytest.fixture(scope="module", autouse=True)
def _no_network():
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(socket.socket, "connect", _refuse)
        patch.setattr(socket.socket, "connect_ex", _refuse)
        for name in (
            "create_connection",
            "getaddrinfo",
            "gethostbyname",
            "gethostbyname_ex",
            "gethostbyaddr",
        ):
            patch.setattr(socket, name, _refuse)
        yield


@pytest.fixture(autouse=True)
def _no_socket_attempt():
    _ATTEMPTS.clear()
    yield
    assert not _ATTEMPTS, "a test tried to open a socket"


@pytest.fixture
def fake_token(monkeypatch):
    """Set a fake token in the environment and return it."""
    token = secrets.token_hex(16)
    monkeypatch.setenv(TOKEN_ENV, token)
    return token


class FakeTransport(legistar.Transport):
    """Serves the fixtures, or fails in the mode it was given.

    Its failures put the sent URL (with the token) in their text on purpose, to show
    that the module drops that text.
    """

    def __init__(self, mode: str = "ok") -> None:
        """Set the mode: ok, 403, timeout or bad_json."""
        super().__init__(timeout=1.0)
        self.mode = mode
        self.received: list[str] = []

    def _open(self, sent_url: str, timeout: float) -> bytes:
        self.received.append(sent_url)
        if self.mode == "403":
            body = io.BytesIO((FIXTURES / "error_403.txt").read_bytes())
            raise urllib.error.HTTPError(
                sent_url, 403, f"Forbidden {sent_url}", email.message.Message(), body
            )
        if self.mode == "timeout":
            raise TimeoutError(f"timed out reading {sent_url}")
        if self.mode == "bad_json":
            return (FIXTURES / "bad_json.txt").read_bytes()
        _, _, client, endpoint = urllib.parse.urlsplit(sent_url).path.split("/")
        return (FIXTURES / f"{client}_{endpoint}.json").read_bytes()

    def __repr__(self) -> str:
        """Return a repr that holds the mode only."""
        return f"FakeTransport(mode={self.mode!r})"


class _IncompleteResponse:
    """A response whose body read fails with http.client.IncompleteRead (r3, F-4).

    The partial bytes it holds are the sent URL, so a leak of the caught exception
    would show the token.
    """

    def __init__(self, url: str) -> None:
        """Keep the sent URL."""
        self.url = url

    def __enter__(self):
        """Return the response itself."""
        return self

    def __exit__(self, *exc_info):
        """Let any exception through."""
        return False

    def read(self, *args):
        """Raise IncompleteRead, with the sent URL as its partial bytes."""
        raise http.client.IncompleteRead(self.url.encode("ascii"), 10)


class StubConnectionHandler(urllib.request.BaseHandler):
    """AC-11: the real transport's connection layer, stubbed.

    It raises the library's own exception types, with the sent URL in their text,
    and records the URL it was handed.
    """

    def __init__(self, failure: str) -> None:
        """Set the failure to raise."""
        self.failure = failure
        self.urls: list[str] = []

    def https_open(self, req):
        """Record the URL, then fail the way `failure` names."""
        url = req.full_url
        self.urls.append(url)
        if self.failure == "connection":
            raise urllib.error.URLError(ConnectionRefusedError(61, f"refused: {url}"))
        if self.failure == "connect_timeout":
            raise urllib.error.URLError(TimeoutError(f"timed out: {url}"))
        if self.failure == "read_timeout":
            raise TimeoutError(f"timed out reading {url}")
        if self.failure == "incomplete_read":
            return _IncompleteResponse(url)
        raise urllib.error.HTTPError(
            url, 403, f"Forbidden {url}", email.message.Message(), io.BytesIO(b"denied")
        )


def _assert_no_token(token, capsys, caplog, *objects):
    """Assert that no captured text holds the token (AC-2's capture).

    The capture: stdout, stderr, log records, and str, repr and the full traceback
    of every object given.
    """
    captured = capsys.readouterr()
    texts = [captured.out, captured.err, caplog.text]
    texts += [record.getMessage() for record in caplog.records]
    for obj in objects:
        texts += [str(obj), repr(obj)]
        if isinstance(obj, BaseException):
            texts += traceback.format_exception(obj)
    for text in texts:
        assert token not in text


# AC-1: the no-token path.


def test_ac1_no_token_path_madison(fake_token):
    """Check that a no-token client sends no token, even with one set for nyc."""
    transport = FakeTransport()
    client = legistar.LegistarClient("madison", transport)
    rows = client.matters()
    assert len(rows) == 2
    (sent,) = transport.received
    assert "token=" not in sent
    assert "token" not in urllib.parse.parse_qs(urllib.parse.urlsplit(sent).query)
    assert fake_token not in sent
    assert sent == client.request("matters").url


def test_ac1_url_forms_match_the_client_verified_forms():
    """Check the matters and events URLs against the verified client forms."""
    client = legistar.LegistarClient("madison", FakeTransport())
    assert client.request("matters").url == (
        "https://webapi.legistar.com/v1/madison/matters"
        "?$top=10&$orderby=MatterLastModifiedUtc%20desc"
    )
    assert client.request("events").url == (
        "https://webapi.legistar.com/v1/madison/events"
        "?$top=10&$orderby=EventDate%20desc"
    )
    assert "$skip=20" in client.request("events", top=10, skip=20).url


def test_matters_keep_only_the_nine_fields():
    """Check that matter rows keep only the nine `MATTER_FIELDS`."""
    rows = legistar.LegistarClient("madison", FakeTransport()).matters()
    for row in rows:
        assert tuple(row) == legistar.MATTER_FIELDS
    assert all("MatterNotes" not in row for row in rows)


@pytest.mark.parametrize("top", [0, 1001])
def test_top_outside_the_cap_is_refused(top):
    """Check that a `top` outside 1 to `MAX_TOP` is refused."""
    client = legistar.LegistarClient("madison", FakeTransport())
    with pytest.raises(legistar.LegistarError):
        client.request("matters", top=top)


# AC-2: the fake-token path.


def test_ac2_fake_token_reaches_only_the_sent_url(fake_token, capsys, caplog):
    """Check that the fake token is in each sent URL once and in no output."""
    caplog.set_level(logging.DEBUG)
    transport = FakeTransport()
    client = legistar.LegistarClient("nyc", transport)
    request = client.request("matters")
    matters = client.fetch(request)
    events = client.events()
    print(client, request, request.url, transport)  # what a caller would display
    assert len(transport.received) == 2
    for sent in transport.received:
        assert sent.count(fake_token) == 1
        assert sent.endswith(f"&token={fake_token}")
    assert any(record.getMessage().startswith("GET ") for record in caplog.records)
    _assert_no_token(
        fake_token,
        capsys,
        caplog,
        client,
        request,
        transport,
        matters,
        events,
        *matters,
        *events,
    )


# AC-3: errors stay token-free.


@pytest.mark.parametrize(
    "mode, kind, status",
    [
        ("403", "http_error", 403),
        ("timeout", "timeout", None),
        ("bad_json", "bad_json", None),
    ],
)
def test_ac3_errors_stay_token_free(mode, kind, status, fake_token, capsys, caplog):
    """Check that each failure raises a token-free `FetchError` from None."""
    caplog.set_level(logging.DEBUG)
    transport = FakeTransport(mode)
    client = legistar.LegistarClient("nyc", transport)
    with pytest.raises(legistar.FetchError) as info:
        client.matters()
    error = info.value
    assert (error.kind, error.status) == (kind, status)
    assert error.__cause__ is None
    assert error.__suppress_context__ is True
    assert transport.received[0].count(fake_token) == 1
    _assert_no_token(fake_token, capsys, caplog, client, transport, error)


# AC-4: client names, exactly as on the client list.


def test_ac4_the_list_is_the_client_list():
    """Check the clients against the client list; only nyc has a token."""
    assert set(legistar.CLIENTS) == CLIENT_LIST
    assert [name for name, env in legistar.CLIENTS.items() if env] == ["nyc"]


@pytest.mark.parametrize("name", sorted(CLIENT_LIST))
def test_ac4_listed_names_are_accepted(name):
    """Check that every listed name is accepted."""
    assert legistar.LegistarClient(name, FakeTransport()).client == name


@pytest.mark.parametrize("name", ["houston", "atlantacityga", "raleighnc"])
def test_ac4_known_wrong_names_are_refused(name):
    """Check that the known wrong names raise `RefusedClientError`."""
    with pytest.raises(legistar.RefusedClientError, match=name):
        legistar.LegistarClient(name, FakeTransport())


@pytest.mark.parametrize("name", ["Madison", "NYC", "", "madison ", "raleigh"])
def test_ac4_other_names_are_unknown(name):
    """Check that other names raise `UnknownClientError`, not the refused one."""
    with pytest.raises(legistar.UnknownClientError) as info:
        legistar.LegistarClient(name, FakeTransport())
    assert not isinstance(info.value, legistar.RefusedClientError)


# AC-5: no network.


def test_ac5_a_socket_open_fails():
    """Check that both socket guards block a connection."""
    with pytest.raises(NetworkBlockedError):
        socket.create_connection(("127.0.0.1", 9))
    # Second guard line (r3, N-4): the socket.socket.connect patch holds on its own.
    with socket.socket() as sock:
        with pytest.raises(NetworkBlockedError):
            sock.connect(("127.0.0.1", 9))
    _ATTEMPTS.clear()


def test_ac5_the_real_transport_without_a_stub_cannot_reach_the_network(monkeypatch):
    """Check that the real transport, unstubbed and with no proxy, is blocked."""
    for name in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        monkeypatch.delenv(name, raising=False)
    client = legistar.LegistarClient("madison")
    with pytest.raises(NetworkBlockedError):
        client.matters()
    _ATTEMPTS.clear()


# AC-6: the terms record.


def _terms_rows() -> dict[str, str]:
    rows = {}
    row = re.compile(r"^\| `([a-z]+)` \| [^|]+ \| [^|]+ \| (.+) \|$")
    for line in TERMS_FILE.read_text(encoding="utf-8").splitlines():
        match = row.match(line)
        if match:
            rows[match.group(1)] = match.group(2)
    return rows


def test_ac6_every_client_has_a_terms_row():
    """Check that every client has a terms row in one of the allowed forms."""
    rows = _terms_rows()
    assert set(rows) == CLIENT_LIST
    for terms in rows.values():
        assert terms.startswith("Terms found:") or (
            "No terms found. This is not permission" in terms
        )


def test_ac6_refused_names_are_listed():
    """Check that the terms record lists every refused name."""
    text = TERMS_FILE.read_text(encoding="utf-8")
    for name in legistar.REFUSED_CLIENTS:
        assert f"| `{name}` | yes |" in text


# AC-7 (in part): the fixtures are written text. The privacy scan is a separate data
# check.


# The free-text keys, which could carry a copied record's words. Category labels such
# as MatterTypeName ("Ordinance") and MatterStatusName ("Introduced") are exempt: they
# are short fixed vocabulary, not record text, so they cannot carry a copied record.
FREE_TEXT_KEYS = (
    "MatterBodyName",
    "MatterName",
    "MatterTitle",
    "EventBodyName",
    "EventLocation",
)


def test_ac7_fixtures_are_written_synthetic_text():
    """Check that every free-text fixture value starts with "Synthetic"."""
    for client in CLIENT_LIST:
        for endpoint in ("matters", "events"):
            rows = json.loads(
                (FIXTURES / f"{client}_{endpoint}.json").read_text("utf-8")
            )
            assert rows
            for row in rows:
                for key in FREE_TEXT_KEYS:
                    value = row.get(key)
                    if value is not None:
                        assert value.startswith("Synthetic"), (client, endpoint, key)


# AC-8: the token comes from the environment only.


@pytest.mark.parametrize("value", [None, ""])
def test_ac8_a_missing_token_raises_a_named_error(value, monkeypatch, capsys, caplog):
    """Check that an unset or empty token raises `TokenMissingError`, unsent."""
    caplog.set_level(logging.DEBUG)
    if value is None:
        monkeypatch.delenv(TOKEN_ENV, raising=False)
    else:
        monkeypatch.setenv(TOKEN_ENV, value)
    transport = FakeTransport()
    client = legistar.LegistarClient("nyc", transport)
    with pytest.raises(legistar.TokenMissingError) as info:
        client.matters()
    assert TOKEN_ENV in str(info.value)
    assert "token missing" in str(info.value)
    assert transport.received == []


def test_ac8_no_source_or_config_file_holds_a_token_value():
    """Check that no source, terms or fixture file holds a token value."""
    token_value = re.compile(r"token=[^\s<'\"{]")
    files = [SOURCE_FILE, TERMS_FILE, *sorted(FIXTURES.iterdir())]
    for path in files:
        assert not token_value.search(path.read_text(encoding="utf-8")), path


# AC-11: the real transport on its error paths, with its connection layer stubbed.


@pytest.mark.parametrize(
    "failure, kind, status",
    [
        ("connection", "connection", None),
        ("connect_timeout", "timeout", None),
        ("read_timeout", "timeout", None),
        ("http_403", "http_error", 403),
        ("incomplete_read", "read_error", None),
    ],
)
def test_ac11_real_transport_error_paths(
    failure, kind, status, fake_token, capsys, caplog
):
    """Check the real transport's error paths, with its connection layer stubbed."""
    caplog.set_level(logging.DEBUG)
    for name in (
        "http.client",
        "urllib",
        "urllib.request",
        "urllib3",
        "urllib3.connectionpool",
    ):
        caplog.set_level(logging.DEBUG, logger=name)
    stub = StubConnectionHandler(failure)
    opener = urllib.request.OpenerDirector()
    opener.add_handler(stub)
    transport = legistar.UrllibTransport(timeout=1.0, opener=opener)
    client = legistar.LegistarClient("nyc", transport)
    with pytest.raises(legistar.FetchError) as info:
        client.matters()
    error = info.value
    assert (error.kind, error.status) == (kind, status)
    assert error.__cause__ is None
    assert error.__suppress_context__ is True
    assert len(stub.urls) == 1
    assert stub.urls[0].count(fake_token) == 1  # guard on the test itself
    _assert_no_token(fake_token, capsys, caplog, error, transport, client)


def test_ac11_the_default_opener_pins_http_client_debug_output_off(monkeypatch):
    """Check that the default opener's HTTP handlers keep debug output off."""
    monkeypatch.setattr(http.client.HTTPConnection, "debuglevel", 1)
    opener = legistar._default_opener()
    handlers = [
        h for h in opener.handlers if isinstance(h, urllib.request.AbstractHTTPHandler)
    ]
    assert handlers
    assert all(h._debuglevel == 0 for h in handlers)


# AC-12 (a): standard library only.


def _non_stdlib_imports(source: str) -> list[str]:
    """Return every import whose top-level module is not in sys.stdlib_module_names.

    A relative import (level > 0) is always listed: legistar.py has no package
    siblings.
    """
    bad = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                bad.append("." * node.level + (node.module or ""))
                continue
            names = [node.module]
        else:
            continue
        bad += [
            name for name in names if name.split(".")[0] not in sys.stdlib_module_names
        ]
    return bad


def test_ac12_legistar_imports_only_the_standard_library():
    """Check that legistar.py imports only the standard library."""
    assert _non_stdlib_imports(SOURCE_FILE.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "source, expected",
    [("import requests\n", ["requests"]), ("from . import helpers\n", ["."])],
)
def test_ac12_the_import_check_catches_known_bad_cases(source, expected):
    """Check that the import check catches a third-party and a relative import."""
    assert _non_stdlib_imports(source) == expected


# AC-13: the fixtures manifest (LF-normalized sha256, every file but itself).

MANIFEST = FIXTURES / "MANIFEST.md"
PROVENANCE = "synthetic fixture, written for this test suite"
LICENCE = "the repository's"
EVENT_NOTE = "field names invented (pending W3-04)"


def _manifest_rows() -> dict[str, list[str]]:
    rows = {}
    row = re.compile(r"^\| `([^`]+)` \| ([0-9a-f]{64}) \| (.+) \|$")
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        match = row.match(line)
        if match:
            rows[match.group(1)] = [
                match.group(2),
                *[c.strip() for c in match.group(3).split("|")],
            ]
    return rows


def test_ac13_manifest_lists_every_other_file_once():
    """Check that the manifest lists every other fixture file once."""
    rows = _manifest_rows()
    files = {p.name for p in FIXTURES.iterdir() if p.is_file()} - {"MANIFEST.md"}
    assert set(rows) == files
    assert "MANIFEST.md" not in rows
    assert "LF-normalized" in MANIFEST.read_text(encoding="utf-8")


def test_ac13_manifest_hashes_are_of_lf_normalized_bytes():
    """Check each manifest hash against the file's LF-normalized bytes."""
    for name, (digest, *_) in _manifest_rows().items():
        data = (FIXTURES / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(data).hexdigest() == digest, name


def test_ac13_manifest_provenance_and_licence():
    """Check each manifest row's provenance, licence and event note."""
    for name, (_, provenance, licence, note) in _manifest_rows().items():
        assert provenance == PROVENANCE, name
        assert licence == LICENCE, name
        if name.endswith("_events.json"):
            assert note == EVENT_NOTE, name


# AC-14: matter fields.

DROPPED = ("MatterText", "MatterEXText", "MatterRequester", "MatterNotes")


class InlineTransport(legistar.Transport):
    """Returns a body built in the test (r3, F-3).

    So no fixture file holds a dropped field.
    """

    def __init__(self, rows) -> None:
        """Keep `rows` as the JSON body to return."""
        super().__init__(timeout=1.0)
        self.body = json.dumps(rows).encode("utf-8")

    def _open(self, sent_url: str, timeout: float) -> bytes:
        return self.body


def test_ac14_matter_fixtures_use_only_the_nine_names():
    """Check that the matter fixtures use only the nine field names."""
    for client in CLIENT_LIST:
        rows = json.loads((FIXTURES / f"{client}_matters.json").read_text("utf-8"))
        for row in rows:
            assert set(row) <= set(legistar.MATTER_FIELDS), client


def test_ac14_the_four_dropped_fields_never_come_out():
    """Check that the four dropped fields never reach a returned row."""
    row = {name: f"invented {name}" for name in legistar.MATTER_FIELDS}
    row.update({name: f"invented {name} text" for name in DROPPED})
    (result,) = legistar.LegistarClient("madison", InlineTransport([row])).matters()
    assert tuple(result) == legistar.MATTER_FIELDS
    assert not set(DROPPED) & set(result)


def test_ac14_events_are_returned_unfiltered():
    """Check that event rows are returned as they come."""
    # The event field list is W3-04's (no event fields are named yet), so W3-03
    # returns event rows as they come.
    row = {"EventId": 1, "EventInventedField": "invented value"}
    assert legistar.LegistarClient("madison", InlineTransport([row])).events() == [row]
