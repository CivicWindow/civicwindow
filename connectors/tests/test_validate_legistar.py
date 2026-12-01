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


def do_run(tmp_path, source, pages_dir=None):
    """Run the script against a substitute source in a temporary tree."""
    clone = tmp_path / "clone"
    clone.mkdir(exist_ok=True)
    pages = pages_dir or tmp_path / "pages"
    code = script.run(pages, clone, source, source.sleep, FakeClock())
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


def test_probe_asks_all_seven_in_order_and_picks_first_two(tmp_path):
    """All seven are probed in order; the first two that qualify are chosen."""
    source = FakeSource()
    source.probe_errors = {
        "madison": script.FetchError("http_401", 401),
        "atlantacityga": script.FetchError("http_403", 403),
    }
    _, run_dir, report = do_run(tmp_path, source)
    entries = read_json(run_dir / "probe.json")
    assert [entry["client"] for entry in entries] == [
        "madison",
        "seattle",
        "atlantacityga",
        "charlottenc",
        "raleighnc",
        "austintexas",
        "nyc",
    ]
    assert report["chosen_cities"] == ["seattle", "charlottenc"]
    assert entries[0]["failure_class"] == "http_401"
    assert entries[0]["status"] == 401
    assert entries[2]["failure_class"] == "http_403"
    probes = [url for url, _ in source.calls if "/bodies" in url]
    assert len(probes) == 7
    for url, _ in source.calls:
        lowered = url.lower()
        assert not any(word in lowered for word in ("miami", "houston", "washington"))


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
    assert len(source.calls) == 7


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
