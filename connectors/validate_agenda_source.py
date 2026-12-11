"""Validate Houston's PDF agenda archive as a non-Legistar source (ticket L324).

This is a validation script, not the runtime connector. It reads the archive
index of the City Secretary at houstontx.gov, picks 20 agenda PDFs by a fixed
rule, extracts their text with pypdf and writes hashes, counts and a manifest.
It sends no token, reads no environment variable, key or settings file, and
uses only the standard library, except that pypdf is imported inside the
extraction function and nowhere else.

Nothing happens on import. A live run makes network requests and is started by
a person, after the script has been reviewed::

    python -I -B connectors/validate_agenda_source.py --out-dir <folder>

The folder must be outside the repository. ``--compare <stampA> <stampB>``
compares two finished runs and makes no network call.
"""

import argparse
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
import urllib.robotparser
from dataclasses import dataclass
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

# Addresses come from the saved pages (handoff/L324_sources/supplied) and the
# PM's ruling PM_RULINGS_L324_source.md. A host or path outside these is refused.
# The citysec/<year>/ folder rule: PM_RULINGS_L324_citysec_folder.md (d92b67d3).
INDEX_URL = "https://houstontx.gov/citysec/agenda/agendaindex"
PRIVACY_URL = "https://www.houstontx.gov/privacy"
ALLOWED_HOSTS = ("houstontx.gov", "www.houstontx.gov")
# One robots.txt for each allowed host (T-002r8, script contract, step 1).
ROBOTS_URLS = {
    "houstontx.gov": "https://houstontx.gov/robots.txt",
    "www.houstontx.gov": "https://www.houstontx.gov/robots.txt",
}
AGENDA_PATH_PREFIX = "/sites/default/files/migrated/citysec/agenda/"
AGENDA_YEAR_PATH = re.compile(r"^/sites/default/files/citysec/[0-9]{4}/[^/]+\.pdf$")
AGENDA_LINK_TEXT = "agenda"
# Recorded when no terms page is found, as in L323 (PM ruling, question 2).
TERMS_STATUS = "no terms page found; privacy policy saved"

# Chosen by the drafter [P]: a fixed cutoff and rule, so that agendas published
# between two runs do not change the selection.
CUTOFF_DATE = date(2026, 11, 30)
SELECTION_RULE = (
    "agenda links of the archive index, newest meeting date first on or before "
    "the cutoff, ties by address, taken until 20 are counted"
)
AGENDA_COUNT = 20
MAX_CANDIDATES = 40
NAME_PATTERN = re.compile(r"^([A-Z][a-z]{2})(\d{2})(\d{2})\.pdf$")
MONTHS = {
    "Jan": 1,
    "Feb": 2,
    "Mar": 3,
    "Apr": 4,
    "May": 5,
    "Jun": 6,
    "Jul": 7,
    "Aug": 8,
    "Sep": 9,
    "Oct": 10,
    "Nov": 11,
    "Dec": 12,
}
STAMP_PATTERN = re.compile(r"^\d{8}T\d{6}Z$")

# L323's limits, kept. The page and time limits for a PDF are the drafter's [P].
TIMEOUT_SECONDS = 30.0
PAUSE_SECONDS = 1.0
MAX_RETRIES = 2
MAX_BODY_BYTES = 20_000_000
MAX_PAGES = 500
MAX_EXTRACT_SECONDS = 120.0
USER_AGENT = "agenda-source-validation-script/1.0"
CLASS_TEXT = "text"
CLASS_NEEDS_OCR = "needs_ocr"
CLASS_FAILED = "extraction_failed"


class FetchError(Exception):
    """A request or a response check that failed, named by its failure class."""

    def __init__(self, failure_class, status=None):
        """Keep the failure class and the HTTP status, if there was one."""
        super().__init__(failure_class)
        self.failure_class = failure_class
        self.status = status


class StopRunError(Exception):
    """End the run early. The failure is already in the report."""


class ExtractionError(Exception):
    """A PDF whose text could not be read."""


class ExtractionUnavailableError(Exception):
    """The extraction library is not installed."""


@dataclass(frozen=True)
class Response:
    """One HTTP response."""

    status: int
    final_url: str
    body: bytes


@dataclass(frozen=True)
class Candidate:
    """One agenda the index lists, with its ID and meeting date."""

    address: str
    agenda_id: str
    meeting_date: date


def utc_now():
    """Return the current time in UTC."""
    return datetime.now(timezone.utc)


def iso_time(moment):
    """Format a UTC time as ISO 8601."""
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_hex(data):
    """Return the sha256 of some bytes."""
    return hashlib.sha256(data).hexdigest()


def is_https(url):
    """Tell whether an address uses HTTPS."""
    return urllib.parse.urlsplit(url).scheme.lower() == "https"


def http_failure_class(status):
    """Name the failure class of an HTTP status other than 200."""
    return f"http_{status}"


def host_problem(url):
    """Return why an address is on no allowed host, or None if it is."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https":
        return "not_https"
    if "@" in parts.netloc:
        return "user_info"
    try:
        port = parts.port
    except ValueError:
        return "bad_port"
    if port is not None:
        return "port_not_allowed"
    if parts.hostname not in ALLOWED_HOSTS:
        return "host_not_allowed"
    return None


def address_problem(address):
    """Return why an agenda address is not allowed, or None if it is.

    An allowed address is HTTPS, on an allowed host, with no user-info, no
    port, no query and no fragment. Its path is under the agenda folder and
    ends in .pdf, or is a .pdf file directly in a four-digit year folder
    under /sites/default/files/citysec/.
    """
    problem = host_problem(address)
    if problem:
        return problem
    parts = urllib.parse.urlsplit(address)
    if parts.query:
        return "query_not_allowed"
    if parts.fragment:
        return "fragment_not_allowed"
    path = parts.path
    in_agenda_folder = path.startswith(AGENDA_PATH_PREFIX) and path.endswith(".pdf")
    if not in_agenda_folder and AGENDA_YEAR_PATH.fullmatch(path) is None:
        return "path_not_allowed"
    return None


class HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only to an allowed host over HTTPS, after a pause."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Refuse a redirect that leaves HTTPS or the allowed hosts."""
        if not is_https(newurl):
            raise FetchError("not_https", code)
        if host_problem(newurl):
            raise FetchError("host_not_allowed", code)
        time.sleep(PAUSE_SECONDS)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def build_request(url):
    """Build a GET request that carries no credential."""
    headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    return urllib.request.Request(url, headers=headers, method="GET")


def build_opener():
    """Build an opener that ignores proxy settings from the environment."""
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}), HttpsOnlyRedirect()
    )


def urllib_transport(url, timeout):
    """Request an address over the network and return its response."""
    if not is_https(url):
        raise FetchError("not_https")
    try:
        with build_opener().open(build_request(url), timeout=timeout) as reply:
            body = reply.read(MAX_BODY_BYTES + 1)
            unread = getattr(reply, "length", None)
            status = reply.status
            final_url = reply.geturl()
    except urllib.error.HTTPError as error:
        raise FetchError(http_failure_class(error.code), error.code) from None
    except urllib.error.URLError as error:
        timed_out = isinstance(error.reason, TimeoutError)
        raise FetchError("timeout" if timed_out else "network_error") from None
    except TimeoutError:
        raise FetchError("timeout") from None
    except (OSError, http.client.HTTPException):
        raise FetchError("network_error") from None
    if len(body) > MAX_BODY_BYTES:
        raise FetchError("response_too_large", status)
    if unread:
        raise FetchError("incomplete_response", status)
    return Response(status, final_url, body)


def is_retryable(error):
    """Tell whether a failed request may be tried again.

    The rule of connectors/validate_legistar.py: a timeout, a network error,
    an incomplete response, HTTP 429 and any status of 500 or more are tried
    again. HTTP 401 and 403 never are.
    """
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
            self._href = dict(attrs).get("href") or ""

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
        """Store the open link, if there is one."""
        if self._href is not None:
            self.links.append((self._href, "".join(self._text)))
        self._href = None
        self._text = []


def find_agenda_links(body, base_url):
    """Return the address of every agenda link of the index page, in page order.

    A link counts when its text is "agenda" and its address is not empty. An
    address is joined to the page's address and is not otherwise changed, so a
    query, user-info or fragment is still there for the address check.
    """
    collector = LinkCollector()
    collector.feed(body.decode("utf-8", errors="replace"))
    collector.close()
    found = []
    for href, text in collector.links:
        if text.strip().lower() != AGENDA_LINK_TEXT or not href.strip():
            continue
        found.append(urllib.parse.urljoin(base_url, href.strip()))
    return found


def parse_meeting_date(address):
    """Read the meeting date from an agenda address, or return None.

    The file name is a month, a two-digit day and a two-digit year, such as
    ``Oct2026.pdf``, in the folder of that year. This reading comes from the
    saved index page and is the drafter's [P].
    """
    path = urllib.parse.urlsplit(address).path
    folder, _, name = path.rpartition("/")
    found = NAME_PATTERN.match(name)
    if found is None or MONTHS.get(found.group(1)) is None:
        return None
    year = 2000 + int(found.group(3))
    if folder.rpartition("/")[2] != str(year):
        return None
    try:
        return date(year, MONTHS[found.group(1)], int(found.group(2)))
    except ValueError:
        return None


def select_candidates(addresses, cutoff=CUTOFF_DATE):
    """Order the usable agendas by the selection rule and count the rest.

    Return the candidates, newest meeting first, and a count of each kind of
    address left out. A refused address is counted and never kept.
    """
    counts = {"address_not_allowed": 0, "unparsed_name": 0, "after_cutoff": 0}
    chosen = {}
    for address in addresses:
        if address in chosen:
            continue
        if address_problem(address):
            counts["address_not_allowed"] += 1
            continue
        meeting = parse_meeting_date(address)
        if meeting is None:
            counts["unparsed_name"] += 1
        elif meeting > cutoff:
            counts["after_cutoff"] += 1
        else:
            stem = urllib.parse.urlsplit(address).path.rpartition("/")[2][:-4]
            chosen[address] = Candidate(address, stem, meeting)
    ordered = sorted(
        chosen.values(), key=lambda item: (-item.meeting_date.toordinal(), item.address)
    )
    return ordered, counts


def extract_text(data):
    """Return the text of a PDF, read with pypdf.

    pypdf is imported here and nowhere else, so importing the script needs no
    extra. A file that is not a PDF, has more than MAX_PAGES pages, takes
    longer than MAX_EXTRACT_SECONDS or cannot be read raises ExtractionError.
    A missing library raises ExtractionUnavailableError.
    """
    if not data.startswith(b"%PDF"):
        raise ExtractionError("not_pdf")
    try:
        import pypdf
    except ImportError:
        raise ExtractionUnavailableError("pypdf_missing") from None
    started = time.monotonic()
    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
        if len(reader.pages) > MAX_PAGES:
            raise ExtractionError("too_many_pages")
        pieces = []
        for page in reader.pages:
            if time.monotonic() - started > MAX_EXTRACT_SECONDS:
                raise ExtractionError("too_slow")
            pieces.append(page.extract_text() or "")
    except ExtractionError:
        raise
    except Exception:
        raise ExtractionError("unreadable") from None
    return "\n".join(pieces)


def classify_document(data, extractor):
    """Return the class of a document and its text.

    A PDF the extractor cannot read is ``extraction_failed``. A PDF with no
    text at all is ``needs_ocr``. Any other is ``text``.
    """
    try:
        text = extractor(data)
    except ExtractionError:
        return CLASS_FAILED, ""
    if not text.strip():
        return CLASS_NEEDS_OCR, ""
    return CLASS_TEXT, text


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


def is_inside(path, folder):
    """Tell whether a path is a folder or lies below it."""
    child = Path(os.path.normcase(path.resolve()))
    parent = Path(os.path.normcase(folder.resolve()))
    return child == parent or parent in child.parents


def make_row(candidate, retrieved_at, data, kind, text):
    """Make the manifest row of one document.

    The row holds the agenda ID, the document address, the retrieval time, the
    document hash, its byte count, its format, its class and the hash of its
    extracted text, which is None unless the class is text. It holds no agenda
    text or title.
    """
    text_hash = sha256_hex(text.encode()) if kind == CLASS_TEXT else None
    return {
        "agenda_id": candidate.agenda_id,
        "document_address": candidate.address,
        "retrieved_at": retrieved_at,
        "sha256": sha256_hex(data),
        "bytes": len(data),
        "format": "pdf",
        "class": kind,
        "text_sha256": text_hash,
    }


class Run:
    """One validation run and the files it writes."""

    def __init__(self, out_dir, clone_root, stamp, transport, sleep, clock, extractor):
        """Set the folders of this run and an empty report."""
        data_folder = clone_root / "docs" / "data"
        self.clone_root = clone_root
        self.run_dir = data_folder / "L324_run" / stamp
        self.sources_dir = data_folder / "L324_sources" / stamp
        self.out_dir = out_dir
        self.stamp_dir = out_dir / stamp
        self.stamp = stamp
        self.clock = clock
        self.extractor = extractor
        self.fetcher = Fetcher(transport, sleep, clock)
        self.robots = None
        self.sources = []
        self.report = {
            "script_sha256": sha256_hex(Path(__file__).read_bytes()),
            "python_version": platform.python_version(),
            "stamp": stamp,
            "started_at": iso_time(clock()),
            "ended_at": None,
            "outcome": "failure",
            "selection_rule": SELECTION_RULE,
            "cutoff_date": CUTOFF_DATE.isoformat(),
            "terms_status": TERMS_STATUS,
            "terms_pages_checked": [PRIVACY_URL],
            "robots_status": None,
            "steps": {
                "out_dir": "not_run",
                "robots": "not_run",
                "pages": "not_run",
                "selection": "not_run",
                "retrieval": "not_run",
            },
            "counts": {
                "listed": 0,
                "selected": 0,
                "attempted": 0,
                "counted": 0,
                "needs_ocr": 0,
                "extraction_failed": 0,
                "address_not_allowed": 0,
                "unparsed_name": 0,
                "after_cutoff": 0,
            },
            "failures": [],
            "notes": [],
        }

    def fail(self, step, subject, failure_class):
        """Record one failure and say it plainly."""
        self.report["failures"].append(
            {"step": step, "subject": subject, "failure_class": failure_class}
        )
        print(
            f"FAILED step={step} subject={subject or '-'} class={failure_class}",
            file=sys.stderr,
        )

    def stop(self, step, subject, failure_class):
        """Record a failure that ends the run."""
        self.report["steps"][step] = "failure"
        self.fail(step, subject, failure_class)
        raise StopRunError

    def execute(self):
        """Do the steps in order."""
        self.check_out_dir()
        self.load_robots()
        self.check_allowed_by_robots([PRIVACY_URL, INDEX_URL])
        self.save_page(PRIVACY_URL, "privacy")
        index = self.save_page(INDEX_URL, "index")
        self.report["steps"]["pages"] = "success"
        candidates = self.select(index)
        self.check_allowed_by_robots([item.address for item in candidates])
        self.retrieve(candidates)

    def check_out_dir(self):
        """Refuse an output folder inside the repository or already used."""
        if is_inside(self.out_dir, self.clone_root):
            self.stop("out_dir", None, "out_dir_inside_clone")
        if self.stamp_dir.exists():
            self.stop("out_dir", None, "stamp_folder_exists")
        self.report["steps"]["out_dir"] = "success"

    def load_robots(self):
        """Fetch and save the robots.txt of each allowed host, before any page.

        A plain "not found" means that host has no rules. Any other failure,
        or a reply that ends at an address whose path is not /robots.txt,
        stops the run before any agenda and names the host.
        """
        self.robots = {}
        self.report["robots_status"] = {}
        for host in ALLOWED_HOSTS:
            url = ROBOTS_URLS[host]
            lines = []
            status = "read"
            try:
                response = self.fetcher.fetch(url)
                final_path = urllib.parse.urlsplit(response.final_url).path
                if final_path != "/robots.txt":
                    self.stop("robots", host, "robots_unreadable")
                self.record_page(url, f"robots_{host}", response)
                lines = response.body.decode("utf-8", errors="replace").splitlines()
            except FetchError as error:
                if error.failure_class != "http_404":
                    self.stop("robots", host, "robots_unreadable")
                status = "not_found"
            parser = urllib.robotparser.RobotFileParser()
            parser.parse(lines)
            self.robots[host] = parser
            self.report["robots_status"][host] = status
        self.report["steps"]["robots"] = "success"

    def check_allowed_by_robots(self, addresses):
        """Stop the run if a host's robots.txt disallows one of its addresses."""
        for address in addresses:
            parser = self.robots.get(urllib.parse.urlsplit(address).hostname)
            if parser is None or not parser.can_fetch(USER_AGENT, address):
                self.stop("robots", address, "robots_disallowed")

    def record_page(self, url, name, response):
        """Save one source page byte for byte and list it in sources.json.

        A page whose final address has a query or a fragment is refused before
        anything is written, so no "?" or "#" reaches sources.json.
        """
        parts = urllib.parse.urlsplit(response.final_url)
        if parts.query or parts.fragment:
            if name.startswith("robots_"):
                self.stop("robots", name.removeprefix("robots_"), "robots_unreadable")
            self.stop("pages", name, "page_not_usable")
        fetched_at = iso_time(self.fetcher.last_sent_at)
        file_name = f"{name}.page"
        write_bytes_new(self.stamp_dir / "pages" / file_name, response.body)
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

    def save_page(self, url, name):
        """Fetch and save one source page, or stop the run."""
        try:
            response = self.fetcher.fetch(url)
        except FetchError as error:
            self.stop("pages", name, error.failure_class)
        if not response.body or host_problem(response.final_url):
            self.stop("pages", name, "page_not_usable")
        # Refuse a query or fragment before the robots check, which names the
        # address it refuses, so neither reaches the run report.
        parts = urllib.parse.urlsplit(response.final_url)
        if parts.query or parts.fragment:
            self.stop("pages", name, "page_not_usable")
        self.check_allowed_by_robots([response.final_url])
        self.record_page(url, name, response)
        return response

    def select(self, index):
        """Pick the candidates from the index page and count what was left out."""
        addresses = find_agenda_links(index.body, index.final_url)
        candidates, counts = select_candidates(addresses)
        self.report["counts"].update(counts)
        self.report["counts"]["listed"] = len(set(addresses))
        self.report["counts"]["selected"] = len(candidates)
        if counts["address_not_allowed"]:
            self.fail("selection", None, "address_not_allowed")
        if len(candidates) < AGENDA_COUNT:
            self.stop("selection", None, "fewer_than_20_listed")
        self.report["steps"]["selection"] = "success"
        return candidates

    def retrieve(self, candidates):
        """Retrieve candidates in order until 20 are counted, and write the manifest."""
        counted = []
        needs_ocr = []
        counts = self.report["counts"]
        for candidate in candidates[:MAX_CANDIDATES]:
            if len(counted) == AGENDA_COUNT:
                break
            counts["attempted"] += 1
            row, text = self.retrieve_one(candidate)
            if row["class"] == CLASS_NEEDS_OCR:
                needs_ocr.append(row)
                counts["needs_ocr"] += 1
                continue
            write_bytes_new(
                self.stamp_dir / "text" / f"{candidate.agenda_id}.txt",
                text.encode("utf-8"),
            )
            counted.append(row)
            counts["counted"] += 1
            if row["class"] == CLASS_FAILED:
                counts["extraction_failed"] += 1
        manifest = {"stamp": self.stamp, "counted": counted, "needs_ocr": needs_ocr}
        write_json(self.run_dir / "manifest.json", manifest)
        if len(counted) < AGENDA_COUNT:
            self.stop("retrieval", None, "fewer_than_20_counted")
        self.report["steps"]["retrieval"] = "success"

    def retrieve_one(self, candidate):
        """Download and classify one agenda; return its manifest row and text."""
        try:
            response = self.fetcher.fetch(candidate.address)
        except FetchError as error:
            self.stop("retrieval", candidate.agenda_id, error.failure_class)
        # The final address of a redirect must pass the same check as a listed
        # address. Robots is checked on that final address only, after it was
        # fetched; intermediate hops are not checked.
        if address_problem(response.final_url):
            self.stop("retrieval", candidate.agenda_id, "address_not_allowed")
        self.check_allowed_by_robots([response.final_url])
        retrieved_at = iso_time(self.fetcher.last_sent_at)
        data = response.body
        write_bytes_new(self.stamp_dir / "pdf" / f"{candidate.agenda_id}.pdf", data)
        try:
            kind, text = classify_document(data, self.extractor)
        except ExtractionUnavailableError:
            self.stop("retrieval", candidate.agenda_id, "pypdf_missing")
        return make_row(candidate, retrieved_at, data, kind, text), text

    def note_unreadable_agendas(self):
        """Say at run level that some counted agendas have no readable text.

        Such an agenda stays among the 20 (T-002r8), so it does not change the
        outcome. The note keeps a successful run from looking fully readable.
        """
        failed = self.report["counts"]["extraction_failed"]
        if not failed:
            return
        note = f"{CLASS_FAILED}: {failed} counted agendas have no readable text"
        self.report["notes"].append(note)
        print(
            f"NOTE step=retrieval class={CLASS_FAILED} count={failed}", file=sys.stderr
        )

    def write_report(self):
        """Close the report and write it."""
        self.note_unreadable_agendas()
        self.report["ended_at"] = iso_time(self.clock())
        steps_done = all(state == "success" for state in self.report["steps"].values())
        if steps_done and not self.report["failures"]:
            self.report["outcome"] = "success"
        write_json(self.run_dir / "run_report.json", self.report)


def run(out_dir, clone_root, transport, sleep, clock, extractor=extract_text):
    """Do one full run and return its exit code: 0 only if everything passed."""
    stamp = clock().strftime("%Y%m%dT%H%M%SZ")
    current = Run(out_dir, clone_root, stamp, transport, sleep, clock, extractor)
    if current.run_dir.exists() or current.sources_dir.exists():
        print("FAILED step=start subject=- class=stamp_folder_exists", file=sys.stderr)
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


def read_documents(base, stamp):
    """Return the document hash of each agenda ID in one run's manifest."""
    manifest = json.loads((base / stamp / "manifest.json").read_text("utf-8"))
    rows = manifest["counted"] + manifest["needs_ocr"]
    return {row["agenda_id"]: row["sha256"] for row in rows}


def compare_runs(clone_root, stamp_a, stamp_b):
    """Compare two finished runs by their manifests and return an exit code.

    No network call is made. The result file is written beside the runs and an
    existing one is never replaced. Exit code 0 means the same agenda IDs with
    the same document hashes.
    """
    base = clone_root / "docs" / "data" / "L324_run"
    for stamp in (stamp_a, stamp_b):
        if STAMP_PATTERN.match(stamp) is None:
            message = f"FAILED step=compare subject=- class=bad_stamp:{stamp}"
            print(message, file=sys.stderr)
            return 1
    target = base / f"compare_{stamp_a}_{stamp_b}.json"
    if target.exists():
        print("FAILED step=compare subject=- class=result_exists", file=sys.stderr)
        return 1
    try:
        first = read_documents(base, stamp_a)
        second = read_documents(base, stamp_b)
    except (OSError, ValueError, KeyError):
        message = "FAILED step=compare subject=- class=manifest_unreadable"
        print(message, file=sys.stderr)
        return 1
    differing = sorted(
        agenda_id
        for agenda_id in first.keys() | second.keys()
        if first.get(agenda_id) != second.get(agenda_id)
    )
    result = {
        "stamp_a": stamp_a,
        "stamp_b": stamp_b,
        "document_count_a": len(first),
        "document_count_b": len(second),
        "ids_equal": first.keys() == second.keys(),
        "hashes_equal": not differing,
        "differing_ids": differing,
    }
    write_json(target, result)
    return 0 if result["ids_equal"] and result["hashes_equal"] else 1


def main(argv=None):
    """Read the command line and start a live run or a comparison."""
    parser = argparse.ArgumentParser(
        description="Validate Houston's PDF agenda archive as a source."
    )
    parser.add_argument(
        "--out-dir",
        required=True,
        type=Path,
        help="a folder outside the repository for pages, PDFs and text files",
    )
    parser.add_argument(
        "--compare",
        nargs=2,
        metavar=("STAMP_A", "STAMP_B"),
        help="compare two finished runs; makes no network call",
    )
    arguments = parser.parse_args(argv)
    clone_root = Path(__file__).resolve().parent.parent
    if arguments.compare:
        return compare_runs(clone_root, *arguments.compare)
    return run(arguments.out_dir, clone_root, urllib_transport, time.sleep, utc_now)


if __name__ == "__main__":
    sys.exit(main())
