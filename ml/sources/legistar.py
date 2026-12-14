"""Legistar Web API client: build `matters` and `events` requests, read one page.

Draft for `ml/sources/legistar.py` (T-025, W3-03 with W3-27). Standard library only,
so the `ml/` project gains no dependency.

Token rules (T-025 T-1 to T-4):

- A token is read only from the runtime environment, from the variable named in
  `CLIENTS`. No file, argument default or config value holds one.
- The client builds a token-free `Request`. The token is added only to the URL the
  transport sends, as its last step before sending.
- Every URL that is shown, logged or raised is built from the token-free `Request`,
  and so is every repr. Errors are raised `from None`, with a message built from the
  token-free URL, the status code and the caught exception's class name only, never
  from the caught exception's text or URL.
- The HTTP library's own output: `urllib.request` has no `logging` logger.
  `http.client` prints the request line to stdout when its debug level is above 0,
  so this module builds its HTTP handlers with `debuglevel=0`, whatever
  `http.client.HTTPConnection.debuglevel` is set to.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

BASE_URL = "https://webapi.legistar.com/v1"

# The 10 Legistar clients, names exactly as written.
# Value: the name of the environment variable that holds the client's token, or None.
CLIENTS: dict[str, str | None] = {
    "madison": None,
    "seattle": None,
    "atlantaga": None,
    "charlottenc": None,
    "wake": None,
    "austintexas": None,
    "harriscountytx": None,
    "houstonisd": None,
    "miamidade": None,
    "nyc": "LEGISTAR_TOKEN_NYC",
}

# Wrong names that get an Akamai "Access Denied", not an API error.
REFUSED_CLIENTS: frozenset[str] = frozenset({"houston", "atlantacityga", "raleighnc"})

# Endpoint -> the field its newest-first order uses.
ENDPOINTS: dict[str, str] = {
    "matters": "MatterLastModifiedUtc",
    "events": "EventDate",
}

# The matter fields kept. MatterText, MatterEXText, MatterRequester and MatterNotes
# are never kept.
MATTER_FIELDS: tuple[str, ...] = (
    "MatterId",
    "MatterGuid",
    "MatterIntroDate",
    "MatterBodyName",
    "MatterTypeName",
    "MatterStatusName",
    "MatterName",
    "MatterTitle",
    "MatterLastModifiedUtc",
)

# "queries replies are limited to 1000 responses" (LEGISTAR_SOURCE_TERMS.md:67)
MAX_TOP = 1000

_log = logging.getLogger("civicwindow.sources.legistar")


class LegistarError(Exception):
    """The base error of this module. Its text never holds a token."""


class UnknownClientError(LegistarError):
    """The client name is not on the client list."""


class RefusedClientError(UnknownClientError):
    """The client name is a known wrong name (houston, atlantacityga, raleighnc)."""


class TokenMissingError(LegistarError):
    """The client needs a token and its environment variable is unset or empty."""


class FetchError(LegistarError):
    """A request failed.

    `kind` is one of http_error, timeout, connection, read_error, bad_json.
    """

    def __init__(
        self,
        kind: str,
        url: str,
        status: int | None,
        cause_class: str | None,
    ) -> None:
        """Keep the failure fields and build the message from the token-free URL."""
        self.kind = kind
        self.url = url
        self.status = status
        self.cause_class = cause_class
        parts = [kind]
        if status is not None:
            parts.append(str(status))
        if cause_class is not None:
            parts.append(f"({cause_class})")
        super().__init__(f"{' '.join(parts)} for {url}")

    def __repr__(self) -> str:
        """Return a repr built from the token-free URL."""
        return (
            f"FetchError(kind={self.kind!r}, url={self.url!r}, "
            f"status={self.status!r}, cause_class={self.cause_class!r})"
        )


@dataclass(frozen=True)
class Request:
    """A token-free request. `url` is the only URL form this module ever shows."""

    client: str
    endpoint: str
    top: int
    skip: int
    token_env: str | None

    @property
    def url(self) -> str:
        """Return the token-free URL."""
        query: list[tuple[str, str]] = [("$top", str(self.top))]
        if self.skip:
            query.append(("$skip", str(self.skip)))
        query.append(("$orderby", f"{ENDPOINTS[self.endpoint]} desc"))
        encoded = urllib.parse.urlencode(query, quote_via=urllib.parse.quote, safe="$")
        return f"{BASE_URL}/{self.client}/{self.endpoint}?{encoded}"


def check_client(client: str) -> str | None:
    """Return the client's token variable name (or None).

    Refuse names not on the list.
    """
    if client in REFUSED_CLIENTS:
        raise RefusedClientError(
            f"refused client name: {client!r} is a known wrong name"
        )
    if client not in CLIENTS:
        raise UnknownClientError(f"unknown client name: {client!r}")
    return CLIENTS[client]


class Transport:
    """Sends a `Request` and returns the body. Subclasses fill in `_open` only."""

    def __init__(self, timeout: float = 30.0) -> None:
        """Set the timeout, in seconds, used for every request."""
        self.timeout = timeout

    def _open(self, sent_url: str, timeout: float) -> bytes:
        raise NotImplementedError

    def send(self, request: Request) -> bytes:
        """Send `request`, with the token added last, and return the body."""
        token = _read_token(request)
        _log.debug("GET %s", request.url)
        # The token is added here, as the last step, and only to the URL that is sent.
        sent_url = request.url
        if token is not None:
            sent_url += "&" + urllib.parse.urlencode({"token": token})
        try:
            return self._open(sent_url, self.timeout)
        except urllib.error.HTTPError as exc:
            status, cause = exc.code, type(exc).__name__
            exc.close()
            kind = "http_error"
        except urllib.error.URLError as exc:
            reason = exc.reason
            kind = "timeout" if isinstance(reason, TimeoutError) else "connection"
            status, cause = None, type(exc).__name__
        except TimeoutError as exc:
            kind, status, cause = "timeout", None, type(exc).__name__
        except http.client.HTTPException as exc:
            # For example IncompleteRead, raised when the response body is read.
            kind, status, cause = "read_error", None, type(exc).__name__
        except OSError as exc:
            kind, status, cause = "connection", None, type(exc).__name__
        _log.debug("GET %s failed: %s", request.url, kind)
        # Raised outside the except blocks and with "from None": no __cause__, no
        # __context__, so the library's exception (which holds the sent URL) is not
        # printed.
        raise FetchError(kind, request.url, status, cause) from None


class UrllibTransport(Transport):
    """The real transport, on `urllib.request`. `opener` is its connection layer."""

    def __init__(
        self, timeout: float = 30.0, opener: urllib.request.OpenerDirector | None = None
    ) -> None:
        """Use `opener` as the connection layer, or the default opener if None."""
        super().__init__(timeout)
        self.opener = opener if opener is not None else _default_opener()

    def _open(self, sent_url: str, timeout: float) -> bytes:
        with self.opener.open(sent_url, timeout=timeout) as response:
            return response.read()

    def __repr__(self) -> str:
        """Return a repr that holds the timeout only."""
        return f"UrllibTransport(timeout={self.timeout!r})"


def _default_opener() -> urllib.request.OpenerDirector:
    # debuglevel=0 pins http.client's request-line print off (see the module docstring).
    return urllib.request.build_opener(
        urllib.request.HTTPHandler(debuglevel=0),
        urllib.request.HTTPSHandler(debuglevel=0),
    )


def _read_token(request: Request) -> str | None:
    if request.token_env is None:
        return None
    token = os.environ.get(request.token_env, "")
    if not token:
        raise TokenMissingError(
            f"token missing: environment variable {request.token_env} is unset or "
            f"empty for client {request.client!r}"
        )
    return token


class LegistarClient:
    """Builds requests for one client and reads one page of `matters` or `events`."""

    def __init__(self, client: str, transport: Transport | None = None) -> None:
        """Check the client name; the transport defaults to `UrllibTransport`."""
        self.token_env = check_client(client)
        self.client = client
        self.transport = transport if transport is not None else UrllibTransport()

    def __repr__(self) -> str:
        """Return a repr that names the token variable, never its value."""
        return f"LegistarClient(client={self.client!r}, token_env={self.token_env!r})"

    def request(self, endpoint: str, top: int = 10, skip: int = 0) -> Request:
        """Return a token-free `Request` for one page of `endpoint`."""
        if endpoint not in ENDPOINTS:
            raise LegistarError(f"unknown endpoint: {endpoint!r}")
        if not 1 <= top <= MAX_TOP:
            raise LegistarError(f"top must be 1 to {MAX_TOP}, got {top}")
        if skip < 0:
            raise LegistarError(f"skip must be 0 or more, got {skip}")
        return Request(self.client, endpoint, top, skip, self.token_env)

    def fetch(self, request: Request) -> list[dict[str, Any]]:
        """Send `request` and return the rows; matter rows keep `MATTER_FIELDS`."""
        body = self.transport.send(request)
        try:
            data = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            data = None
        if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
            _log.debug("GET %s failed: bad_json", request.url)
            raise FetchError("bad_json", request.url, None, None) from None
        if request.endpoint == "matters":
            return [{key: row.get(key) for key in MATTER_FIELDS} for row in data]
        return data

    def matters(self, top: int = 10, skip: int = 0) -> list[dict[str, Any]]:
        """Return one page of matters, newest first."""
        return self.fetch(self.request("matters", top, skip))

    def events(self, top: int = 10, skip: int = 0) -> list[dict[str, Any]]:
        """Return one page of events, newest first."""
        return self.fetch(self.request("events", top, skip))
