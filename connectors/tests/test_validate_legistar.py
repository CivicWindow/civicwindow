"""Offline tests for the Legistar source validation script.

Every response here is made up and follows the script's assumed shape, so a
pass shows behavior against that shape only. It shows nothing about the real
service. Any real network connection fails the test.
"""

import importlib.util
import io
import json
import socket
import sys
import urllib.error
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

CONNECTORS = Path(__file__).resolve().parent.parent
SCRIPT = CONNECTORS / "validate_legistar.py"
FIXTURES = CONNECTORS / "fixtures"


def load_script():
    """Import the script from its file."""
    spec = importlib.util.spec_from_file_location("validate_legistar", SCRIPT)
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


def load_fixture(name):
    """Read one synthetic fixture."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_matters(count, first=9000001):
    """Make synthetic matters from the fixture's first record."""
    template = load_fixture("legistar_synthetic_matters.json")[0]
    return [dict(template, MatterId=first + index) for index in range(count)]


class FakeClock:
    """A clock that moves one second at each reading."""

    def __init__(self):
        """Start at a fixed time."""
        self.moment = datetime(2030, 1, 1, tzinfo=timezone.utc)

    def __call__(self):
        """Return the next time."""
        self.moment += timedelta(seconds=1)
        return self.moment


class FakeSource:
    """A substitute transport that serves synthetic responses."""

    def __init__(self):
        """Start with every candidate answering and sixty matters."""
        self.calls = []
        self.sleeps = []
        self.probe_errors = {}
        self.matters = {}
        self.page_errors = {}
        self.help_page = b'<a href="/terms-page">Terms of use</a>'
        self.failure_case_error = script.FetchError("timeout")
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
        if timeout == script.FAILURE_TIMEOUT_SECONDS:
            if self.failure_case_error:
                raise self.failure_case_error
            return self.respond(url, b"[]")
        if url in self.page_errors:
            raise self.page_errors[url]
        if url == script.HELP_URL:
            return self.respond(url, self.help_page)
        if url == script.EXAMPLES_URL:
            return self.respond(url, b"<p>SYNTHETIC usage notes</p>")
        parts = urllib.parse.urlsplit(url)
        if parts.netloc != "webapi.legistar.com" or "terms" in parts.path:
            return self.respond(url, b"<p>SYNTHETIC page</p>")
        pieces = parts.path.strip("/").split("/")
        client, resource = pieces[1], pieces[2]
        if resource == "bodies":
            if client in self.probe_errors:
                raise self.probe_errors[client]
            bodies = load_fixture("legistar_synthetic_bodies.json")
            return self.respond(url, json.dumps(bodies).encode())
        matters = self.matters.get(client, make_matters(60))
        if len(pieces) == 4:
            found = [m for m in matters if str(m["MatterId"]) == pieces[3]]
            return self.respond(url, json.dumps(found[0]).encode())
        query = urllib.parse.parse_qs(parts.query)
        skip = int(query["$skip"][0])
        top = int(query["$top"][0])
        page = matters[skip : skip + top]
        return self.respond(url, json.dumps(page).encode())


def do_run(tmp_path, source, pages_dir=None, **options):
    """Run the script against a substitute source in a temporary tree."""
    clone = tmp_path / "clone"
    clone.mkdir(exist_ok=True)
    pages = pages_dir or tmp_path / "pages"
    code = script.run(pages, clone, source, source.sleep, FakeClock(), **options)
    run_dirs = list((clone / "docs" / "data" / "L323_run").iterdir())
    assert len(run_dirs) == 1
    report = read_json(run_dirs[0] / "run_report.json")
    return code, run_dirs[0], report


def read_json(path):
    """Read a JSON output."""
    return json.loads(path.read_text(encoding="utf-8"))


def failure_classes(report):
    """List the failure classes of a report."""
    return [failure["failure_class"] for failure in report["failures"]]


def matter_calls(source):
    """List the requests made for matters."""
    return [url for url, _ in source.calls if "/matters" in url]


def test_success_stores_four_fields_and_exits_zero(tmp_path):
    """A full run succeeds and stores only the four fields."""
    source = FakeSource()
    code, run_dir, report = do_run(tmp_path, source)
    assert code == 0
    assert report["outcome"] == "success"
    assert report["chosen_cities"] == ["madison", "seattle"]
    for client in report["chosen_cities"]:
        for name in ("run1", "run2"):
            folder = run_dir / client / name
            lines = (folder / "matters.jsonl").read_text("utf-8").splitlines()
            records = [json.loads(line) for line in lines]
            assert len(records) == 50
            for record in records:
                assert set(record) == {
                    "municipality",
                    "source_id",
                    "source_link",
                    "retrieved_at",
                }
                assert all(record.values())
            assert len({record["source_id"] for record in records}) == 50
        assert report["cities"][client]["id_sets_equal"] is True
        assert report["cities"][client]["link_check"]["result"] == "same_matter"
    assert report["steps"]["failure_case"] == "success"


def test_probe_asks_all_in_order_and_picks_first_two(tmp_path):
    """All 11 are probed in order; the first two that qualify are chosen."""
    source = FakeSource()
    source.probe_errors = {
        "madison": script.FetchError("http_401", 401),
        "atlantaga": script.FetchError("http_403", 403),
    }
    _, run_dir, report = do_run(tmp_path, source)
    entries = read_json(run_dir / "probe.json")
    assert [entry["client"] for entry in entries] == [
        "madison",
        "seattle",
        "atlantaga",
        "charlottenc",
        "wake",
        "austintexas",
        "occompt",
        "harriscountytx",
        "houstonisd",
        "miamidade",
        "seminolecountyfl",
    ]
    assert report["chosen_cities"] == ["seattle", "charlottenc"]
    assert entries[0]["failure_class"] == "http_401"
    assert entries[0]["status"] == 401
    assert entries[2]["failure_class"] == "http_403"
    probes = [url for url, _ in source.calls if "/bodies" in url]
    assert len(probes) == 11
    for url, _ in source.calls:
        lowered = url.lower()
        assert "washington" not in lowered


def test_fewer_than_two_qualify_stops_the_run(tmp_path):
    """With one qualifying candidate nothing more is requested."""
    source = FakeSource()
    source.probe_errors = {
        client: script.FetchError("http_403", 403)
        for client, _ in script.CANDIDATES[1:]
    }
    code, _, report = do_run(tmp_path, source)
    assert code != 0
    assert failure_classes(report) == ["fewer_than_two_qualify"]
    assert len(source.calls) == 11


@pytest.mark.parametrize(
    "url",
    [
        script.HELP_URL,
        "https://webapi.legistar.com/terms-page",
        "https://seattle.legistar.com/",
    ],
)
def test_missing_page_stops_before_retrieval(tmp_path, url):
    """No matter is requested when a source page is not saved."""
    source = FakeSource()
    source.page_errors = {url: script.FetchError("http_404", 404)}
    code, _, report = do_run(tmp_path, source)
    assert code != 0
    assert report["steps"]["pages"] == "failure"
    assert report["steps"]["retrieval"] == "not_run"
    assert matter_calls(source) == []


NO_TERMS_HELP_PAGE = b"<a href='/about'>About</a>"


def test_two_terms_links_stop_the_run(tmp_path):
    """Two terms links stop the run and both are recorded."""
    source = FakeSource()
    source.help_page = b"<a href='/a'>Terms</a><a href='/b'>More terms</a>"
    code, _, report = do_run(tmp_path, source)
    assert code != 0
    assert failure_classes(report) == ["terms_link_not_unique"]
    assert len(report["terms_links_found"]) == 2
    assert matter_calls(source) == []


def test_no_terms_link_is_recorded_and_the_run_goes_on(tmp_path):
    """With no terms link the run records that, with its evidence, and goes on."""
    source = FakeSource()
    source.help_page = NO_TERMS_HELP_PAGE
    code, _, report = do_run(tmp_path, source)
    assert code == 0
    assert report["outcome"] == "success"
    assert report["terms_status"] == "no terms of use found"
    assert report["terms_links_found"] == []
    assert report["terms_evidence"] == (
        "PM planner read read_legistar_terms.md sha256 "
        "d5cb08eeedfe38593a5fc1f06bc8156ae28a06ea65f6e6c994ac7bda5597c811"
    )
    assert report["steps"]["retrieval"] == "success"
    assert matter_calls(source)


def test_examples_page_is_saved_and_hashed(tmp_path):
    """The usage-notes page is fetched once, saved as served and listed."""
    source = FakeSource()
    source.help_page = NO_TERMS_HELP_PAGE
    _, run_dir, report = do_run(tmp_path, source)
    stamp = report["stamp"]
    sources = read_json(run_dir.parent.parent / "L323_sources" / stamp / "sources.json")
    assert [entry["file_name"] for entry in sources] == [
        "help.page",
        "examples.page",
        "site_madison.page",
        "site_seattle.page",
    ]
    entry = sources[1]
    data = (tmp_path / "pages" / stamp / "pages" / "examples.page").read_bytes()
    assert data == b"<p>SYNTHETIC usage notes</p>"
    assert entry["requested_url"] == "https://webapi.legistar.com/Home/Examples"
    assert entry["final_url"] == entry["requested_url"]
    assert entry["fetched_at"]
    assert entry["http_status"] == 200
    assert entry["bytes"] == len(data)
    assert entry["sha256"] == script.sha256_hex(data)
    assert [url for url, _ in source.calls].count(script.EXAMPLES_URL) == 1


def test_missing_examples_page_stops_before_retrieval(tmp_path):
    """No matter is requested when the usage-notes page is not saved."""
    source = FakeSource()
    source.help_page = NO_TERMS_HELP_PAGE
    source.page_errors = {script.EXAMPLES_URL: script.FetchError("http_404", 404)}
    code, _, report = do_run(tmp_path, source)
    assert code != 0
    assert report["failures"] == [
        {"step": "page:examples", "city": None, "failure_class": "http_404"}
    ]
    assert report["steps"]["pages"] == "failure"
    assert report["steps"]["retrieval"] == "not_run"
    assert matter_calls(source) == []


def test_pages_are_saved_byte_for_byte_with_hashes(tmp_path):
    """Each saved page matches its entry in sources.json."""
    source = FakeSource()
    _, run_dir, report = do_run(tmp_path, source)
    stamp = report["stamp"]
    sources = read_json(run_dir.parent.parent / "L323_sources" / stamp / "sources.json")
    assert len(sources) == 4
    for entry in sources:
        data = (tmp_path / "pages" / stamp / "pages" / entry["file_name"]).read_bytes()
        assert script.sha256_hex(data) == entry["sha256"]
        assert len(data) == entry["bytes"]


def test_fewer_than_fifty_is_a_failure(tmp_path):
    """A city with 49 matters fails and no third city is tried."""
    source = FakeSource()
    source.matters["madison"] = make_matters(49)
    code, run_dir, report = do_run(tmp_path, source)
    assert code != 0
    assert failure_classes(report) == ["fewer_than_50"]
    summary = read_json(run_dir / "madison" / "run1" / "run_summary.json")
    assert summary["outcome"] == "failure"
    assert summary["record_count"] == 49
    assert not (run_dir / "madison" / "run1" / "ids.txt").exists()
    assert all("/madison/" in url for url in matter_calls(source))


def test_short_pages_are_followed_by_paging(tmp_path):
    """A server that returns ten per page is paged until fifty."""
    source = FakeSource()
    matters = make_matters(60)

    def ten_per_page(url, timeout):
        if "/matters?" in url and timeout != script.FAILURE_TIMEOUT_SECONDS:
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            skip = int(query["$skip"][0])
            page = matters[skip : skip + min(10, int(query["$top"][0]))]
            return source.respond(url, json.dumps(page).encode())
        return None

    source.override = ten_per_page
    code, _, _ = do_run(tmp_path, source)
    assert code == 0


def test_differing_id_sets_are_reported_not_trimmed(tmp_path):
    """Two runs with different IDs make the run fail and count the difference."""
    source = FakeSource()
    seen = []

    def shift_second_run(url, timeout):
        if "/madison/matters?" in url and timeout != script.FAILURE_TIMEOUT_SECONDS:
            seen.append(url)
            first = 9000001 if len(seen) == 1 else 9000002
            page = make_matters(50, first=first)
            return source.respond(url, json.dumps(page).encode())
        return None

    source.override = shift_second_run
    code, _, report = do_run(tmp_path, source)
    assert code != 0
    city = report["cities"]["madison"]
    assert city["id_sets_equal"] is False
    assert city["differing_id_count"] == 2
    assert city["differing_ids"] == ["9000001", "9000051"]
    assert "id_sets_differ" in failure_classes(report)


@pytest.mark.parametrize(
    ("error", "expected", "attempts"),
    [
        (("timeout", None), "timeout", 3),
        (("http_401", 401), "http_401", 1),
        (("http_403", 403), "http_403", 1),
        (("http_503", 503), "http_503", 3),
    ],
)
def test_retrieval_errors_are_failures(tmp_path, error, expected, attempts):
    """A timeout or an error status is never shown as success or as empty."""
    source = FakeSource()

    def fail_matters(url, timeout):
        if "/matters?" in url:
            raise script.FetchError(*error)
        return None

    source.override = fail_matters
    code, run_dir, report = do_run(tmp_path, source)
    assert code != 0
    assert failure_classes(report) == [expected]
    assert len(matter_calls(source)) == attempts
    summary = read_json(run_dir / "madison" / "run1" / "run_summary.json")
    assert summary["outcome"] == "failure"
    assert summary["failure_class"] == expected


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (b"<html>not json</html>", "bad_data"),
        (b'{"MatterId": 1}', "unexpected_shape"),
        (b'[{"MatterTitle": "SYNTHETIC"}]', "missing_field"),
        (b'[{"MatterId": "9000001"}]', "unexpected_shape"),
        (b'[{"MatterId": 2}, {"MatterId": 2}]', "duplicate_ids"),
        (b'[{"MatterId": 2}, {"MatterId": 1}]', "order_violation"),
        (b"[]", "fewer_than_50"),
    ],
)
def test_bad_responses_fail_closed(tmp_path, body, expected):
    """Bad data, a missing field or another shape is a named failure."""
    source = FakeSource()

    def bad_matters(url, timeout):
        if "/matters?" in url:
            return source.respond(url, body)
        return None

    source.override = bad_matters
    code, _, report = do_run(tmp_path, source)
    assert code != 0
    assert failure_classes(report) == [expected]


def test_link_to_another_matter_is_a_failure(tmp_path):
    """A stored link must lead to the same matter."""
    source = FakeSource()

    def wrong_matter(url, timeout):
        if "/matters/" in url:
            return source.respond(url, b'{"MatterId": 1}')
        return None

    source.override = wrong_matter
    code, _, report = do_run(tmp_path, source)
    assert code != 0
    assert failure_classes(report) == ["link_mismatch", "link_mismatch"]


@pytest.mark.parametrize(
    ("error", "expected"),
    [(None, "request_succeeded"), (("network_error", None), "network_error")],
)
def test_failure_case_counts_only_a_timeout(tmp_path, error, expected):
    """The failure case is shown only by a reported timeout, with no retry."""
    source = FakeSource()
    source.failure_case_error = script.FetchError(*error) if error else None
    code, run_dir, report = do_run(tmp_path, source)
    assert code != 0
    assert failure_classes(report) == [expected]
    summary = read_json(run_dir / "fail_timeout" / "run_summary.json")
    assert summary["outcome"] == "not_shown"
    short = script.FAILURE_TIMEOUT_SECONDS
    assert [timeout for _, timeout in source.calls].count(short) == 1


def test_handled_timeout_is_recorded(tmp_path):
    """A timeout in the failure case is recorded as handled."""
    source = FakeSource()
    code, run_dir, _ = do_run(tmp_path, source)
    assert code == 0
    summary = read_json(run_dir / "fail_timeout" / "run_summary.json")
    assert summary["outcome"] == "handled"
    assert summary["failure_class"] == "timeout"


def test_pages_dir_inside_clone_is_refused(tmp_path):
    """A pages folder inside the repository stops the run with no request."""
    source = FakeSource()
    inside = tmp_path / "clone" / "pages"
    code, _, report = do_run(tmp_path, source, pages_dir=inside)
    assert code != 0
    assert failure_classes(report) == ["pages_dir_inside_clone"]
    assert source.calls == []
    assert not inside.exists()


def test_existing_stamp_folder_is_never_reused(tmp_path):
    """A second run with the same stamp changes nothing and requests nothing."""
    source = FakeSource()
    do_run(tmp_path, source)
    source.calls.clear()
    clone = tmp_path / "clone"
    code = script.run(tmp_path / "pages", clone, source, source.sleep, FakeClock())
    assert code != 0
    assert source.calls == []


def test_ids_file_is_sorted_one_per_line_with_lf(tmp_path):
    """IDs are sorted as numbers, so 9 comes before 10."""
    source = FakeSource()
    source.matters["madison"] = make_matters(50, first=1)
    _, run_dir, _ = do_run(tmp_path, source)
    data = (run_dir / "madison" / "run1" / "ids.txt").read_bytes()
    assert data == "".join(f"{n}\n" for n in range(1, 51)).encode()


def test_committed_outputs_hold_no_record_content(tmp_path):
    """Only the held file carries record fields or record links."""
    source = FakeSource()

    def wrong_matter(url, timeout):
        if "/matters/" in url:
            return source.respond(url, b'{"MatterId": 1}')
        return None

    source.override = wrong_matter
    _, run_dir, report = do_run(tmp_path, source)
    outputs = run_dir.parent.parent
    for path in outputs.rglob("*"):
        if path.is_file() and path.name != "matters.jsonl":
            text = path.read_text(encoding="utf-8")
            assert "SYNTHETIC" not in text
            assert "/matters/" not in text
            assert "source_link" not in text
            assert "retrieved_at" not in text
    assert report["failures"]


def test_report_is_written_after_an_unexpected_error(tmp_path):
    """The report is written even when the code itself fails."""
    source = FakeSource()

    def broken(url, timeout):
        raise RuntimeError("SYNTHETIC detail")

    source.override = broken
    code, _, report = do_run(tmp_path, source)
    assert code != 0
    assert failure_classes(report) == ["internal_error:RuntimeError"]


def test_pause_before_every_request_but_the_first(tmp_path):
    """Requests are separated by a pause of at least one second."""
    source = FakeSource()
    do_run(tmp_path, source)
    assert len(source.sleeps) == len(source.calls) - 1
    assert min(source.sleeps) >= 1


def test_requests_carry_no_token():
    """The built request has only the client name and the accept header."""
    request = script.build_request(script.selection_url("madison", 50, 0))
    headers = {name.lower() for name, _ in request.header_items()}
    assert headers == {"user-agent", "accept"}
    assert "token" not in request.full_url.lower()
    assert request.get_header("User-agent") == script.USER_AGENT


def test_script_reads_no_environment_variable_or_key_file():
    """The source has no call that reads the environment."""
    text = SCRIPT.read_text(encoding="utf-8")
    for word in ("os.environ", "getenv", "netrc", "Authorization"):
        assert word not in text


def test_opener_uses_no_proxy_or_login_handler():
    """No proxy from the environment and no authentication handler is used."""
    names = {type(handler).__name__ for handler in script.build_opener().handlers}
    assert "ProxyHandler" not in names
    assert not any("Auth" in name for name in names)


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (TimeoutError(), "timeout"),
        (urllib.error.URLError(TimeoutError()), "timeout"),
        (urllib.error.URLError("SYNTHETIC"), "network_error"),
        (ConnectionResetError(), "network_error"),
        (
            urllib.error.HTTPError(
                "https://example.invalid/", 401, "no", {}, io.BytesIO()
            ),
            "http_401",
        ),
    ],
)
def test_transport_names_each_failure(monkeypatch, raised, expected):
    """The real transport maps each error to its failure class."""

    class Opener:
        def open(self, request, timeout):
            raise raised

    monkeypatch.setattr(script, "build_opener", Opener)
    with pytest.raises(script.FetchError) as caught:
        script.urllib_transport("https://example.invalid/", 1)
    assert caught.value.failure_class == expected


def test_only_https_is_requested():
    """A plain HTTP address is refused before any request."""
    with pytest.raises(script.FetchError) as caught:
        script.urllib_transport("http://example.invalid/", 1)
    assert caught.value.failure_class == "not_https"


def test_redirect_to_http_is_refused():
    """A redirect that leaves HTTPS is refused."""
    handler = script.HttpsOnlyRedirect()
    with pytest.raises(script.FetchError):
        handler.redirect_request(
            None, None, 302, "moved", {}, "http://example.invalid/"
        )


class Timeline:
    """One shared time for a fake clock, a fake sleep and a fake transport."""

    def __init__(self):
        """Start at a fixed time."""
        self.moment = datetime(2030, 1, 1, tzinfo=timezone.utc)

    def clock(self):
        """Return the time without moving it."""
        return self.moment

    def sleep(self, seconds):
        """Move the time by the pause."""
        self.moment += timedelta(seconds=seconds)


REPLY_SECONDS = 2


class TimedSource(FakeSource):
    """A substitute transport that notes the shared time at each request."""

    def __init__(self, timeline):
        """Take the shared timeline."""
        super().__init__()
        self.timeline = timeline
        self.reply_seconds = REPLY_SECONDS
        self.sent = []

    def sleep(self, seconds):
        """Record the pause and move the shared time."""
        super().sleep(seconds)
        self.timeline.sleep(seconds)

    def __call__(self, url, timeout):
        """Note the send time, serve the request, and let a reply take time."""
        self.sent.append((url, iso(self.timeline.moment)))
        try:
            return super().__call__(url, timeout)
        finally:
            self.timeline.moment += timedelta(seconds=self.reply_seconds)


def iso(moment):
    """Format a time as the script does."""
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(text):
    """Read a time the script wrote."""
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")


def timed_run(tmp_path, source, timeline):
    """Run the script on the shared timeline and return its output folders."""
    clone = tmp_path / "clone"
    clone.mkdir(exist_ok=True)
    script.run(tmp_path / "pages", clone, source, source.sleep, timeline.clock)
    run_dir = next((clone / "docs" / "data" / "L323_run").iterdir())
    sources_dir = next((clone / "docs" / "data" / "L323_sources").iterdir())
    return run_dir, sources_dir


def recorded_requests(run_dir, sources_dir):
    """List every recorded request as (url, time), in the order of the run."""
    found = [(row["url"], row["time"]) for row in read_json(run_dir / "probe.json")]
    for page in read_json(sources_dir / "sources.json"):
        found.append((page["requested_url"], page["fetched_at"]))
    for client in ("madison", "seattle"):
        for name in ("run1", "run2"):
            summary = read_json(run_dir / client / name / "run_summary.json")
            found += [(row["url"], row["time"]) for row in summary["requests"]]
    summary = read_json(run_dir / "fail_timeout" / "run_summary.json")
    found += [(row["url"], row["time"]) for row in summary["requests"]]
    return found


def test_recorded_request_times_are_the_send_times(tmp_path):
    """Each recorded request time is the time the request went out."""
    timeline = Timeline()
    source = TimedSource(timeline)
    run_dir, sources_dir = timed_run(tmp_path, source, timeline)
    position = 0
    for url, recorded in recorded_requests(run_dir, sources_dir):
        while source.sent[position][0] != url:
            position += 1
        assert recorded == source.sent[position][1], url
        position += 1


def test_recorded_times_are_a_pause_apart(tmp_path):
    """Consecutive probe requests are recorded at least one pause apart."""
    timeline = Timeline()
    source = TimedSource(timeline)
    source.reply_seconds = 0
    run_dir, _ = timed_run(tmp_path, source, timeline)
    rows = read_json(run_dir / "probe.json")
    for earlier, later in zip(rows, rows[1:]):
        gap = parse_time(later["time"]) - parse_time(earlier["time"])
        assert gap >= timedelta(seconds=script.PAUSE_SECONDS)


def test_a_retried_request_is_recorded_at_its_first_send_time(tmp_path):
    """A request that fails once is recorded at its first attempt."""
    timeline = Timeline()
    source = TimedSource(timeline)
    attempts = []

    def fail_first_seattle_probe(url, timeout):
        if "/seattle/bodies" in url:
            attempts.append(iso(timeline.moment))
            if len(attempts) == 1:
                raise script.FetchError("timeout")
        return None

    source.override = fail_first_seattle_probe
    run_dir, _ = timed_run(tmp_path, source, timeline)
    row = read_json(run_dir / "probe.json")[1]
    assert row["client"] == "seattle"
    assert len(attempts) == 2
    assert attempts[0] != attempts[1]
    assert row["time"] == attempts[0]


def test_retrieved_at_is_read_after_the_reply(tmp_path):
    """The held record time is taken after the reply, not at the send."""
    timeline = Timeline()
    source = TimedSource(timeline)
    run_dir, _ = timed_run(tmp_path, source, timeline)
    summary = read_json(run_dir / "madison" / "run1" / "run_summary.json")
    sent = parse_time(summary["requests"][0]["time"])
    lines = (run_dir / "madison" / "run1" / "matters.jsonl").read_text("utf-8")
    retrieved = parse_time(json.loads(lines.splitlines()[0])["retrieved_at"])
    assert retrieved - sent == timedelta(seconds=REPLY_SECONDS)


def test_a_failed_matters_request_is_recorded_at_its_send_time():
    """A matters request that raises still gets its send time."""
    timeline = Timeline()
    sent = []

    def transport(url, timeout):
        sent.append(iso(timeline.moment))
        if "/matters" in url:
            raise script.FetchError("http_404", 404)
        return script.Response(200, url, b"[]")

    fetcher = script.Fetcher(transport, timeline.sleep, timeline.clock)
    fetcher.fetch(script.HELP_URL)
    records, requests, failure = script.retrieve_matters(
        fetcher, "madison", "Madison", timeline.clock
    )
    assert records == []
    assert failure == "http_404"
    assert len(sent) == 2
    assert requests[0]["time"] == sent[1]
    assert sent[1] != sent[0]


def test_a_failed_probe_row_is_recorded_at_its_first_send_time(tmp_path):
    """A probe row that fails still carries its first attempt's send time."""
    timeline = Timeline()
    source = TimedSource(timeline)
    source.probe_errors = {"seattle": script.FetchError("http_403", 403)}
    run_dir, _ = timed_run(tmp_path, source, timeline)
    row = read_json(run_dir / "probe.json")[1]
    sent = [when for url, when in source.sent if "/seattle/bodies" in url]
    assert row["client"] == "seattle"
    assert row["failure_class"] == "http_403"
    assert sent == [row["time"]]


def test_an_error_before_the_first_clock_reading_is_not_masked():
    """A sleep that raises leaves no send time and hides no exception."""
    timeline = Timeline()

    def transport(url, timeout):
        return script.Response(200, url, b"[]")

    def broken_sleep(seconds):
        raise RuntimeError("SYNTHETIC interrupt")

    fetcher = script.Fetcher(transport, broken_sleep, timeline.clock)
    fetcher.fetch(script.HELP_URL)
    with pytest.raises(RuntimeError, match="SYNTHETIC interrupt"):
        script.retrieve_matters(fetcher, "madison", "Madison", timeline.clock)
    assert fetcher.last_sent_at is None


# Ticket L361: the optional --client argument.
NAMED = ["--client", "austintexas", "--client", "charlottenc"]
NAMED_CANDIDATES = (("austintexas", "Austin"), ("charlottenc", "Charlotte"))
NAMED_CLIENTS = ["austintexas", "charlottenc"]


def noted_runs(monkeypatch):
    """Replace the run with one that only notes what main gives it."""
    seen = []

    def noted(*args):
        seen.append(args)
        return 0

    monkeypatch.setattr(script, "run", noted)
    return seen


def test_without_client_main_runs_over_all_candidates(tmp_path, monkeypatch):
    """With no --client the run gets the 11 candidates."""
    seen = noted_runs(monkeypatch)
    assert script.main(["--pages-dir", str(tmp_path)]) == 0
    assert len(seen) == 1
    assert seen[0][0] == tmp_path
    assert seen[0][-1] == script.CANDIDATES


def test_two_clients_are_run_in_the_order_given(tmp_path, monkeypatch):
    """The two named clients reach the run as given, with their names."""
    seen = noted_runs(monkeypatch)
    assert script.main(["--pages-dir", str(tmp_path), *NAMED]) == 0
    assert len(seen) == 1
    assert seen[0][-1] == NAMED_CANDIDATES


@pytest.mark.parametrize(
    "clients",
    [
        ["charlottenc"],
        ["charlottenc", "austintexas", "madison"],
        ["charlottenc", "springfield"],
        ["charlottenc", "charlottenc"],
        ["charlottenc", ""],
    ],
)
def test_unusable_client_arguments_stop_before_the_run(tmp_path, monkeypatch, clients):
    """One value, three, an unknown one or a repeat is refused with no run."""
    seen = noted_runs(monkeypatch)
    argv = ["--pages-dir", str(tmp_path)]
    for client in clients:
        argv += ["--client", client]
    with pytest.raises(SystemExit) as caught:
        script.main(argv)
    assert caught.value.code == 2
    assert seen == []


@pytest.mark.parametrize(
    "clients",
    [
        ["atlantaga", "charlottenc"],
        ["wake", "atlantaga"],
        ["madison", "seattle"],
        ["austintexas", "harriscountytx"],
        ["harriscountytx", "houstonisd"],
        ["miamidade", "madison"],
        ["occompt", "seminolecountyfl"],
    ],
)
def test_client_problem_accepts_the_current_candidates(clients):
    """Two different current candidates are accepted (BL-PRJ-021)."""
    assert script.client_problem(clients) is None


@pytest.mark.parametrize("removed", ["atlantacityga", "raleighnc"])
def test_client_problem_refuses_the_removed_names(removed):
    """The names the owner's browser check found denied are refused."""
    assert script.client_problem([removed, "charlottenc"]) is not None
    assert script.client_problem(["charlottenc", removed]) is not None


def test_named_candidates_keep_the_order_given():
    """The named candidates come back in the order given, with their names."""
    assert script.named_candidates(["austintexas", "atlantaga"]) == (
        ("austintexas", "Austin"),
        ("atlantaga", "Atlanta"),
    )
    assert script.named_candidates(["atlantaga", "austintexas"]) == (
        ("atlantaga", "Atlanta"),
        ("austintexas", "Austin"),
    )
    assert script.named_candidates(["wake", "charlottenc"]) == (
        ("wake", "Raleigh (Wake County)"),
        ("charlottenc", "Charlotte"),
    )


def test_named_clients_are_the_only_ones_requested(tmp_path):
    """Only the two named are probed and retrieved, in the order given."""
    source = FakeSource()
    code, run_dir, report = do_run(tmp_path, source, candidates=NAMED_CANDIDATES)
    assert code == 0
    assert report["chosen_cities"] == NAMED_CLIENTS
    entries = read_json(run_dir / "probe.json")
    assert [entry["client"] for entry in entries] == NAMED_CLIENTS
    assert [entry["order"] for entry in entries] == [1, 2]
    asked = [url for url, _ in source.calls if url.startswith(script.API_ROOT)]
    clients = {url.removeprefix(script.API_ROOT).split("/")[1] for url in asked}
    assert clients == set(NAMED_CLIENTS)
    for client, municipality in NAMED_CANDIDATES:
        assert report["cities"][client]["id_sets_equal"] is True
        held = (run_dir / client / "run1" / "matters.jsonl").read_text("utf-8")
        assert json.loads(held.splitlines()[0])["municipality"] == municipality


@pytest.mark.parametrize("failing", NAMED_CLIENTS)
def test_a_named_client_that_does_not_qualify_stops_the_run(tmp_path, failing):
    """With one of the two refused, no other city is tried."""
    source = FakeSource()
    source.probe_errors = {failing: script.FetchError("http_403", 403)}
    code, _, report = do_run(tmp_path, source, candidates=NAMED_CANDIDATES)
    assert code != 0
    assert failure_classes(report) == ["fewer_than_two_qualify"]
    assert len(source.calls) == 2


# --- failure_case records type names (conductor's order after OB-EX1-061) ---


@pytest.mark.parametrize(
    ("raised", "error_type", "reason_type"),
    [
        (
            urllib.error.URLError(ConnectionRefusedError()),
            "URLError",
            "ConnectionRefusedError",
        ),
        (urllib.error.URLError(TimeoutError()), "URLError", "TimeoutError"),
        (urllib.error.URLError("SYNTHETIC reason text"), "URLError", "str"),
        (ConnectionResetError("SYNTHETIC"), "ConnectionResetError", None),
        (TimeoutError(), "TimeoutError", None),
    ],
)
def test_transport_keeps_type_names_only(monkeypatch, raised, error_type, reason_type):
    """The transport keeps the error and reason type names, not their text."""

    class Opener:
        def open(self, request, timeout):
            raise raised

    monkeypatch.setattr(script, "build_opener", Opener)
    with pytest.raises(script.FetchError) as caught:
        script.urllib_transport("https://example.invalid/", 1)
    assert caught.value.error_type == error_type
    assert caught.value.reason_type == reason_type


def test_failure_case_records_the_type_names(tmp_path):
    """The failure-case summary names the error and reason types."""
    source = FakeSource()
    source.failure_case_error = script.FetchError(
        "network_error", error_type="URLError", reason_type="SYNTHETICError"
    )
    _, run_dir, _ = do_run(tmp_path, source)
    summary = read_json(run_dir / "fail_timeout" / "run_summary.json")
    assert summary["failure_class"] == "network_error"
    assert summary["error_type"] == "URLError"
    assert summary["reason_type"] == "SYNTHETICError"


# --- --recent mode (ticket L361) ---

RECENT_NAMES = [client for client, _ in script.CANDIDATES]
SYNTHETIC_EMAIL = "synthetic.person@example.invalid"
SYNTHETIC_PHONE = "555-010-0199"
SYNTHETIC_NAME = "SYNTHETICFIRST SYNTHETICLAST"


def synthetic_matter(number):
    """Make a matter with every kept field and dropped ones that carry people."""
    return {
        "MatterId": number,
        "MatterGuid": f"SYNTHETIC-GUID-{number}",
        "MatterIntroDate": "2030-01-01T00:00:00",
        "MatterBodyName": "SYNTHETIC Council",
        "MatterTypeName": "Ordinance",
        "MatterStatusName": "Passed",
        "MatterName": "SYNTHETIC name",
        "MatterTitle": "SYNTHETIC title",
        "MatterLastModifiedUtc": f"2030-01-{number:02d}T00:00:00",
        "MatterText2": f"contact {SYNTHETIC_EMAIL}",
        "MatterEXText5": SYNTHETIC_PHONE,
        "MatterRequester": SYNTHETIC_NAME,
        "MatterNotes": f"{SYNTHETIC_NAME} {SYNTHETIC_EMAIL}",
    }


def synthetic_event(number):
    """Make an event with its kept fields and some dropped ones."""
    return {
        "EventId": number,
        "EventGuid": f"SYNTHETIC-EVENT-{number}",
        "EventDate": f"2030-02-{number:02d}T00:00:00",
        "EventTime": "9:30 AM",
        "EventBodyName": "SYNTHETIC Council",
        "EventAgendaStatusName": "Final",
        "EventLastModifiedUtc": "2030-02-01T00:00:00",
        "EventLocation": "SYNTHETIC 1 Main St",
        "EventComment": SYNTHETIC_EMAIL,
    }


def synthetic_person(number):
    """Make a person with the four kept fields and every contact field."""
    return {
        "PersonId": number,
        "PersonGuid": f"SYNTHETIC-PERSON-{number}",
        "PersonActiveFlag": 1,
        "PersonLastModifiedUtc": f"2030-03-{number:02d}T00:00:00",
        "PersonFirstName": "SYNTHETICFIRST",
        "PersonLastName": "SYNTHETICLAST",
        "PersonFullName": SYNTHETIC_NAME,
        "PersonEmail": SYNTHETIC_EMAIL,
        "PersonPhone": SYNTHETIC_PHONE,
        "PersonCellPhone": SYNTHETIC_PHONE,
        "PersonFax": SYNTHETIC_PHONE,
        "PersonAddress1": "SYNTHETIC 1 Main St",
        "PersonCity1": "SYNTHETIC city",
        "PersonWWW": "https://example.invalid/person",
    }


class RecentSource:
    """A substitute transport for the --recent mode."""

    def __init__(self):
        """Every client answers with synthetic records."""
        self.calls = []
        self.sleeps = []
        self.errors = {}

    def sleep(self, seconds):
        """Record a pause without waiting."""
        self.sleeps.append(seconds)

    def __call__(self, url, timeout):
        """Serve one request."""
        self.calls.append(url)
        parts = urllib.parse.urlsplit(url)
        client, resource = parts.path.strip("/").split("/")[1:3]
        if (client, resource) in self.errors:
            raise self.errors[(client, resource)]
        make = {
            "matters": synthetic_matter,
            "events": synthetic_event,
            "persons": synthetic_person,
        }[resource]
        body = json.dumps([make(n) for n in range(1, 4)]).encode()
        return script.Response(200, url, body)


def do_recent(tmp_path, source, **options):
    """Run the --recent mode against a substitute source."""
    clone = tmp_path / "clone"
    clone.mkdir(exist_ok=True)
    code = script.run_recent(clone, source, source.sleep, FakeClock(), **options)
    run_dirs = list((clone / "docs" / "data" / "L361_recent").iterdir())
    assert len(run_dirs) == 1
    return code, run_dirs[0], read_json(run_dirs[0] / "run_report.json")


def read_lines(path):
    """Read a JSON-lines output."""
    return [json.loads(line) for line in path.read_text("utf-8").splitlines()]


def test_candidates_are_the_eleven_without_nyc():
    """The client nyc is not a candidate, and no client is left out."""
    assert "nyc" not in RECENT_NAMES
    assert len(RECENT_NAMES) == 11
    assert RECENT_NAMES[6] == "occompt"
    assert RECENT_NAMES[-1] == "seminolecountyfl"
    assert not hasattr(script, "RECENT_EXCLUDED")


def test_recent_urls_are_the_owner_forms_exactly():
    """The three addresses match the given forms character for character."""
    root = "https://webapi.legistar.com/v1/madison"
    assert script.recent_url("madison", "matters") == (
        f"{root}/matters?$top=10&$orderby=MatterLastModifiedUtc%20desc"
    )
    assert script.recent_url("madison", "events") == (
        f"{root}/events?$top=10&$orderby=EventDate%20desc"
    )
    assert script.recent_url("madison", "persons") == f"{root}/persons"


def test_recent_requests_ask_for_json():
    """The --recent request carries the JSON accept header and no token."""
    url = script.recent_url("madison", "matters")
    request = script.build_request(url, script.RECENT_ACCEPT)
    assert request.get_header("Accept") == "application/json"
    headers = {name.lower() for name, _ in request.header_items()}
    assert headers == {"user-agent", "accept"}


def test_recent_run_requests_each_client_three_times(tmp_path):
    """Each candidate gets matters, events and persons, in that order."""
    source = RecentSource()
    code, run_dir, report = do_recent(tmp_path, source)
    assert code == 0
    assert report["outcome"] == "success"
    assert "excluded" not in report
    expected = [
        script.recent_url(client, resource)
        for client in RECENT_NAMES
        for resource in script.RECENT_RESOURCES
    ]
    assert source.calls == expected
    for client in RECENT_NAMES:
        row = report["clients"][client]
        assert row["status"] == "success"
        for resource in script.RECENT_RESOURCES:
            assert row[resource]["count"] == 3
            lines = read_lines(run_dir / client / f"{resource}.jsonl")
            assert len(lines) == 3
    assert report["clients"]["madison"]["matters"]["newest_date"] == (
        "2030-01-03T00:00:00"
    )
    assert report["clients"]["madison"]["events"]["newest_date"] == (
        "2030-02-03T00:00:00"
    )


def test_recent_keeps_only_the_listed_fields(tmp_path):
    """Each record holds exactly its resource's kept fields."""
    _, run_dir, _ = do_recent(tmp_path, RecentSource())
    for resource in script.RECENT_RESOURCES:
        for record in read_lines(run_dir / "madison" / f"{resource}.jsonl"):
            assert tuple(record) == script.RECENT_FIELDS[resource]


def test_recent_drops_the_matter_text_fields(tmp_path):
    """A synthetic email in MatterText2 never reaches any output."""
    _, run_dir, _ = do_recent(tmp_path, RecentSource())
    for name in script.RECENT_FIELDS["matters"]:
        assert not name.startswith(("MatterText", "MatterEXText"))
        assert name not in ("MatterRequester", "MatterNotes")
    for path in run_dir.rglob("*"):
        if path.is_file():
            text = path.read_text("utf-8")
            assert SYNTHETIC_EMAIL not in text
            assert "MatterText" not in text
            assert "MatterRequester" not in text


def test_recent_persons_hold_no_name_email_or_phone(tmp_path):
    """No synthetic name, email, phone, address or URL reaches the output."""
    _, run_dir, _ = do_recent(tmp_path, RecentSource())
    assert script.RECENT_FIELDS["persons"] == (
        "PersonId",
        "PersonGuid",
        "PersonActiveFlag",
        "PersonLastModifiedUtc",
    )
    for path in run_dir.rglob("*"):
        if path.is_file():
            text = path.read_text("utf-8")
            for word in (
                SYNTHETIC_EMAIL,
                SYNTHETIC_PHONE,
                "SYNTHETICFIRST",
                "SYNTHETICLAST",
                "Main St",
                "example.invalid/person",
            ):
                assert word not in text


def test_recent_403_client_is_skipped_and_reported(tmp_path):
    """A 403 skips that client only; the others are written."""
    source = RecentSource()
    source.errors[("wake", "matters")] = script.FetchError("http_403", 403)
    code, run_dir, report = do_recent(tmp_path, source)
    assert code != 0
    assert report["outcome"] == "failure"
    row = report["clients"]["wake"]
    assert row["status"] == "skipped"
    assert row["skipped_because"] == "matters:http_403"
    assert row["matters"]["status"] == 403
    assert "events" not in row
    assert not (run_dir / "wake").exists()
    assert not any(
        "/wake/events" in url or "/wake/persons" in url for url in source.calls
    )
    others = [client for client in RECENT_NAMES if client != "wake"]
    for client in others:
        assert report["clients"][client]["status"] == "success"
        assert (run_dir / client / "persons.jsonl").exists()


def test_recent_refuses_more_than_ten_newest(tmp_path):
    """A matters reply longer than ten records fails closed."""

    class LongSource(RecentSource):
        def __call__(self, url, timeout):
            if "/matters" in url:
                self.calls.append(url)
                many = [synthetic_matter(n) for n in range(1, 12)]
                return script.Response(200, url, json.dumps(many).encode())
            return super().__call__(url, timeout)

    code, run_dir, report = do_recent(tmp_path, LongSource())
    assert code != 0
    assert report["clients"]["madison"]["skipped_because"] == (
        "matters:unexpected_shape"
    )
    assert not (run_dir / "madison").exists()


def test_recent_main_takes_no_pages_dir_or_client(tmp_path, monkeypatch):
    """--recent alone starts the mode; with other options it is refused."""
    seen = []

    def noted(*args, **options):
        seen.append(args)
        return 0

    monkeypatch.setattr(script, "run_recent", noted)
    assert script.main(["--recent"]) == 0
    assert seen[0][1] is script.json_transport
    for extra in (["--pages-dir", str(tmp_path)], ["--client", "madison"]):
        with pytest.raises(SystemExit) as caught:
            script.main(["--recent", *extra])
        assert caught.value.code == 2
    with pytest.raises(SystemExit):
        script.main([])
    assert len(seen) == 1


# --- --recent --top N (ticket L361 follow-up) ---


def noted_tops(monkeypatch):
    """Replace run_recent and return the list of top values it is given."""
    tops = []

    def noted(*args, top=None, **options):
        tops.append(top)
        return 0

    monkeypatch.setattr(script, "run_recent", noted)
    return tops


def test_recent_urls_with_top_40_change_only_top():
    """N=40 changes $top only; the rest of each form, and persons, stay."""
    root = "https://webapi.legistar.com/v1/madison"
    assert script.recent_url("madison", "matters", 40) == (
        f"{root}/matters?$top=40&$orderby=MatterLastModifiedUtc%20desc"
    )
    assert script.recent_url("madison", "events", 40) == (
        f"{root}/events?$top=40&$orderby=EventDate%20desc"
    )
    assert script.recent_url("madison", "persons", 40) == f"{root}/persons"
    assert script.recent_url("madison", "persons", 40) == (
        script.recent_url("madison", "persons")
    )


def test_recent_run_with_top_40_requests_the_40_forms(tmp_path):
    """A run with top=40 sends the N=40 URLs and records N in the report."""
    source = RecentSource()
    code, _, report = do_recent(tmp_path, source, top=40)
    assert code == 0
    assert report["top"] == 40
    expected = [
        script.recent_url(client, resource, 40)
        for client in RECENT_NAMES
        for resource in script.RECENT_RESOURCES
    ]
    assert source.calls == expected
    assert all("$top=40&" in url for url in source.calls if "/persons" not in url)
    assert report["clients"]["madison"]["matters"]["url"].endswith(
        "/matters?$top=40&$orderby=MatterLastModifiedUtc%20desc"
    )


def test_recent_default_top_is_ten(tmp_path, monkeypatch):
    """Without --top, main passes 10 and the report records 10."""
    _, _, report = do_recent(tmp_path, RecentSource())
    assert report["top"] == 10
    tops = noted_tops(monkeypatch)
    assert script.main(["--recent"]) == 0
    assert tops == [10]


@pytest.mark.parametrize("value", ["1", "40", "100"])
def test_recent_top_in_bounds_is_passed_on(monkeypatch, value):
    """1, 40 and 100 are accepted and reach run_recent as integers."""
    tops = noted_tops(monkeypatch)
    assert script.main(["--recent", "--top", value]) == 0
    assert tops == [int(value)]


@pytest.mark.parametrize("value", ["0", "101", "-1", "40.5", "forty", ""])
def test_recent_top_out_of_bounds_is_refused(monkeypatch, value):
    """A value outside 1-100, or not a whole number, stops before the run."""
    tops = noted_tops(monkeypatch)
    with pytest.raises(SystemExit) as caught:
        script.main(["--recent", "--top", value])
    assert caught.value.code == 2
    assert tops == []


@pytest.mark.parametrize("top", [0, 101, -5, True, 40.0, "40", None])
def test_top_problem_and_run_recent_refuse_unusable_values(tmp_path, top):
    """The bounds hold for a direct call too, and nothing is written."""
    assert script.top_problem(top) is not None
    clone = tmp_path / "clone"
    clone.mkdir()
    source = RecentSource()
    with pytest.raises(ValueError):
        script.run_recent(clone, source, source.sleep, FakeClock(), top=top)
    assert source.calls == []
    assert not (clone / "docs").exists()


@pytest.mark.parametrize("top", [1, 10, 40, 100])
def test_top_problem_accepts_the_bounds(top):
    """1 to 100 inclusive are usable."""
    assert script.top_problem(top) is None


@pytest.mark.parametrize(
    "extra",
    [[], ["--pages-dir", "somewhere"], ["--client", "madison", "--client", "seattle"]],
)
def test_top_without_recent_is_refused(monkeypatch, extra):
    """--top alone, or with the L323 options, stops before any run."""
    tops = noted_tops(monkeypatch)
    started = []
    monkeypatch.setattr(script, "run", lambda *a, **k: started.append(a) or 0)
    with pytest.raises(SystemExit) as caught:
        script.main([*extra, "--top", "40"])
    assert caught.value.code == 2
    assert tops == []
    assert started == []


class SizedSource(RecentSource):
    """Answers matters or events with a set number of records."""

    def __init__(self, resource, count):
        """Every client answers ``resource`` with ``count`` records."""
        super().__init__()
        self.resource = resource
        self.count = count

    def __call__(self, url, timeout):
        """Serve one request, sized for the chosen resource."""
        if f"/{self.resource}" in url:
            self.calls.append(url)
            make = synthetic_matter if self.resource == "matters" else synthetic_event
            many = [make(n) for n in range(1, self.count + 1)]
            return script.Response(200, url, json.dumps(many).encode())
        return super().__call__(url, timeout)


@pytest.mark.parametrize("resource", ["matters", "events"])
def test_recent_accepts_exactly_n_records(tmp_path, resource):
    """With top=40, a reply of 40 records is kept in full."""
    code, run_dir, report = do_recent(tmp_path, SizedSource(resource, 40), top=40)
    assert code == 0
    assert report["clients"]["madison"][resource]["count"] == 40
    assert len(read_lines(run_dir / "madison" / f"{resource}.jsonl")) == 40


@pytest.mark.parametrize("resource", ["matters", "events"])
def test_recent_fails_closed_above_n(tmp_path, resource):
    """With top=40, a reply of 41 records fails closed and is not written."""
    code, run_dir, report = do_recent(tmp_path, SizedSource(resource, 41), top=40)
    assert code != 0
    assert report["outcome"] == "failure"
    for client in RECENT_NAMES:
        row = report["clients"][client]
        assert row["skipped_because"] == f"{resource}:unexpected_shape"
        assert "count" not in row[resource]
        assert not (run_dir / client / f"{resource}.jsonl").exists()
        assert "persons" not in row


def test_recent_guard_follows_n_not_ten(tmp_path):
    """With top=40, 11 to 40 records pass; with the default, 11 fail."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    code, _, _ = do_recent(tmp_path / "a", SizedSource("matters", 11), top=40)
    assert code == 0
    code, _, report = do_recent(tmp_path / "b", SizedSource("matters", 11))
    assert code != 0
    assert report["clients"]["madison"]["skipped_because"] == (
        "matters:unexpected_shape"
    )
