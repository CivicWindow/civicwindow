"""Validate the Legistar Web API source for two municipalities (ticket L323).

This is a validation script, not the runtime connector. It probes ten
candidate clients without a token, saves the source pages, retrieves the same
matters twice for the first two clients that answer, checks one stored link per
city and shows that a timeout is handled. It sends no token, reads no
environment variable, key or settings file, and uses only the standard library.

With ``--client <id>`` added twice (ticket L361), it probes only those two
candidates, in the order given, and both must answer.

With ``--recent`` (ticket L361), it asks each client but nyc for its ten newest
matters and events and its persons list, as JSON, and keeps only the listed
fields of each record, under ``docs/data/L361_recent/<stamp>/``. A client
that fails is skipped and named in the report. ``--top N`` (1 to 100, only
with ``--recent``) asks for the N newest instead of ten.

Nothing happens on import. A live run makes network requests and is started by
a person::

    python -I -B connectors/validate_legistar.py --pages-dir <folder>
    python -I -B connectors/validate_legistar.py --recent
    python -I -B connectors/validate_legistar.py --recent --top 40

The pages folder must be outside the repository.
"""

import argparse
import hashlib
import http.client
import json
import os
import platform
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

# Addresses, candidates and their order come from the ticket. They are
# unverified until a saved page or an observed response shows them.
API_ROOT = "https://webapi.legistar.com/v1"
HELP_URL = "https://webapi.legistar.com/Help"
# The API's usage-notes page, saved when the Help page has no terms link.
EXAMPLES_URL = "https://webapi.legistar.com/Home/Examples"
# Recorded in that case, with the read that found no terms of use. Both are a
# default for the output, about the API's Help page and L323's read. They are
# not a finding about any city's own terms.
TERMS_STATUS_NONE = "no terms of use found"
TERMS_EVIDENCE = (
    "PM planner read read_legistar_terms.md sha256 "
    "d5cb08eeedfe38593a5fc1f06bc8156ae28a06ea65f6e6c994ac7bda5597c811"
)
PROBE_RESOURCE = "bodies"
# Ticket L361: the owner's browser check of 2026-12-10 (BL-PRJ-021) found
# Atlanta's client name is "atlantaga"; "atlantacityga" and "raleighnc" got an
# edge "Access Denied". Raleigh is not on Legistar, so its county's client,
# "wake", takes Raleigh's place (owner's browser check of 2026-12-10).
# The last three are the owner-verified clients for Houston and Miami (owner's
# verification of 2026-12-10). Washington, DC is not on Legistar.
CANDIDATES = (
    ("madison", "Madison"),
    ("seattle", "Seattle"),
    ("atlantaga", "Atlanta"),
    ("charlottenc", "Charlotte"),
    ("wake", "Raleigh (Wake County)"),
    ("austintexas", "Austin"),
    ("nyc", "New York City"),
    ("harriscountytx", "Harris County, TX"),
    ("houstonisd", "Houston ISD"),
    ("miamidade", "Miami-Dade County"),
)

# Assumed values. None has a cited source. The run checks them and fails
# closed: it never falls back to another guess.
MATTERS_RESOURCE = "matters"  # unverified (A-1)
ID_FIELD = "MatterId"  # unverified (A-1): the stable matter ID, a positive integer
FILTER_PARAMETER = "$filter"  # unverified (A-1)
ORDER_PARAMETER = "$orderby"  # unverified (A-1)
TOP_PARAMETER = "$top"  # unverified (A-1)
SKIP_PARAMETER = "$skip"  # unverified (A-1)
SELECTION_FILTER = "MatterId gt 0"  # unverified (A-1)
SELECTION_ORDER = "MatterId asc"  # unverified (A-1)
# Response shape, unverified (A-1): a list request returns a JSON list of
# objects; a single record request returns one JSON object.
LINK_TEMPLATE = "{root}/{client}/matters/{source_id}"  # unverified (A-1)
LINK_KIND = "API record address"  # unverified (A-1)
SITE_TEMPLATE = "https://{client}.legistar.com/"  # unverified (A-2)
TERMS_LINK_WORD = "term"  # unverified: how the Help page's terms link is found

# The selection rule takes the lowest IDs above a fixed bound. It stays the same
# when new matters appear only if new matters get higher IDs (unverified).
SELECTION_RULE = (
    "filter 'MatterId gt 0', order 'MatterId asc', first N records by paging"
)

MATTER_COUNT = 50
CITY_COUNT = 2
TIMEOUT_SECONDS = 30.0
FAILURE_TIMEOUT_SECONDS = 0.001
PAUSE_SECONDS = 1.0
MAX_RETRIES = 2
MAX_BODY_BYTES = 20_000_000
USER_AGENT = "legistar-source-validation-script/1.0"
RUN_NAMES = ("run1", "run2")


class FetchError(Exception):
    """A request or a response check that failed, named by its failure class."""

    def __init__(self, failure_class, status=None, error_type=None, reason_type=None):
        """Keep the failure class and the HTTP status, if there was one.

        ``error_type`` and ``reason_type`` are the type names of the network
        error and of its reason, when the transport saw one. Only type names
        are kept, never an error's text.
        """
        super().__init__(failure_class)
        self.failure_class = failure_class
        self.status = status
        self.error_type = error_type
        self.reason_type = reason_type


class StopRunError(Exception):
    """End the run early. The failure is already in the report."""


@dataclass(frozen=True)
class Response:
    """One HTTP response."""

    status: int
    final_url: str
    body: bytes


def utc_now():
    """Return the current time in UTC."""
    return datetime.now(timezone.utc)


def iso_time(moment):
    """Format a UTC time as ISO 8601."""
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def is_https(url):
    """Tell whether an address uses HTTPS."""
    return urllib.parse.urlsplit(url).scheme.lower() == "https"


def http_failure_class(status):
    """Name the failure class of an HTTP status other than 200."""
    return f"http_{status}"


class HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only to HTTPS, after the usual pause."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Refuse a redirect that leaves HTTPS."""
        if not is_https(newurl):
            raise FetchError("not_https", code)
        time.sleep(PAUSE_SECONDS)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def build_request(url, accept="*/*"):
    """Build a GET request that carries no credential."""
    headers = {"User-Agent": USER_AGENT, "Accept": accept}
    return urllib.request.Request(url, headers=headers, method="GET")


def build_opener():
    """Build an opener that ignores proxy settings from the environment."""
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}), HttpsOnlyRedirect()
    )


def type_name(value):
    """Return the type name of an object, never its text."""
    return type(value).__name__


def urllib_transport(url, timeout, accept="*/*"):
    """Request an address over the network and return its response."""
    if not is_https(url):
        raise FetchError("not_https")
    try:
        request = build_request(url, accept)
        with build_opener().open(request, timeout=timeout) as reply:
            body = reply.read(MAX_BODY_BYTES + 1)
            unread = getattr(reply, "length", None)
            status = reply.status
            final_url = reply.geturl()
    except urllib.error.HTTPError as error:
        raise FetchError(
            http_failure_class(error.code), error.code, type_name(error)
        ) from None
    except urllib.error.URLError as error:
        timed_out = isinstance(error.reason, TimeoutError)
        raise FetchError(
            "timeout" if timed_out else "network_error",
            error_type=type_name(error),
            reason_type=type_name(error.reason),
        ) from None
    except TimeoutError as error:
        raise FetchError("timeout", error_type=type_name(error)) from None
    except (OSError, http.client.HTTPException) as error:
        raise FetchError("network_error", error_type=type_name(error)) from None
    if len(body) > MAX_BODY_BYTES:
        raise FetchError("response_too_large", status)
    if unread:
        raise FetchError("incomplete_response", status)
    return Response(status, final_url, body)


def is_retryable(error):
    """Tell whether a failed request may be tried again."""
    if error.failure_class in ("timeout", "network_error", "incomplete_response"):
        return True
    status = error.status
    return status is not None and (status == 429 or status >= 500)


class Fetcher:
    """Send requests one at a time, with a pause and a bounded retry."""

    def __init__(self, transport, sleep, clock):
        """Take the transport, the sleep function and the clock.

        ``last_sent_at`` is the clock's reading just before the first attempt
        of the latest request, after that attempt's pause. A retry leaves it.
        """
        self._transport = transport
        self._sleep = sleep
        self._clock = clock
        self._started = False
        self.last_sent_at = None

    def fetch(self, url, timeout=TIMEOUT_SECONDS, retries=MAX_RETRIES):
        """Return a status 200 response or raise FetchError."""
        attempt = 0
        self.last_sent_at = None
        while True:
            if self._started:
                self._sleep(PAUSE_SECONDS)
            self._started = True
            if attempt == 0:
                self.last_sent_at = self._clock()
            try:
                response = self._transport(url, timeout)
                if response.status != 200:
                    raise FetchError(
                        http_failure_class(response.status), response.status
                    )
                return response
            except FetchError as error:
                if attempt >= retries or not is_retryable(error):
                    raise
                attempt += 1


def parse_json(body):
    """Parse a response body as UTF-8 JSON."""
    try:
        return json.loads(body.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise FetchError("bad_data", 200) from None


def read_matter_id(record):
    """Return the stable ID of one matter record as text."""
    if not isinstance(record, dict):
        raise FetchError("unexpected_shape", 200)
    if ID_FIELD not in record:
        raise FetchError("missing_field", 200)
    value = record[ID_FIELD]
    if type(value) is not int or value <= 0:
        raise FetchError("unexpected_shape", 200)
    return str(value)


def probe_url(client):
    """Form the no-token probe address of one candidate."""
    return f"{API_ROOT}/{client}/{PROBE_RESOURCE}?$top=1"


def selection_url(client, top, skip):
    """Form the address of one page of the selected matters."""
    query = urllib.parse.urlencode(
        [
            (FILTER_PARAMETER, SELECTION_FILTER),
            (ORDER_PARAMETER, SELECTION_ORDER),
            (TOP_PARAMETER, str(top)),
            (SKIP_PARAMETER, str(skip)),
        ],
        safe="$",
        quote_via=urllib.parse.quote,
    )
    return f"{API_ROOT}/{client}/{MATTERS_RESOURCE}?{query}"


def client_problem(clients):
    """Say why the named clients are unusable, or return None."""
    known = [client for client, _ in CANDIDATES]
    if len(clients) != CITY_COUNT:
        return "give --client exactly twice, or not at all"
    if any(client not in known for client in clients):
        return "each --client must be one of: " + ", ".join(known)
    if len(set(clients)) != len(clients):
        return "the two --client values must differ"
    return None


def named_candidates(clients):
    """Return the candidates for the named clients, in the order given."""
    names = dict(CANDIDATES)
    return tuple((client, names[client]) for client in clients)


def probe_candidates(fetcher, candidates=CANDIDATES):
    """Probe each candidate in order and return one entry for each."""
    entries = []
    for order, (client, municipality) in enumerate(candidates, 1):
        url = probe_url(client)
        entry = {
            "order": order,
            "client": client,
            "municipality": municipality,
            "url": url,
            "time": None,
            "status": None,
            "record_count": None,
            "failure_class": None,
            "qualifies": False,
        }
        try:
            response = fetcher.fetch(url)
            entry["status"] = response.status
            records = parse_json(response.body)
            if not isinstance(records, list):
                raise FetchError("unexpected_shape", 200)
            entry["record_count"] = len(records)
            if not records:
                raise FetchError("empty_list", 200)
            if not isinstance(records[0], dict):
                raise FetchError("unexpected_shape", 200)
            entry["qualifies"] = True
        except FetchError as error:
            entry["status"] = error.status or entry["status"]
            entry["failure_class"] = error.failure_class
        if fetcher.last_sent_at is not None:
            entry["time"] = iso_time(fetcher.last_sent_at)
        entries.append(entry)
    return entries


def choose_cities(entries):
    """Return the first two qualifying candidates, in probe order."""
    return [entry for entry in entries if entry["qualifies"]][:CITY_COUNT]


def retrieve_matters(fetcher, client, municipality, clock, count=MATTER_COUNT):
    """Retrieve the selected matters of one city.

    Return the records, the requests made and the failure class, which is None
    only when exactly ``count`` records passed every check.
    """
    records = []
    requests = []
    last_id = 0
    seen = set()
    try:
        while len(records) < count:
            wanted = count - len(records)
            url = selection_url(client, wanted, len(records))
            request = {"url": url, "time": None}
            requests.append(request)
            try:
                response = fetcher.fetch(url)
            finally:
                if fetcher.last_sent_at is not None:
                    request["time"] = iso_time(fetcher.last_sent_at)
            page = parse_json(response.body)
            retrieved_at = iso_time(clock())
            if not isinstance(page, list) or len(page) > wanted:
                raise FetchError("unexpected_shape", 200)
            if not page:
                raise FetchError("fewer_than_50", 200)
            for item in page:
                source_id = read_matter_id(item)
                if source_id in seen:
                    raise FetchError("duplicate_ids", 200)
                if int(source_id) <= last_id:
                    raise FetchError("order_violation", 200)
                seen.add(source_id)
                last_id = int(source_id)
                link = LINK_TEMPLATE.format(
                    root=API_ROOT, client=client, source_id=source_id
                )
                records.append(
                    {
                        "municipality": municipality,
                        "source_id": source_id,
                        "source_link": link,
                        "retrieved_at": retrieved_at,
                    }
                )
    except FetchError as error:
        return records, requests, error.failure_class
    return records, requests, None


def check_link(fetcher, record):
    """Return None if a stored link leads to the same matter, else why not."""
    try:
        body = fetcher.fetch(record["source_link"]).body
        if read_matter_id(parse_json(body)) != record["source_id"]:
            return "link_mismatch"
    except FetchError as error:
        return error.failure_class
    return None


class LinkCollector(HTMLParser):
    """Collect each link of a page with its text."""

    def __init__(self):
        """Start with no links."""
        super().__init__()
        self.links = []
        self._href = None
        self._text = []

    def handle_starttag(self, tag, attrs):
        """Open a link."""
        if tag == "a":
            self._finish()
            self._href = dict(attrs).get("href")

    def handle_data(self, data):
        """Keep the text inside an open link."""
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        """Close a link."""
        if tag == "a":
            self._finish()

    def close(self):
        """Keep a link the page left open."""
        super().close()
        self._finish()

    def _finish(self):
        if self._href is not None:
            self.links.append((self._href, "".join(self._text)))
        self._href = None
        self._text = []


def find_terms_links(body, base_url):
    """Return the distinct addresses of a page's links that mention terms."""
    collector = LinkCollector()
    collector.feed(body.decode("utf-8", errors="replace"))
    collector.close()
    found = set()
    for href, text in collector.links:
        if TERMS_LINK_WORD not in f"{href} {text}".lower():
            continue
        address = urllib.parse.urljoin(base_url, href.strip())
        address = urllib.parse.urldefrag(address).url
        if urllib.parse.urlsplit(address).scheme in ("http", "https"):
            found.add(address)
    return sorted(found)


def write_bytes_new(path, data):
    """Write a new file, creating its folder."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "xb") as handle:
        handle.write(data)


def write_json(path, value):
    """Write a JSON file in UTF-8 with LF line ends."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, indent=2) + "\n"
    path.write_bytes(text.encode("utf-8"))


def sha256_hex(data):
    """Return the sha256 of some bytes."""
    return hashlib.sha256(data).hexdigest()


def is_inside(path, folder):
    """Tell whether a path is a folder or lies below it."""
    child = Path(os.path.normcase(path.resolve()))
    parent = Path(os.path.normcase(folder.resolve()))
    return child == parent or parent in child.parents


class Run:
    """One validation run and the files it writes."""

    def __init__(
        self, pages_dir, clone_root, stamp, transport, sleep, clock, candidates
    ):
        """Set the folders of this run and an empty report."""
        data_folder = clone_root / "docs" / "data"
        self.clone_root = clone_root
        self.run_dir = data_folder / "L323_run" / stamp
        self.sources_dir = data_folder / "L323_sources" / stamp
        self.pages_dir = pages_dir
        self.pages_folder = pages_dir / stamp / "pages"
        self.stamp = stamp
        self.clock = clock
        self.candidates = candidates
        self.fetcher = Fetcher(transport, sleep, clock)
        self.sources = []
        self.report = {
            "script_sha256": sha256_hex(Path(__file__).read_bytes()),
            "python_version": platform.python_version(),
            "stamp": stamp,
            "started_at": iso_time(clock()),
            "ended_at": None,
            "outcome": "failure",
            "selection_rule": SELECTION_RULE,
            "link_kind": LINK_KIND,
            "chosen_cities": [],
            "steps": {
                "pages_dir": "not_run",
                "probe": "not_run",
                "pages": "not_run",
                "retrieval": "not_run",
                "failure_case": "not_run",
            },
            "terms_links_found": None,
            "cities": {},
            "failures": [],
        }

    def fail(self, step, city, failure_class):
        """Record one failure and say it plainly."""
        self.report["failures"].append(
            {"step": step, "city": city, "failure_class": failure_class}
        )
        print(
            f"FAILED step={step} city={city or '-'} class={failure_class}",
            file=sys.stderr,
        )

    def stop(self, step, city, failure_class):
        """Record a failure that ends the run."""
        self.report["steps"][step] = "failure"
        self.fail(step, city, failure_class)
        raise StopRunError

    def execute(self):
        """Do the steps in order."""
        self.check_pages_dir()
        cities = self.probe()
        self.save_pages(cities)
        self.retrieve(cities)
        self.failure_case(cities[0]["client"])

    def check_pages_dir(self):
        """Refuse a pages folder inside the repository or already used."""
        if is_inside(self.pages_dir, self.clone_root) or is_inside(
            self.pages_folder, self.clone_root
        ):
            self.stop("pages_dir", None, "pages_dir_inside_clone")
        if (self.pages_dir / self.stamp).exists():
            self.stop("pages_dir", None, "stamp_folder_exists")
        self.report["steps"]["pages_dir"] = "success"

    def probe(self):
        """Probe the candidates and choose the two cities."""
        entries = probe_candidates(self.fetcher, self.candidates)
        write_json(self.run_dir / "probe.json", entries)
        cities = choose_cities(entries)
        self.report["chosen_cities"] = [city["client"] for city in cities]
        if len(cities) < CITY_COUNT:
            self.stop("probe", None, "fewer_than_two_qualify")
        self.report["steps"]["probe"] = "success"
        return cities

    def save_page(self, url, name, city):
        """Save one source page byte for byte, or record why it was not."""
        try:
            response = self.fetcher.fetch(url)
            if not response.body:
                raise FetchError("empty_page", response.status)
        except FetchError as error:
            self.fail(f"page:{name}", city, error.failure_class)
            return None
        fetched_at = iso_time(self.fetcher.last_sent_at)
        file_name = f"{name}.page"
        write_bytes_new(self.pages_folder / file_name, response.body)
        self.sources.append(
            {
                "requested_url": url,
                "final_url": response.final_url,
                "fetched_at": fetched_at,
                "http_status": response.status,
                "bytes": len(response.body),
                "sha256": sha256_hex(response.body),
                "file_name": file_name,
            }
        )
        write_json(self.sources_dir / "sources.json", self.sources)
        return response

    def save_pages(self, cities):
        """Save the Help, terms or usage-notes, and city pages.

        With no terms link, record that and save the usage-notes page instead.
        The recorded status and evidence say nothing about a city's own terms.
        Stop if a page is missing or more than one terms link is found.
        """
        before = len(self.report["failures"])
        help_page = self.save_page(HELP_URL, "help", None)
        if help_page is not None:
            links = find_terms_links(help_page.body, help_page.final_url)
            self.report["terms_links_found"] = links
            if not links:
                self.report["terms_status"] = TERMS_STATUS_NONE
                self.report["terms_evidence"] = TERMS_EVIDENCE
                self.save_page(EXAMPLES_URL, "examples", None)
            elif len(links) == 1:
                self.save_page(links[0], "terms", None)
            else:
                self.fail("page:terms", None, "terms_link_not_unique")
        for city in cities:
            client = city["client"]
            url = SITE_TEMPLATE.format(client=client)
            self.save_page(url, f"site_{client}", client)
        if len(self.report["failures"]) > before:
            self.report["steps"]["pages"] = "failure"
            raise StopRunError
        self.report["steps"]["pages"] = "success"

    def retrieve_once(self, city, name):
        """Do one retrieval, write its files and return its records."""
        client = city["client"]
        folder = self.run_dir / client / name
        records, requests, failure = retrieve_matters(
            self.fetcher, client, city["municipality"], self.clock
        )
        summary = {
            "client": client,
            "run": name,
            "requests": requests,
            "outcome": "failure" if failure else "success",
            "failure_class": failure,
            "record_count": len(records),
            "unique_id_count": len({record["source_id"] for record in records}),
            "matters_sha256": None,
            "ids_sha256": None,
        }
        if not failure:
            lines = "".join(json.dumps(record) + "\n" for record in records)
            matters = lines.encode("utf-8")
            ordered = sorted((r["source_id"] for r in records), key=int)
            ids = "".join(f"{source_id}\n" for source_id in ordered).encode()
            write_bytes_new(folder / "matters.jsonl", matters)
            write_bytes_new(folder / "ids.txt", ids)
            summary["matters_sha256"] = sha256_hex(matters)
            summary["ids_sha256"] = sha256_hex(ids)
        write_json(folder / "run_summary.json", summary)
        self.report["cities"][client][name] = summary["outcome"]
        if failure:
            self.stop("retrieval", client, failure)
        return records

    def retrieve(self, cities):
        """Retrieve each city twice, compare the IDs and check one link."""
        before = len(self.report["failures"])
        for city in cities:
            client = city["client"]
            self.report["cities"][client] = {
                "run1": "not_run",
                "run2": "not_run",
                "id_sets_equal": None,
                "differing_id_count": None,
                "differing_ids": None,
                "link_check": None,
            }
            first, second = (self.retrieve_once(city, name) for name in RUN_NAMES)
            first_ids = {record["source_id"] for record in first}
            second_ids = {record["source_id"] for record in second}
            differing = sorted(first_ids ^ second_ids, key=int)
            result = self.report["cities"][client]
            result["id_sets_equal"] = not differing
            result["differing_id_count"] = len(differing)
            result["differing_ids"] = differing
            if differing:
                self.fail("compare", client, "id_sets_differ")
            checked = first[0]
            failure = check_link(self.fetcher, checked)
            result["link_check"] = {
                "source_id": checked["source_id"],
                "result": failure or "same_matter",
            }
            if failure:
                self.fail("link_check", client, failure)
        failed = len(self.report["failures"]) > before
        self.report["steps"]["retrieval"] = "failure" if failed else "success"

    def failure_case(self, client):
        """Make one live request that should time out, with no retry."""
        url = selection_url(client, MATTER_COUNT, 0)
        summary = {
            "client": client,
            "requests": [{"url": url, "time": None}],
            "timeout_seconds": FAILURE_TIMEOUT_SECONDS,
            "outcome": "not_shown",
            "failure_class": None,
            "error_type": None,
            "reason_type": None,
        }
        try:
            self.fetcher.fetch(url, timeout=FAILURE_TIMEOUT_SECONDS, retries=0)
        except FetchError as error:
            summary["failure_class"] = error.failure_class
            summary["error_type"] = error.error_type
            summary["reason_type"] = error.reason_type
            if error.failure_class == "timeout":
                summary["outcome"] = "handled"
        if self.fetcher.last_sent_at is not None:
            summary["requests"][0]["time"] = iso_time(self.fetcher.last_sent_at)
        write_json(self.run_dir / "fail_timeout" / "run_summary.json", summary)
        if summary["outcome"] == "handled":
            self.report["steps"]["failure_case"] = "success"
            return
        self.report["steps"]["failure_case"] = "failure"
        self.fail(
            "failure_case", client, summary["failure_class"] or "request_succeeded"
        )

    def write_report(self):
        """Close the report and write it."""
        self.report["ended_at"] = iso_time(self.clock())
        if not self.report["failures"] and all(
            state == "success" for state in self.report["steps"].values()
        ):
            self.report["outcome"] = "success"
        write_json(self.run_dir / "run_report.json", self.report)


# Ticket L361, --recent mode: the newest matters and events of each client, and
# its persons list reduced to four fields. The URL forms are the owner's
# (LEGISTAR_CLIENTS_20261210.md:4-5); the persons form is the conductor's order.
# nyc needs a token (probe.json of run 20261211T000520Z: 403), so it is left out.
RECENT_EXCLUDED = ("nyc",)
RECENT_ACCEPT = "application/json"
RECENT_TOP = 10  # the default of --top
RECENT_TOP_MIN = 1
RECENT_TOP_MAX = 100
RECENT_RESOURCES = ("matters", "events", "persons")
# Kept fields, by name; every other field is dropped. Field names are unverified
# (A-1). MatterText*, MatterEXText*, MatterRequester and MatterNotes are never
# kept: they carry staff emails. Persons keep no name, email, phone, address,
# fax or URL field.
RECENT_FIELDS = {
    "matters": (
        "MatterId",
        "MatterGuid",
        "MatterIntroDate",
        "MatterBodyName",
        "MatterTypeName",
        "MatterStatusName",
        "MatterName",
        "MatterTitle",
        "MatterLastModifiedUtc",
    ),
    "events": (
        "EventId",
        "EventGuid",
        "EventDate",
        "EventTime",
        "EventBodyName",
        "EventAgendaStatusName",
        "EventLastModifiedUtc",
    ),
    "persons": (
        "PersonId",
        "PersonGuid",
        "PersonActiveFlag",
        "PersonLastModifiedUtc",
    ),
}
# The field whose largest value is reported as the newest date.
RECENT_DATE_FIELD = {
    "matters": "MatterLastModifiedUtc",
    "events": "EventDate",
    "persons": "PersonLastModifiedUtc",
}


def recent_clients():
    """Return the candidates of the --recent mode, in list order."""
    return tuple(c for c in CANDIDATES if c[0] not in RECENT_EXCLUDED)


def recent_url(client, resource, top=RECENT_TOP):
    """Form one --recent address exactly as the owner's URL forms give it.

    Only the $top value follows ``top``; the persons address takes none.
    """
    base = f"{API_ROOT}/{client}/{resource}"
    if resource == "matters":
        return f"{base}?$top={top}&$orderby=MatterLastModifiedUtc%20desc"
    if resource == "events":
        return f"{base}?$top={top}&$orderby=EventDate%20desc"
    return base


def top_problem(top):
    """Return why a --top value is refused, or None if it is usable."""
    if isinstance(top, bool) or not isinstance(top, int):
        return "--top takes a whole number"
    if not RECENT_TOP_MIN <= top <= RECENT_TOP_MAX:
        return f"--top takes {RECENT_TOP_MIN} to {RECENT_TOP_MAX}"
    return None


def keep_fields(record, resource):
    """Return a record reduced to its kept fields; a missing one is null."""
    if not isinstance(record, dict):
        raise FetchError("unexpected_shape", 200)
    kept = {}
    for name in RECENT_FIELDS[resource]:
        value = record.get(name)
        if not (value is None or isinstance(value, (str, int, float, bool))):
            raise FetchError("unexpected_shape", 200)
        kept[name] = value
    return kept


def newest_date(records, resource):
    """Return the largest date text of the records, or None."""
    field = RECENT_DATE_FIELD[resource]
    dates = [r[field] for r in records if isinstance(r[field], str) and r[field]]
    return max(dates) if dates else None


def recent_resource(fetcher, client, resource, top=RECENT_TOP):
    """Request one resource of one client and return its kept records.

    A matters or events reply of more than ``top`` records fails closed.
    """
    response = fetcher.fetch(recent_url(client, resource, top))
    page = parse_json(response.body)
    if not isinstance(page, list):
        raise FetchError("unexpected_shape", 200)
    if resource != "persons" and len(page) > top:
        raise FetchError("unexpected_shape", 200)
    return [keep_fields(record, resource) for record in page]


def run_recent(clone_root, transport, sleep, clock, candidates=None, top=RECENT_TOP):
    """Do one --recent run and return its exit code: 0 only if all passed.

    A client whose request fails is skipped: its later resources are not
    requested and nothing of it is written but its row in the report.
    """
    problem = top_problem(top)
    if problem:
        raise ValueError(problem)
    candidates = recent_clients() if candidates is None else candidates
    stamp = clock().strftime("%Y%m%dT%H%M%SZ")
    run_dir = clone_root / "docs" / "data" / "L361_recent" / stamp
    if run_dir.exists():
        print("FAILED step=start city=- class=stamp_folder_exists", file=sys.stderr)
        return 1
    run_dir.mkdir(parents=True)
    fetcher = Fetcher(transport, sleep, clock)
    report = {
        "script_sha256": sha256_hex(Path(__file__).read_bytes()),
        "python_version": platform.python_version(),
        "stamp": stamp,
        "started_at": iso_time(clock()),
        "ended_at": None,
        "outcome": "failure",
        "excluded": list(RECENT_EXCLUDED),
        "top": top,
        "clients": {},
    }
    try:
        for client, municipality in candidates:
            row = {"municipality": municipality, "status": "success"}
            report["clients"][client] = row
            for resource in RECENT_RESOURCES:
                entry = {"url": recent_url(client, resource, top), "time": None}
                row[resource] = entry
                try:
                    records = recent_resource(fetcher, client, resource, top)
                except FetchError as error:
                    entry["status"] = error.status
                    entry["failure_class"] = error.failure_class
                    row["status"] = "skipped"
                    row["skipped_because"] = f"{resource}:{error.failure_class}"
                    print(
                        f"FAILED step=recent:{resource} city={client} "
                        f"class={error.failure_class}",
                        file=sys.stderr,
                    )
                    break
                finally:
                    if fetcher.last_sent_at is not None:
                        entry["time"] = iso_time(fetcher.last_sent_at)
                entry["status"] = 200
                entry["count"] = len(records)
                entry["newest_date"] = newest_date(records, resource)
                lines = "".join(json.dumps(r) + "\n" for r in records)
                data = lines.encode("utf-8")
                write_bytes_new(run_dir / client / f"{resource}.jsonl", data)
                entry["sha256"] = sha256_hex(data)
        if all(row["status"] == "success" for row in report["clients"].values()):
            report["outcome"] = "success"
    except KeyboardInterrupt:
        report["interrupted"] = True
    except Exception as error:
        report["internal_error"] = type_name(error)
    finally:
        report["ended_at"] = iso_time(clock())
        write_json(run_dir / "run_report.json", report)
    return 0 if report["outcome"] == "success" else 1


def json_transport(url, timeout):
    """Request an address over the network, asking for JSON."""
    return urllib_transport(url, timeout, RECENT_ACCEPT)


def run(pages_dir, clone_root, transport, sleep, clock, candidates=CANDIDATES):
    """Do one full run and return its exit code: 0 only if everything passed."""
    stamp = clock().strftime("%Y%m%dT%H%M%SZ")
    current = Run(pages_dir, clone_root, stamp, transport, sleep, clock, candidates)
    if current.run_dir.exists() or current.sources_dir.exists():
        print("FAILED step=start city=- class=stamp_folder_exists", file=sys.stderr)
        return 1
    current.run_dir.mkdir(parents=True)
    try:
        current.execute()
    except StopRunError:
        pass
    except KeyboardInterrupt:
        current.fail("run", None, "interrupted")
    except Exception as error:
        current.fail("run", None, f"internal_error:{type(error).__name__}")
    finally:
        current.write_report()
    return 0 if current.report["outcome"] == "success" else 1


def main(argv=None):
    """Read the command line and start a live run."""
    parser = argparse.ArgumentParser(
        description="Validate the Legistar source for two municipalities."
    )
    parser.add_argument(
        "--pages-dir",
        type=Path,
        help="a folder outside the repository for the saved source pages",
    )
    parser.add_argument(
        "--recent",
        action="store_true",
        help="fetch the newest matters, events and persons of nine clients",
    )
    parser.add_argument(
        "--client",
        action="append",
        dest="clients",
        metavar="ID",
        help="give twice to probe only those two candidates, in the order given",
    )
    parser.add_argument(
        "--top",
        type=int,
        metavar="N",
        help="with --recent: ask for the N newest matters and events (1-100, "
        "default 10)",
    )
    arguments = parser.parse_args(argv)
    clone_root = Path(__file__).resolve().parent.parent
    if arguments.top is not None and not arguments.recent:
        parser.error("--top needs --recent")
    if arguments.recent:
        if arguments.pages_dir is not None or arguments.clients is not None:
            parser.error("--recent takes no --pages-dir or --client")
        top = RECENT_TOP if arguments.top is None else arguments.top
        problem = top_problem(top)
        if problem:
            parser.error(problem)
        return run_recent(clone_root, json_transport, time.sleep, utc_now, top=top)
    if arguments.pages_dir is None:
        parser.error("give --pages-dir, or --recent")
    candidates = CANDIDATES
    if arguments.clients is not None:
        problem = client_problem(arguments.clients)
        if problem:
            parser.error(problem)
        candidates = named_candidates(arguments.clients)
    return run(
        arguments.pages_dir,
        clone_root,
        urllib_transport,
        time.sleep,
        utc_now,
        candidates,
    )


if __name__ == "__main__":
    sys.exit(main())
