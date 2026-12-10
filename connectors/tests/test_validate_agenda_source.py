"""Offline tests for the agenda source validation script (ticket L324, part A1).

Every page and document here is made up. A pass shows the script's behavior over
made-up shapes only and shows nothing about the real archive. No test here calls
text extraction with pypdf: those tests are in test_validate_agenda_extraction.py.
Any real network connection fails the test.
"""

import importlib.util
import json
import socket
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

CONNECTORS = Path(__file__).resolve().parent.parent
SCRIPT = CONNECTORS / "validate_agenda_source.py"
FIXTURES = CONNECTORS / "fixtures"
AGENDA_BASE = "https://houstontx.gov/sites/default/files/migrated/citysec/agenda/2026/"
# The year-folder shape of the live index (PM_RULINGS_L324_citysec_folder.md).
YEAR_BASE = "https://www.houstontx.gov/sites/default/files/citysec/"
BARE_ROBOTS = "https://houstontx.gov/robots.txt"
WWW_ROBOTS = "https://www.houstontx.gov/robots.txt"
NEWEST_TWENTY = [
    "Jun1626",
    "Jun0926",
    "Jun0226",
    "May2626",
    "May1926",
    "May1226",
    "May0526",
    "Apr2826",
    "Apr2126",
    "Apr1426",
    "Apr0726",
    "Mar3126",
    "Mar2426",
    "Mar1726",
    "Mar1026",
    "Mar0326",
    "Feb2426",
    "Feb1726",
    "Feb1026",
    "Feb0326",
]
ROW_KEYS = {
    "agenda_id",
    "document_address",
    "retrieved_at",
    "sha256",
    "bytes",
    "format",
    "class",
    "text_sha256",
}


def load_script():
    """Import the script from its file."""
    spec = importlib.util.spec_from_file_location("validate_agenda_source", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


script = load_script()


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


def read_fixture(name):
    """Read one synthetic fixture as bytes."""
    return (FIXTURES / name).read_bytes()


def read_json(path):
    """Read a JSON output."""
    return json.loads(path.read_text(encoding="utf-8"))


def agenda_url(stem):
    """Return the made-up address of one agenda."""
    return f"{AGENDA_BASE}{stem}.pdf"


def on_host(host, stem="Jun1626"):
    """Return the address of an agenda with its host replaced."""
    return agenda_url(stem).replace("houstontx.gov", host)


def result_path(clone, first, second):
    """Return the path of a comparison result."""
    folder = clone / "docs" / "data" / "L324_run"
    return folder / f"compare_{first}_{second}.json"


def make_document(stem, marker="TEXT"):
    """Make a made-up document body that the fake extractor can classify."""
    return f"%PDF-1.4 SYNTHETIC {marker} {stem}".encode()


def fake_extractor(data):
    """Stand in for pypdf: read a marker the made-up documents carry."""
    if b"CORRUPT" in data:
        raise script.ExtractionError("corrupt")
    if b"SCANNED" in data:
        return ""
    return data.decode("latin-1")


def trim_index(count):
    """Return the index page with only its first rows, as bytes."""
    lines = read_fixture("agenda_synthetic_index.html").decode().splitlines()
    rows = [line for line in lines if line.startswith("<tr><td>")]
    kept = [line for line in lines if not line.startswith("<tr><td>")]
    return "\n".join(kept[:-3] + rows[:count] + kept[-3:]).encode()


def add_links(*addresses):
    """Return the index page with extra agenda links before its table ends."""
    text = read_fixture("agenda_synthetic_index.html").decode()
    extra = "".join(f'<tr><td><a href="{a}">agenda</a></td></tr>\n' for a in addresses)
    return text.replace("</table>", extra + "</table>").encode()


class FakeClock:
    """A clock that moves one second at each reading."""

    def __init__(self, start=None):
        """Start at a fixed time, or at the given one."""
        self.moment = start or datetime(2030, 1, 1, tzinfo=timezone.utc)

    def __call__(self):
        """Return the next time."""
        self.moment += timedelta(seconds=1)
        return self.moment


class FakeSite:
    """A substitute transport that serves made-up pages and documents."""

    def __init__(self):
        """Start with every page answering and every document readable."""
        self.calls = []
        self.sleeps = []
        allow = read_fixture("agenda_synthetic_robots_allow.txt")
        self.robots = {BARE_ROBOTS: allow, WWW_ROBOTS: allow}
        self.privacy = read_fixture("agenda_synthetic_privacy.html")
        self.index = read_fixture("agenda_synthetic_index.html")
        self.documents = {}
        self.errors = {}
        self.override = None

    def sleep(self, seconds):
        """Record a pause without waiting."""
        self.sleeps.append(seconds)

    def respond(self, url, body):
        """Wrap a body as a successful response."""
        return script.Response(200, url, body)

    def __call__(self, url, timeout):
        """Serve one request."""
        self.calls.append((url, timeout))
        if self.override:
            result = self.override(url, timeout)
            if result is not None:
                return result
        if url in self.errors:
            raise self.errors[url]
        pages = {
            **self.robots,
            script.PRIVACY_URL: self.privacy,
            script.INDEX_URL: self.index,
        }
        if url in pages:
            return self.respond(url, pages[url])
        stem = url.rpartition("/")[2][:-4]
        return self.respond(url, self.documents.get(stem, make_document(stem)))

    def requested(self, url):
        """Count the requests made for one address."""
        return [address for address, _ in self.calls].count(url)

    def document_requests(self):
        """List the requests made for documents."""
        return [address for address, _ in self.calls if address.endswith(".pdf")]


def do_run(tmp_path, site, out_dir=None, start=None, clock=None):
    """Run the script against a substitute site in a temporary tree."""
    clone = tmp_path / "clone"
    clone.mkdir(exist_ok=True)
    out = out_dir or tmp_path / "out"
    clock = clock or FakeClock(start)
    code = script.run(out, clone, site, site.sleep, clock, fake_extractor)
    run_dirs = sorted((clone / "docs" / "data" / "L324_run").iterdir())
    run_dir = [path for path in run_dirs if path.is_dir()][-1]
    return code, run_dir, read_json(run_dir / "run_report.json")


def failure_classes(report):
    """List the failure classes of a report."""
    return [failure["failure_class"] for failure in report["failures"]]


def clone_bytes(tmp_path):
    """Return every file of the temporary clone as bytes."""
    clone = tmp_path / "clone"
    return [path.read_bytes() for path in clone.rglob("*") if path.is_file()]


def test_success_counts_twenty_and_exits_zero(tmp_path):
    """A full run counts the newest twenty and writes a manifest of their rows."""
    site = FakeSite()
    code, run_dir, report = do_run(tmp_path, site)
    assert code == 0
    assert report["outcome"] == "success"
    manifest = read_json(run_dir / "manifest.json")
    assert [row["agenda_id"] for row in manifest["counted"]] == NEWEST_TWENTY
    assert manifest["needs_ocr"] == []
    for row in manifest["counted"]:
        assert set(row) == ROW_KEYS
        assert row["class"] == "text"
        assert row["format"] == "pdf"
        assert len(row["text_sha256"]) == 64
    assert report["counts"]["counted"] == 20
    stamp_dir = tmp_path / "out" / report["stamp"]
    assert len(list((stamp_dir / "text").iterdir())) == 20
    assert len(list((stamp_dir / "pdf").iterdir())) == 20


def test_selection_rule_takes_newest_first_and_counts_the_rest():
    """The rule orders by date, then address, and counts what it leaves out."""
    index = read_fixture("agenda_synthetic_index.html")
    addresses = script.find_agenda_links(index, script.INDEX_URL)
    assert len(addresses) == 26
    ordered, counts = script.select_candidates(addresses)
    assert [item.agenda_id for item in ordered][:2] == ["Jun1626", "Jun0926"]
    assert [item.agenda_id for item in ordered][-1] == "Jan0626"
    assert len(ordered) == 24
    assert counts == {"address_not_allowed": 0, "unparsed_name": 1, "after_cutoff": 1}
    again, _ = script.select_candidates(list(reversed(addresses)) + addresses)
    assert again == ordered


def test_only_agenda_links_are_candidates():
    """A minutes link, or an agenda link with no address, is not a candidate."""
    page = b'<a href="/x/minutes.pdf">minutes</a><a>agenda</a><a href="">agenda</a>'
    assert script.find_agenda_links(page, script.INDEX_URL) == []


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        (agenda_url("Jun1626"), None),
        (agenda_url("Jun1626").replace("https", "http"), "not_https"),
        (on_host("example.invalid"), "host_not_allowed"),
        (on_host("u:p@houstontx.gov"), "user_info"),
        (on_host("houstontx.gov:8443"), "port_not_allowed"),
        (agenda_url("Jun1626") + "?sid=SYNTHETIC", "query_not_allowed"),
        (agenda_url("Jun1626") + "#top", "fragment_not_allowed"),
        ("https://houstontx.gov/other/Jun1626.pdf", "path_not_allowed"),
        (agenda_url("Jun1626")[:-4] + ".html", "path_not_allowed"),
        (YEAR_BASE + "2026/Nov1726.pdf", None),
        (YEAR_BASE.replace("www.", "") + "2026/Nov1726.pdf", None),
        (YEAR_BASE + "2026/Nov1726.pdf?sid=SYNTHETIC", "query_not_allowed"),
        (YEAR_BASE + "2026/Nov1726.pdf#top", "fragment_not_allowed"),
        (
            YEAR_BASE.replace("https://", "https://u:p@") + "2026/Nov1726.pdf",
            "user_info",
        ),
        (YEAR_BASE.replace("https", "http") + "2026/Nov1726.pdf", "not_https"),
        (YEAR_BASE + "x/2026/Nov1726.pdf", "path_not_allowed"),
        (YEAR_BASE + "2026/x/Nov1726.pdf", "path_not_allowed"),
        (YEAR_BASE + "2026/Nov1726.html", "path_not_allowed"),
        (YEAR_BASE + "Nov1726.pdf", "path_not_allowed"),
        (YEAR_BASE + "12345/Nov1726.pdf", "path_not_allowed"),
        (YEAR_BASE + "٢٠٢٦/Nov1726.pdf", "path_not_allowed"),
    ],
)
def test_address_checks(address, expected):
    """Each unlisted host, port, query, user-info or path is named."""
    assert script.address_problem(address) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("2026/Oct2026.pdf", date(2026, 10, 20)),
        ("2026/Oct2726.pdf", date(2026, 10, 27)),
        ("2025/Oct2026.pdf", None),
        ("2026/Xyz0126.pdf", None),
        ("2026/Feb3026.pdf", None),
        ("2026/Special.pdf", None),
    ],
)
def test_meeting_date_is_read_from_the_file_name(name, expected):
    """The name is a month, a day and a year, in the folder of that year."""
    assert script.parse_meeting_date(AGENDA_BASE[:-5] + name) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("2026/Nov1726.pdf", date(2026, 11, 17)),
        ("2025/Nov1726.pdf", None),
    ],
)
def test_meeting_date_is_read_in_the_year_folder(name, expected):
    """The year-folder names are read by the same rule, unchanged."""
    assert script.parse_meeting_date(YEAR_BASE + name) == expected


@pytest.mark.parametrize(
    "address",
    [
        "https://houstontx.gov/other/Jun1626.pdf",
        agenda_url("Jun1626")[:-4] + ".html",
        "https://houstontx.gov/sites/default/files/migrated/citysec/Jun1626.pdf",
        "https://houstontx.gov/sites/default/files/Jun1626.pdf",
        "https://houstontx.gov/sites/default/files/citysec/agenda/Jun1626.pdf",
        "https://houstontx.gov/",
    ],
)
def test_the_year_rule_refuses_every_path_the_agenda_folder_rule_refuses(address):
    """Parity with the agenda folder rule: no path it refuses gets in by the new one."""
    path = script.urllib.parse.urlsplit(address).path
    assert not path.startswith(script.AGENDA_PATH_PREFIX) or not path.endswith(".pdf")
    assert script.AGENDA_YEAR_PATH.fullmatch(path) is None
    assert script.address_problem(address) == "path_not_allowed"


@pytest.mark.parametrize(
    "address",
    [
        on_host("example.invalid"),
        on_host("u:p@houstontx.gov"),
        on_host("houstontx.gov:8443"),
        agenda_url("Jun1626").replace("https", "http"),
        agenda_url("Jun1626") + "?sid=SYNTHETIC",
        agenda_url("Jun1626") + "#top",
    ],
)
def test_the_year_folder_gets_the_same_refusals_as_the_agenda_folder(address):
    """Each host, scheme, port, user-info, query or fragment refusal is the same."""
    moved = address.replace(
        "/sites/default/files/migrated/citysec/agenda/", "/sites/default/files/citysec/"
    )
    assert moved != address
    assert script.address_problem(moved) == script.address_problem(address)
    assert script.address_problem(moved) is not None


def test_both_folders_are_selected_together_newest_first(tmp_path):
    """Year-folder agendas join the old folder's and rank by date; Dec0126 is late."""
    site = FakeSite()
    new = [
        YEAR_BASE + f"2026/{stem}.pdf"
        for stem in ("Nov0426", "Dec0126", "Nov1726", "Nov1026")
    ]
    site.index = add_links(*new)
    addresses = script.find_agenda_links(site.index, script.INDEX_URL)
    ordered, counts = script.select_candidates(addresses)
    ids = [item.agenda_id for item in ordered]
    assert ids[:5] == ["Nov1726", "Nov1026", "Nov0426", "Jun1626", "Jun0926"]
    assert "Dec0126" not in ids
    assert counts == {"address_not_allowed": 0, "unparsed_name": 1, "after_cutoff": 2}
    code, run_dir, report = do_run(tmp_path, site)
    assert code == 0
    assert report["outcome"] == "success"
    assert report["counts"]["address_not_allowed"] == 0
    assert report["counts"]["counted"] == 20
    manifest = read_json(run_dir / "manifest.json")
    counted = [row["agenda_id"] for row in manifest["counted"]]
    assert counted == ["Nov1726", "Nov1026", "Nov0426"] + NEWEST_TWENTY[:17]
    assert manifest["counted"][0]["document_address"] == new[2]


def test_refused_addresses_are_counted_and_never_reach_a_clone_file(tmp_path):
    """An off-host, user-info, query or fragment address is counted, not kept."""
    site = FakeSite()
    bad = [
        on_host("example.invalid", "Jun2326"),
        on_host("SYNTHUSER:SYNTHPW@houstontx.gov", "Jun2326"),
        agenda_url("Jun3026") + "?sid=SYNTHSESSION",
        agenda_url("Jun3026") + "#SYNTHFRAGMENT",
    ]
    site.index = add_links(*bad)
    code, _, report = do_run(tmp_path, site)
    assert code != 0
    assert report["counts"]["address_not_allowed"] == 4
    assert "address_not_allowed" in failure_classes(report)
    assert report["counts"]["counted"] == 20
    for data in clone_bytes(tmp_path):
        for word in (b"SYNTHUSER", b"SYNTHPW", b"SYNTHSESSION", b"SYNTHFRAGMENT"):
            assert word not in data
        assert b"example.invalid" not in data
    assert all("?" not in address for address in site.document_requests())


def test_out_dir_inside_the_clone_is_refused(tmp_path):
    """An output folder inside the repository stops the run with no request."""
    site = FakeSite()
    inside = tmp_path / "clone" / "saved"
    code, _, report = do_run(tmp_path, site, out_dir=inside)
    assert code != 0
    assert failure_classes(report) == ["out_dir_inside_clone"]
    assert site.calls == []
    assert not inside.exists()


def test_existing_stamp_folder_is_never_reused(tmp_path):
    """A second run with the same stamp changes nothing and requests nothing."""
    site = FakeSite()
    do_run(tmp_path, site)
    site.calls.clear()
    clone = tmp_path / "clone"
    code = script.run(tmp_path / "out", clone, site, site.sleep, FakeClock())
    assert code != 0
    assert site.calls == []


def test_both_hosts_robots_allow_and_both_are_read_first(tmp_path):
    """Each host's robots.txt is read before any page, and both are saved."""
    site = FakeSite()
    code, _, report = do_run(tmp_path, site)
    assert code == 0
    assert [url for url, _ in site.calls[:2]] == [BARE_ROBOTS, WWW_ROBOTS]
    assert report["robots_status"] == {
        "houstontx.gov": "read",
        "www.houstontx.gov": "read",
    }
    pages = tmp_path / "out" / report["stamp"] / "pages"
    saved = (pages / "robots_houstontx.gov.page").read_bytes()
    assert saved == site.robots[BARE_ROBOTS]
    assert (pages / "robots_www.houstontx.gov.page").exists()


def test_the_bare_hosts_robots_disallows_while_www_allows(tmp_path):
    """The bare host's file is read for the bare host's addresses."""
    site = FakeSite()
    site.robots[BARE_ROBOTS] = read_fixture("agenda_synthetic_robots_disallow.txt")
    code, _, report = do_run(tmp_path, site)
    assert code != 0
    assert failure_classes(report) == ["robots_disallowed"]
    assert report["steps"]["retrieval"] == "not_run"
    assert site.requested(BARE_ROBOTS) == 1
    assert site.requested(WWW_ROBOTS) == 1
    assert site.document_requests() == []


def test_the_www_hosts_robots_is_read_for_the_www_hosts_addresses(tmp_path):
    """A refusal in the www file stops the run before the privacy page."""
    site = FakeSite()
    site.robots[WWW_ROBOTS] = b"User-agent: *\nDisallow: /privacy\n"
    code, _, report = do_run(tmp_path, site)
    assert code != 0
    assert failure_classes(report) == ["robots_disallowed"]
    assert site.requested(script.PRIVACY_URL) == 0
    assert site.requested(script.INDEX_URL) == 0


def test_robots_that_disallows_the_index_stops_before_the_index(tmp_path):
    """No page is requested after a refusal for the index itself."""
    site = FakeSite()
    site.robots[BARE_ROBOTS] = b"User-agent: *\nDisallow: /citysec/\n"
    code, _, report = do_run(tmp_path, site)
    assert code != 0
    assert failure_classes(report) == ["robots_disallowed"]
    assert site.requested(script.INDEX_URL) == 0


@pytest.mark.parametrize("url", [BARE_ROBOTS, WWW_ROBOTS])
@pytest.mark.parametrize("status", [401, 403, 503])
def test_unreadable_robots_stops_the_run(tmp_path, url, status):
    """A robots.txt that is not a plain 'not found' stops the run, naming its host."""
    site = FakeSite()
    error = script.FetchError(f"http_{status}", status)
    site.errors = {url: error}
    code, _, report = do_run(tmp_path, site)
    assert code != 0
    assert failure_classes(report) == ["robots_unreadable"]
    host = url.split("/")[2]
    assert report["failures"][0]["subject"] == host
    assert site.requested(script.INDEX_URL) == 0
    assert site.document_requests() == []


def test_a_robots_request_that_ends_at_another_path_stops_the_run(tmp_path):
    """A 200 page at a path other than /robots.txt is not a robots.txt."""
    site = FakeSite()
    elsewhere = "https://www.houstontx.gov/home"

    def redirected(url, timeout):
        if url == BARE_ROBOTS:
            return script.Response(200, elsewhere, b"<html>SYNTHETIC page</html>")
        return None

    site.override = redirected
    code, _, report = do_run(tmp_path, site)
    assert code != 0
    assert failure_classes(report) == ["robots_unreadable"]
    assert report["failures"][0]["subject"] == "houstontx.gov"
    assert site.requested(script.INDEX_URL) == 0
    assert site.document_requests() == []


def test_missing_robots_is_recorded_and_the_run_goes_on(tmp_path):
    """A plain 'not found' for one host's robots.txt is recorded; the run goes on."""
    site = FakeSite()
    site.errors = {BARE_ROBOTS: script.FetchError("http_404", 404)}
    code, _, report = do_run(tmp_path, site)
    assert code == 0
    assert report["robots_status"] == {
        "houstontx.gov": "not_found",
        "www.houstontx.gov": "read",
    }


def test_missing_terms_page_does_not_stop_the_run(tmp_path):
    """With no terms page the run records the status and saves the privacy page."""
    site = FakeSite()
    code, _, report = do_run(tmp_path, site)
    assert code == 0
    assert report["terms_status"] == "no terms page found; privacy policy saved"
    assert report["terms_pages_checked"] == [script.PRIVACY_URL]
    saved = tmp_path / "out" / report["stamp"] / "pages" / "privacy.page"
    assert saved.read_bytes() == site.privacy


def test_pages_are_saved_byte_for_byte_with_hashes(tmp_path):
    """Each saved page matches its entry in sources.json."""
    site = FakeSite()
    _, run_dir, report = do_run(tmp_path, site)
    stamp = report["stamp"]
    sources_path = run_dir.parent.parent / "L324_sources" / stamp / "sources.json"
    sources = read_json(sources_path)
    assert [entry["file_name"] for entry in sources] == [
        "robots_houstontx.gov.page",
        "robots_www.houstontx.gov.page",
        "privacy.page",
        "index.page",
    ]
    for entry in sources:
        data = (tmp_path / "out" / stamp / "pages" / entry["file_name"]).read_bytes()
        assert script.sha256_hex(data) == entry["sha256"]
        assert len(data) == entry["bytes"]
        assert entry["http_status"] == 200
        assert entry["fetched_at"]


@pytest.mark.parametrize("url", [script.PRIVACY_URL, script.INDEX_URL])
def test_a_missing_page_stops_before_any_agenda(tmp_path, url):
    """No agenda is requested when the privacy page or the index is not saved."""
    site = FakeSite()
    site.errors = {url: script.FetchError("http_404", 404)}
    code, _, report = do_run(tmp_path, site)
    assert code != 0
    assert failure_classes(report) == ["http_404"]
    assert report["steps"]["pages"] == "failure"
    assert site.document_requests() == []


def test_a_host_outside_the_list_is_refused_after_a_redirect(tmp_path):
    """A document whose final address is off the host list stops the run."""
    site = FakeSite()
    elsewhere = "https://example.invalid/Jun1626.pdf"

    def redirected(url, timeout):
        if url == agenda_url("Jun1626"):
            return script.Response(200, elsewhere, make_document("Jun1626"))
        return None

    site.override = redirected
    code, _, report = do_run(tmp_path, site)
    assert code != 0
    assert failure_classes(report) == ["address_not_allowed"]


@pytest.mark.parametrize(
    ("newurl", "expected"),
    [
        ("http://houstontx.gov/x.pdf", "not_https"),
        ("https://example.invalid/x.pdf", "host_not_allowed"),
        ("https://houstontx.gov:8443/x.pdf", "host_not_allowed"),
    ],
)
def test_a_redirect_to_an_unlisted_place_is_refused(newurl, expected):
    """A redirect that leaves HTTPS or the host list is refused."""
    handler = script.HttpsOnlyRedirect()
    with pytest.raises(script.FetchError) as caught:
        handler.redirect_request(None, None, 302, "moved", {}, newurl)
    assert caught.value.failure_class == expected


@pytest.mark.parametrize(
    "elsewhere",
    [
        "https://houstontx.gov/core/Jun1626.pdf",
        agenda_url("Jun1626") + "?sid=SYNTHSESSION",
    ],
)
def test_a_document_redirected_outside_the_agenda_folder_is_refused(
    tmp_path, elsewhere
):
    """A same-host final address outside the agenda folder stops the run."""
    site = FakeSite()

    def redirected(url, timeout):
        if url == agenda_url("Jun1626"):
            return script.Response(200, elsewhere, make_document("Jun1626"))
        return None

    site.override = redirected
    code, _, report = do_run(tmp_path, site)
    assert code != 0
    assert failure_classes(report) == ["address_not_allowed"]
    assert report["steps"]["retrieval"] == "failure"
    stamp_dir = tmp_path / "out" / report["stamp"]
    assert not (stamp_dir / "pdf").exists()
    for data in clone_bytes(tmp_path):
        assert b"SYNTHSESSION" not in data


@pytest.mark.parametrize(
    ("requested", "final"),
    [
        (script.PRIVACY_URL, "https://www.houstontx.gov/core/privacy"),
        (script.INDEX_URL, "https://houstontx.gov/core/agendaindex"),
        (agenda_url("Jun1626"), AGENDA_BASE + "blocked/Jun1626.pdf"),
    ],
)
def test_a_final_address_that_robots_disallows_stops_the_run(
    tmp_path, requested, final
):
    """A page or document whose final address robots.txt disallows stops the run."""
    site = FakeSite()
    blocked = "/sites/default/files/migrated/citysec/agenda/2026/blocked/"
    site.robots[BARE_ROBOTS] += f"Disallow: {blocked}\n".encode()
    bodies = {
        script.PRIVACY_URL: site.privacy,
        script.INDEX_URL: site.index,
        agenda_url("Jun1626"): make_document("Jun1626"),
    }

    def redirected(url, timeout):
        if url == requested:
            return script.Response(200, final, bodies[url])
        return None

    site.override = redirected
    code, _, report = do_run(tmp_path, site)
    assert code != 0
    assert failure_classes(report) == ["robots_disallowed"]
    assert report["failures"][0]["subject"] == final
    is_document = requested.endswith(".pdf")
    assert site.document_requests() == ([requested] if is_document else [])
    assert not (tmp_path / "out" / report["stamp"] / "pdf").exists()


@pytest.mark.parametrize("suffix", ["?sid=SYNTHSESSION", "#SYNTHFRAGMENT"])
@pytest.mark.parametrize(
    ("requested", "expected"),
    [
        (BARE_ROBOTS, "robots_unreadable"),
        (script.PRIVACY_URL, "page_not_usable"),
        (script.INDEX_URL, "page_not_usable"),
    ],
)
def test_a_page_whose_final_address_has_a_query_or_fragment_is_refused(
    tmp_path, requested, expected, suffix
):
    """A robots, privacy or index page ending at a query or fragment stops the run."""
    site = FakeSite()

    def redirected(url, timeout):
        if url == requested:
            pages = {
                BARE_ROBOTS: site.robots[BARE_ROBOTS],
                script.PRIVACY_URL: site.privacy,
                script.INDEX_URL: site.index,
            }
            return script.Response(200, requested + suffix, pages[url])
        return None

    site.override = redirected
    code, run_dir, report = do_run(tmp_path, site)
    assert code != 0
    assert failure_classes(report) == [expected]
    assert site.document_requests() == []
    sources_path = run_dir.parent.parent / "L324_sources" / report["stamp"]
    sources_path = sources_path / "sources.json"
    if sources_path.exists():
        text = sources_path.read_text(encoding="utf-8")
        assert "?" not in text
        assert "#" not in text
    for data in clone_bytes(tmp_path):
        assert b"SYNTHSESSION" not in data
        assert b"SYNTHFRAGMENT" not in data


@pytest.mark.parametrize(
    ("requested", "name", "final"),
    [
        (
            script.PRIVACY_URL,
            "privacy",
            "https://www.houstontx.gov/core/privacy?sid=SYNTHSESSION",
        ),
        (
            script.INDEX_URL,
            "index",
            "https://houstontx.gov/core/agendaindex?sid=SYNTHSESSION",
        ),
    ],
)
def test_a_query_is_refused_before_robots_names_the_page(
    tmp_path, requested, name, final
):
    """A disallowed final address with a query stops before robots names it."""
    site = FakeSite()
    for robots in site.robots.values():
        assert b"Disallow: /core/" in robots
    bodies = {script.PRIVACY_URL: site.privacy, script.INDEX_URL: site.index}

    def redirected(url, timeout):
        if url == requested:
            return script.Response(200, final, bodies[url])
        return None

    site.override = redirected
    code, run_dir, report = do_run(tmp_path, site)
    assert code != 0
    assert failure_classes(report) == ["page_not_usable"]
    assert report["failures"][0]["subject"] == name
    assert site.document_requests() == []
    stamp = report["stamp"]
    sources = run_dir.parent.parent / "L324_sources" / stamp / "sources.json"
    written = [run_dir / "run_report.json", sources]
    out_stamp = tmp_path / "out" / stamp
    written += [path for path in out_stamp.rglob("*") if path.is_file()]
    for path in written:
        assert b"SYNTHSESSION" not in path.read_bytes()
    for data in clone_bytes(tmp_path):
        assert b"SYNTHSESSION" not in data


@pytest.mark.parametrize("suffix", ["?sid=SYNTHSESSION", "#SYNTHFRAGMENT"])
def test_the_www_robots_with_a_query_or_fragment_is_refused(tmp_path, suffix):
    """The www host's robots.txt ending at a query or fragment stops the run."""
    site = FakeSite()

    def redirected(url, timeout):
        if url == WWW_ROBOTS:
            return script.Response(200, WWW_ROBOTS + suffix, site.robots[url])
        return None

    site.override = redirected
    code, _, report = do_run(tmp_path, site)
    assert code != 0
    assert failure_classes(report) == ["robots_unreadable"]
    assert report["failures"][0]["subject"] == "www.houstontx.gov"
    for data in clone_bytes(tmp_path):
        assert b"SYNTHSESSION" not in data
        assert b"SYNTHFRAGMENT" not in data


@pytest.mark.parametrize(
    ("error", "expected", "attempts"),
    [
        (("timeout", None), "timeout", 3),
        (("network_error", None), "network_error", 3),
        (("http_401", 401), "http_401", 1),
        (("http_403", 403), "http_403", 1),
        (("http_404", 404), "http_404", 1),
        (("http_429", 429), "http_429", 3),
        (("http_503", 503), "http_503", 3),
    ],
)
def test_download_errors_are_failures(tmp_path, error, expected, attempts):
    """A named error is retried only by the rule, and is never shown as success."""
    site = FakeSite()
    site.errors = {agenda_url("Jun1626"): script.FetchError(*error)}
    code, _, report = do_run(tmp_path, site)
    assert code != 0
    assert failure_classes(report) == [expected]
    assert site.requested(agenda_url("Jun1626")) == attempts
    assert report["steps"]["retrieval"] == "failure"


def test_a_retried_request_can_succeed(tmp_path):
    """HTTP 429 once, then a document: the run succeeds after one retry."""
    site = FakeSite()
    seen = []

    def busy_once(url, timeout):
        if url == agenda_url("Jun1626"):
            seen.append(url)
            if len(seen) == 1:
                raise script.FetchError("http_429", 429)
        return None

    site.override = busy_once
    code, _, _ = do_run(tmp_path, site)
    assert code == 0
    assert len(seen) == 2


@pytest.mark.parametrize(
    ("failure_class", "status", "expected"),
    [
        ("timeout", None, True),
        ("network_error", None, True),
        ("incomplete_response", None, True),
        ("http_429", 429, True),
        ("http_500", 500, True),
        ("http_503", 503, True),
        ("http_401", 401, False),
        ("http_403", 403, False),
        ("http_404", 404, False),
        ("not_https", None, False),
        ("response_too_large", 200, False),
    ],
)
def test_the_retry_rule(failure_class, status, expected):
    """The rule is that of validate_legistar.py's is_retryable."""
    error = script.FetchError(failure_class, status)
    assert script.is_retryable(error) is expected


class FakeReply:
    """A substitute reply for the real transport."""

    status = 200

    def __init__(self, size, unread=None):
        """Hold a body of the given size, and the bytes still unread."""
        self.size = size
        self.length = unread

    def __enter__(self):
        """Open the reply."""
        return self

    def __exit__(self, *arguments):
        """Close the reply."""
        return False

    def read(self, count):
        """Return at most ``count`` bytes of the body."""
        return b"x" * min(count, self.size)

    def geturl(self):
        """Return an allowed address."""
        return "https://houstontx.gov/x.pdf"


def test_a_response_over_the_size_cap_is_refused(monkeypatch):
    """A body longer than the cap is a named failure."""
    monkeypatch.setattr(script, "MAX_BODY_BYTES", 10)

    class Opener:
        """A substitute opener."""

        def open(self, request, timeout):
            """Return a reply that is too long."""
            return FakeReply(100)

    monkeypatch.setattr(script, "build_opener", Opener)
    with pytest.raises(script.FetchError) as caught:
        script.urllib_transport("https://houstontx.gov/x.pdf", 1)
    assert caught.value.failure_class == "response_too_large"


def test_a_reply_cut_short_is_incomplete(monkeypatch):
    """A reply that leaves bytes unread is an incomplete response."""

    class Opener:
        """A substitute opener."""

        def open(self, request, timeout):
            """Return a reply with bytes still unread."""
            return FakeReply(3, unread=5)

    monkeypatch.setattr(script, "build_opener", Opener)
    with pytest.raises(script.FetchError) as caught:
        script.urllib_transport("https://houstontx.gov/x.pdf", 1)
    assert caught.value.failure_class == "incomplete_response"


def test_a_redirect_to_an_allowed_host_is_followed_after_a_pause(monkeypatch):
    """A redirect from the bare host to www is followed, after the usual pause."""
    pauses = []
    monkeypatch.setattr(script.time, "sleep", pauses.append)
    request = script.build_request("https://houstontx.gov/a.pdf")
    target = "https://www.houstontx.gov/a.pdf"
    handler = script.HttpsOnlyRedirect()
    followed = handler.redirect_request(request, None, 302, "moved", {}, target)
    assert followed.full_url == target
    assert pauses == [script.PAUSE_SECONDS]


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (TimeoutError(), "timeout"),
        (urllib.error.URLError(TimeoutError()), "timeout"),
        (urllib.error.URLError("SYNTHETIC"), "network_error"),
        (ConnectionResetError(), "network_error"),
    ],
)
def test_transport_names_each_failure(monkeypatch, raised, expected):
    """The real transport maps each error to its failure class."""

    class Opener:
        """A substitute opener."""

        def open(self, request, timeout):
            """Raise the error under test."""
            raise raised

    monkeypatch.setattr(script, "build_opener", Opener)
    with pytest.raises(script.FetchError) as caught:
        script.urllib_transport("https://houstontx.gov/x.pdf", 1)
    assert caught.value.failure_class == expected


def test_only_https_is_requested():
    """A plain HTTP address is refused before any request."""
    with pytest.raises(script.FetchError) as caught:
        script.urllib_transport("http://houstontx.gov/x.pdf", 1)
    assert caught.value.failure_class == "not_https"


def test_fewer_than_twenty_listed_stops_before_any_download(tmp_path):
    """With 19 usable agendas on the index, no document is requested."""
    site = FakeSite()
    site.index = trim_index(19)
    code, _, report = do_run(tmp_path, site)
    assert code != 0
    assert failure_classes(report) == ["fewer_than_20_listed"]
    assert report["counts"]["selected"] == 19
    assert site.document_requests() == []


def test_scanned_agendas_are_listed_and_the_next_is_taken(tmp_path):
    """Three scanned agendas are listed, not counted, and replaced by older ones."""
    site = FakeSite()
    scanned = NEWEST_TWENTY[:3]
    site.documents = {stem: make_document(stem, "SCANNED") for stem in scanned}
    code, run_dir, report = do_run(tmp_path, site)
    assert code == 0
    manifest = read_json(run_dir / "manifest.json")
    assert [row["agenda_id"] for row in manifest["needs_ocr"]] == scanned
    assert {row["class"] for row in manifest["needs_ocr"]} == {"needs_ocr"}
    assert {row["text_sha256"] for row in manifest["needs_ocr"]} == {None}
    counted = [row["agenda_id"] for row in manifest["counted"]]
    assert len(counted) == 20
    assert not set(counted) & set(scanned)
    assert report["counts"]["needs_ocr"] == 3
    assert report["counts"]["attempted"] == 23
    stamp_dir = tmp_path / "out" / report["stamp"]
    assert not (stamp_dir / "text" / "Jun1626.txt").exists()


def test_fewer_than_twenty_countable_is_a_failure(tmp_path):
    """Five scanned agendas leave 19 of 24: the run fails and names why."""
    site = FakeSite()
    site.documents = {
        stem: make_document(stem, "SCANNED") for stem in NEWEST_TWENTY[:5]
    }
    code, run_dir, report = do_run(tmp_path, site)
    assert code != 0
    assert failure_classes(report) == ["fewer_than_20_counted"]
    assert report["counts"]["counted"] == 19
    assert len(read_json(run_dir / "manifest.json")["needs_ocr"]) == 5


def test_an_unreadable_pdf_stays_among_the_twenty(tmp_path):
    """A failed extraction on a PDF is counted, with a class that says so."""
    site = FakeSite()
    site.documents = {"Jun1626": make_document("Jun1626", "CORRUPT")}
    code, run_dir, report = do_run(tmp_path, site)
    assert code == 0
    manifest = read_json(run_dir / "manifest.json")
    first = manifest["counted"][0]
    assert first["agenda_id"] == "Jun1626"
    assert first["class"] == "extraction_failed"
    assert first["text_sha256"] is None
    assert len(manifest["counted"]) == 20
    assert report["counts"]["extraction_failed"] == 1
    stamp_dir = tmp_path / "out" / report["stamp"]
    assert (stamp_dir / "text" / "Jun1626.txt").read_bytes() == b""


def test_a_successful_run_notes_its_unreadable_agendas(tmp_path, capsys):
    """The run level says how many counted agendas have no readable text."""
    site = FakeSite()
    site.documents = {
        stem: make_document(stem, "CORRUPT") for stem in NEWEST_TWENTY[:2]
    }
    code, _, report = do_run(tmp_path, site)
    assert code == 0
    assert report["outcome"] == "success"
    assert report["counts"]["extraction_failed"] == 2
    assert report["notes"] == [
        "extraction_failed: 2 counted agendas have no readable text"
    ]
    error = capsys.readouterr().err
    assert "NOTE step=retrieval class=extraction_failed count=2\n" in error


def test_a_run_that_reads_every_agenda_has_no_note(tmp_path, capsys):
    """No note and no NOTE line when no extraction failed."""
    _, _, report = do_run(tmp_path, FakeSite())
    assert report["notes"] == []
    assert "NOTE" not in capsys.readouterr().err


def test_a_stopped_run_still_notes_an_unreadable_agenda(tmp_path):
    """The note is kept when a later download ends the run."""
    site = FakeSite()
    site.documents = {"Jun1626": make_document("Jun1626", "CORRUPT")}
    site.errors = {agenda_url("Jun0926"): script.FetchError("http_404", 404)}
    code, _, report = do_run(tmp_path, site)
    assert code != 0
    assert report["notes"] == [
        "extraction_failed: 1 counted agendas have no readable text"
    ]


def test_a_missing_library_is_a_named_failure(tmp_path):
    """If the extraction library is missing, the run stops and says so."""
    site = FakeSite()

    def missing(data):
        raise script.ExtractionUnavailableError("pypdf_missing")

    clone = tmp_path / "clone"
    clone.mkdir()
    code = script.run(tmp_path / "out", clone, site, site.sleep, FakeClock(), missing)
    run_dirs = list((clone / "docs" / "data" / "L324_run").iterdir())
    report = read_json(run_dirs[0] / "run_report.json")
    assert code != 0
    assert failure_classes(report) == ["pypdf_missing"]


@pytest.mark.parametrize(
    ("extractor", "expected_class", "expected_text"),
    [
        (lambda data: "SYNTHETIC words", "text", "SYNTHETIC words"),
        (lambda data: "  \n ", "needs_ocr", ""),
    ],
)
def test_classification(extractor, expected_class, expected_text):
    """Text is 'text'; no text at all is 'needs_ocr'."""
    kind, text = script.classify_document(b"%PDF SYNTHETIC", extractor)
    assert (kind, text) == (expected_class, expected_text)


def test_classification_of_an_unreadable_pdf():
    """A PDF the extractor cannot read is 'extraction_failed'."""

    def broken(data):
        raise script.ExtractionError("unreadable")

    assert script.classify_document(b"%PDF", broken) == ("extraction_failed", "")


def run_twice(tmp_path, change=None):
    """Make two runs an hour apart; the second may serve a changed document."""
    first = FakeSite()
    do_run(tmp_path, first, out_dir=tmp_path / "out1")
    second = FakeSite()
    if change:
        second.documents = change
    later = datetime(2030, 1, 1, 1, tzinfo=timezone.utc)
    do_run(tmp_path, second, out_dir=tmp_path / "out2", start=later)
    base = tmp_path / "clone" / "docs" / "data" / "L324_run"
    stamps = sorted(path.name for path in base.iterdir() if path.is_dir())
    assert len(stamps) == 2
    return tmp_path / "clone", stamps


def test_comparison_of_equal_runs(tmp_path):
    """Two runs with the same documents compare equal and exit 0."""
    clone, (first, second) = run_twice(tmp_path)
    assert script.compare_runs(clone, first, second) == 0
    result = read_json(result_path(clone, first, second))
    assert result["ids_equal"] is True
    assert result["hashes_equal"] is True
    assert result["differing_ids"] == []
    assert result["document_count_a"] == 20 == result["document_count_b"]


def test_comparison_of_unequal_hashes(tmp_path):
    """A document that changed between runs is named and the exit code is 1."""
    change = {"Mar1026": make_document("Mar1026", "CHANGED")}
    clone, (first, second) = run_twice(tmp_path, change)
    assert script.compare_runs(clone, first, second) == 1
    result = read_json(result_path(clone, first, second))
    assert result["ids_equal"] is True
    assert result["hashes_equal"] is False
    assert result["differing_ids"] == ["Mar1026"]


def test_comparison_refuses_a_bad_stamp_and_an_existing_result(tmp_path, capsys):
    """A stamp that is not a stamp, or a result that exists, is refused."""
    clone, (first, second) = run_twice(tmp_path)
    capsys.readouterr()
    assert script.compare_runs(clone, "../x", second) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "bad_stamp" in captured.err
    assert script.compare_runs(clone, first, second) == 0
    assert script.compare_runs(clone, first, second) == 1


def test_comparison_makes_no_request(tmp_path, monkeypatch):
    """The comparison reads manifests only and never builds an opener."""
    clone, (first, second) = run_twice(tmp_path)

    def refuse_opener():
        """Fail if the comparison tries to open a connection."""
        raise AssertionError("the comparison tried to open a connection")

    monkeypatch.setattr(script, "build_opener", refuse_opener)
    assert script.compare_runs(clone, first, second) == 0


def test_main_runs_the_comparison(tmp_path, monkeypatch):
    """The command line with --compare reads the clone beside the script."""
    clone, (first, second) = run_twice(tmp_path)
    fake_script = clone / "connectors" / "validate_agenda_source.py"
    monkeypatch.setattr(script, "__file__", str(fake_script))
    arguments = ["--out-dir", str(tmp_path / "out"), "--compare", first, second]
    assert script.main(arguments) == 0
    assert result_path(clone, first, second).exists()


def test_retrieved_at_is_the_first_send_time(tmp_path):
    """A row's retrieval time is the clock reading taken before its first attempt."""
    site = FakeSite()
    clock = FakeClock()
    sent = {}

    def note(url, timeout):
        sent.setdefault(url, clock.moment)

    site.override = note
    _, run_dir, _ = do_run(tmp_path, site, clock=clock)
    manifest = read_json(run_dir / "manifest.json")
    for row in manifest["counted"]:
        expected = script.iso_time(sent[row["document_address"]])
        assert row["retrieved_at"] == expected


def test_a_retried_document_keeps_its_first_send_time(tmp_path):
    """After HTTP 429 once, the row's time is that of the first attempt."""
    site = FakeSite()
    clock = FakeClock()
    sent = []
    target = agenda_url("Jun1626")

    def busy_once(url, timeout):
        if url == target:
            sent.append(clock.moment)
            if len(sent) == 1:
                raise script.FetchError("http_429", 429)

    def pause(seconds):
        """Let the pause move the shared clock, as a real pause would."""
        clock.moment += timedelta(seconds=seconds)

    site.override = busy_once
    site.sleep = pause
    _, run_dir, _ = do_run(tmp_path, site, clock=clock)
    first = read_json(run_dir / "manifest.json")["counted"][0]
    assert first["agenda_id"] == "Jun1626"
    assert len(sent) == 2
    assert sent[0] != sent[1]
    assert first["retrieved_at"] == script.iso_time(sent[0])


def test_no_token_on_any_request(tmp_path):
    """The built request has only the client name and the accept header."""
    request = script.build_request(script.INDEX_URL)
    headers = {name.lower() for name, _ in request.header_items()}
    assert headers == {"user-agent", "accept"}
    assert request.get_header("User-agent") == script.USER_AGENT
    site = FakeSite()
    do_run(tmp_path, site)
    for url, _ in site.calls:
        assert "token" not in url.lower()
        assert "?" not in url


def test_script_reads_no_environment_variable_or_key_file():
    """The source has no call that reads the environment or a key file."""
    text = SCRIPT.read_text(encoding="utf-8")
    for word in ("os.environ", "getenv", "netrc", "Authorization", "Cookie"):
        assert word not in text


def test_opener_uses_no_proxy_or_login_handler():
    """No proxy from the environment and no authentication handler is used."""
    handlers = script.build_opener().handlers
    for handler in handlers:
        if isinstance(handler, urllib.request.ProxyHandler):
            assert handler.proxies == {}
    assert not any("Auth" in type(handler).__name__ for handler in handlers)


def test_pypdf_is_imported_only_inside_the_extraction_function():
    """No import of pypdf stands at the top of the script."""
    lines = SCRIPT.read_text(encoding="utf-8").splitlines()
    imports = [line for line in lines if "import pypdf" in line]
    assert imports == ["        import pypdf"]
    assert not any(line.startswith(("import pypdf", "from pypdf")) for line in lines)


def test_pause_before_every_request_but_the_first(tmp_path):
    """Requests are separated by a pause of at least one second."""
    site = FakeSite()
    do_run(tmp_path, site)
    assert len(site.sleeps) == len(site.calls) - 1
    assert min(site.sleeps) >= 1


def test_committed_outputs_hold_no_agenda_content(tmp_path):
    """Nothing in the clone carries a document, its text or a saved page."""
    site = FakeSite()
    _, _, report = do_run(tmp_path, site)
    assert report["outcome"] == "success"
    for data in clone_bytes(tmp_path):
        assert b"SYNTHETIC" not in data
        assert b"%PDF" not in data
    stamp_dir = tmp_path / "out" / report["stamp"]
    assert stamp_dir.exists()


def test_report_is_written_after_an_unexpected_error(tmp_path):
    """The report is written even when the code itself fails."""
    site = FakeSite()

    def broken(url, timeout):
        raise RuntimeError("SYNTHETIC detail")

    site.override = broken
    code, _, report = do_run(tmp_path, site)
    assert code != 0
    assert failure_classes(report) == ["internal_error:RuntimeError"]
