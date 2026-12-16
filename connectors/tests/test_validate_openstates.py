"""Offline tests of the Open States validation script (ticket L325).

The transport, the sleep function, the clock, the environment mapping and the
mapping table's limits are made up, and every zip file is built here. A real
connection fails. The column names are those of the bulk file's header row;
every value and every member name is made up.
"""

import csv
import hashlib
import importlib.util
import io
import json
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

CONNECTORS = Path(__file__).resolve().parents[1]
SCRIPT = CONNECTORS / "validate_openstates.py"
FIXTURES = CONNECTORS / "fixtures"
MADE_UP_KEY = "made-up-key-for-tests"
BULK_NAME = "SYNTHETIC-bulk-name.zip"
MEMBER = "synthetic_made_up_bills.csv"
SESSION = "synthetic-session-a"
START = datetime(2026, 1, 1, tzinfo=timezone.utc)
LATER = START + timedelta(hours=1)
# A made-up listing, in the shape build_mapping takes.
LISTED = {
    "sizes": (10, 20),
    "member_suffix": "_made_up_bills.csv",
    "identifier_column": "identifier",
    "session_column": "session_identifier",
    "fields": [("title", "title")],
}


def load_script():
    """Load the script as a module from its file."""
    spec = importlib.util.spec_from_file_location("validate_openstates", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


script = load_script()
BATCH_URL = script.batch_url(SESSION, ["SYN 0001"])


def refuse_connection(*arguments, **keywords):
    """Fail any attempt to open a connection."""
    raise AssertionError("a test tried to open a network connection")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Block real connections in every test."""
    monkeypatch.setattr(socket.socket, "connect", refuse_connection)
    monkeypatch.setattr(socket, "create_connection", refuse_connection)


class RecordingEnvironment(dict):
    """A made-up environment that records every name it is asked for."""

    def __init__(self, values):
        """Take the values and start an empty record."""
        super().__init__(values)
        self.asked = []

    def get(self, name, default=None):
        """Record the name, then look it up."""
        self.asked.append(name)
        return super().get(name, default)

    def pop(self, name, default=None):
        """Record the name, then remove it."""
        self.asked.append(name)
        return super().pop(name, default)

    def __getitem__(self, name):
        """Record the name, then look it up."""
        self.asked.append(name)
        return super().__getitem__(name)


def environment(value=MADE_UP_KEY):
    """Return a made-up environment, with the key variable unless it is None."""
    values = {"SYNTHETIC_OTHER": "unrelated"}
    if value is not None:
        values[script.KEY_VARIABLE] = value
    return RecordingEnvironment(values)


def mapping(**changes):
    """Return a mapping table with a made-up member ending and made-up limits."""
    values = {
        "member_suffix": "_made_up_bills.csv",
        "identifier_column": "identifier",
        "session_column": "session_identifier",
        "fields": (
            ("id", "id"),
            ("title", "title"),
            ("subject", "subject"),
        ),
        "max_members": 5,
        "max_unpacked_bytes": 100_000,
    }
    values.update(changes)
    return script.Mapping(**values)


def read_fixture(name):
    """Return the text of one synthetic fixture."""
    return (FIXTURES / name).read_text(encoding="utf-8")


def bill(number):
    """Return one made-up bill."""
    value = json.loads(read_fixture("openstates_synthetic_bill.json"))
    value["id"] = f"ocd-bill/synthetic-{number:04d}"
    value["identifier"] = f"SYN {number:04d}"
    value["title"] = f"SYNTHETIC title {number:04d}"
    return value


def bulk_rows(numbers=range(1, 51)):
    """Return made-up bulk rows that agree with the made-up bills."""
    template = next(
        csv.DictReader(io.StringIO(read_fixture("openstates_synthetic_bulk_row.csv")))
    )
    rows = []
    for number in numbers:
        row = dict(template)
        row["id"] = f"ocd-bill/synthetic-{number:04d}"
        row["identifier"] = f"SYN {number:04d}"
        row["title"] = f"SYNTHETIC title {number:04d}"
        rows.append(row)
    return rows


def csv_bytes(rows):
    """Write rows as CSV bytes."""
    text = io.StringIO(newline="")
    writer = csv.DictWriter(text, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return text.getvalue().encode("utf-8")


def make_zip(folder, members):
    """Build a zip from names and bytes; return its path and its pin."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / BULK_NAME
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    data = path.read_bytes()
    return path, script.BulkPin(len(data), hashlib.sha256(data).hexdigest())


def answer(value, status=200):
    """Return a made-up response holding a JSON value."""
    return script.Response(status, json.dumps(value).encode("utf-8"))


def page_of(results, max_page=1, total_items=10):
    """Return one made-up page of results."""
    pagination = {"max_page": max_page, "total_items": total_items}
    return answer({"results": results, "pagination": pagination})


def query_of(url):
    """Return the pairs of an address's query, in order."""
    return urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query)


def identifiers_of(url):
    """Return the identifier values an address asks for."""
    return [value for name, value in query_of(url) if name == "identifier"]


def number_of(identifier):
    """Return the number of a made-up identifier."""
    return int(identifier.removeprefix("SYN "))


def jurisdictions():
    """Return the made-up jurisdiction answer."""
    return json.loads(read_fixture("openstates_synthetic_jurisdictions.json"))


class FakeApi:
    """A made-up API that records every request."""

    def __init__(self, override=None):
        """Take an optional function that replaces some answers."""
        self.override = override
        self.requests = []

    def __call__(self, url, key, timeout):
        """Answer one request."""
        self.requests.append((url, key))
        if self.override is not None:
            replaced = self.override(url, len(self.requests))
            if replaced is not None:
                return replaced
        parts = urllib.parse.urlsplit(url)
        if parts.path == "/jurisdictions":
            return answer(jurisdictions())
        return page_of([bill(number_of(i)) for i in identifiers_of(url)])

    def urls(self, path):
        """Return the requested addresses of one path."""
        return [u for u, _ in self.requests if urllib.parse.urlsplit(u).path == path]


class Result:
    """What one run left behind."""

    def __init__(self, code, run_dir, held_dir, api, env, sleeps):
        """Keep the pieces and read the report."""
        self.code = code
        self.run_dir = run_dir
        self.held_dir = held_dir
        self.api = api
        self.env = env
        self.sleeps = sleeps
        self.report = json.loads((run_dir / "run_report.json").read_bytes())

    def classes(self):
        """Return the failure classes of the report."""
        return [item["failure_class"] for item in self.report["failures"]]

    def written(self):
        """Return the bytes of every file the run wrote."""
        folders = (self.run_dir, self.held_dir)
        return [p.read_bytes() for f in folders for p in f.rglob("*") if p.is_file()]


def do_run(tmp_path, api=None, env=None, table=None, members=None, start=START):
    """Do one run with made-up parts."""
    api = api or FakeApi()
    env = environment() if env is None else env
    table = mapping() if table is None else table
    members = members or {MEMBER: csv_bytes(bulk_rows())}
    clone = tmp_path / "clone"
    (clone / "docs" / "data").mkdir(parents=True, exist_ok=True)
    out_dir = tmp_path / "outside"
    stamp = start.strftime("%Y%m%dT%H%M%SZ")
    bulk, pin = make_zip(tmp_path / f"bulk_{stamp}", members)
    sleeps = []
    code = script.run(
        bulk, out_dir, clone, table, pin, env, api, sleeps.append, lambda: start
    )
    run_dir = clone / "docs" / "data" / "L325_run" / stamp
    return Result(code, run_dir, out_dir / stamp, api, env, sleeps)


def failing(error, times=99, path="/bills"):
    """Return an override that raises an error for the first requests of a path."""
    left = [times]

    def override(url, count):
        """Raise while there are failures left."""
        if urllib.parse.urlsplit(url).path == path and left[0]:
            left[0] -= 1
            raise error
        return None

    return override


def on_bills(change, batch=1):
    """Return an override that changes the answer of one batch of bills."""
    first = (batch - 1) * 10 + 1

    def override(url, count):
        """Replace the answer to the batch that starts with its first bill."""
        asked = identifiers_of(url)
        if "/bills?" in url and asked[:1] == [f"SYN {first:04d}"]:
            return change([bill(n) for n in range(first, first + 10)])
        return None

    return override


def with_sessions(names):
    """Return an override whose jurisdiction answer holds these session names."""
    value = jurisdictions()
    value["results"][1]["legislative_sessions"] = [
        {"identifier": SESSION if i == 0 else f"synthetic-{i}", "name": name}
        for i, name in enumerate(names)
    ]

    def override(url, count):
        """Replace the jurisdiction answer."""
        return answer(value) if "/jurisdictions?" in url else None

    return override


def test_importing_does_nothing(tmp_path, monkeypatch):
    """Loading the module opens no connection and writes no file."""
    monkeypatch.chdir(tmp_path)
    module = load_script()
    assert module.MAPPING is not None
    assert module.MAPPING.fields == module.COMPARED_FIELDS
    assert list(tmp_path.iterdir()) == []


def test_a_complete_run_writes_its_outputs(tmp_path):
    """Exit code 0 comes with every output."""
    result = do_run(tmp_path)
    assert result.code == 0
    assert result.report["outcome"] == "success"
    assert len((result.run_dir / "ids.txt").read_text().splitlines()) == 50
    summary = json.loads((result.run_dir / "run_summary.json").read_bytes())
    assert summary["api_bills"] == 50
    assert summary["result_counts"] == {"same": 30}
    assert (result.run_dir / "sample_comparison.json").is_file()
    assert (result.held_dir / "sample_values.json").is_file()


def test_an_empty_mapping_table_fails_before_the_variable_is_read(tmp_path):
    """With no mapping fields, nothing is read and nothing is sent."""
    result = do_run(tmp_path, table=mapping(fields=()))
    assert result.code != 0
    assert result.classes() == ["mapping_not_fixed"]
    assert result.env.asked == []
    assert result.api.requests == []


def test_a_full_listing_makes_the_table():
    """The member count and the sum of the sizes become the limits."""
    table = script.build_mapping(**LISTED)
    assert table == mapping(
        fields=(("title", "title"),), max_members=2, max_unpacked_bytes=30
    )


@pytest.mark.parametrize("part", list(LISTED))
def test_a_listing_with_an_empty_part_makes_no_table(part):
    """Any empty part leaves the table unfixed."""
    empty = type(LISTED[part])()
    assert script.build_mapping(**{**LISTED, part: empty}) is None


@pytest.mark.parametrize(("short", "classes"), [(0, []), (1, ["bad_bulk_file"])])
def test_the_listed_sizes_bound_the_bulk_file(tmp_path, short, classes):
    """A run passes at the listed total and fails one byte under it."""
    members = {MEMBER: csv_bytes(bulk_rows()), "other.txt": b"SYNTHETIC"}
    sizes = [len(data) for data in members.values()]
    sizes[0] -= short
    table = script.build_mapping(**{**LISTED, "sizes": tuple(sizes)})
    result = do_run(tmp_path, table=table, members=members)
    assert result.classes() == classes


@pytest.mark.parametrize("value", [None, ""])
def test_a_missing_or_empty_variable_stops_before_any_request(tmp_path, value):
    """The failure is named and nothing is sent."""
    result = do_run(tmp_path, env=environment(value))
    assert result.classes() == ["key_missing"]
    assert result.api.requests == []


@pytest.mark.parametrize("value", ["made up key", "made\tup", "made\nup", "madé-up"])
def test_a_refused_value_is_never_shown(tmp_path, capsys, value):
    """No message or file holds any part of a refused value."""
    result = do_run(tmp_path, env=environment(value))
    assert result.classes() == ["key_refused"]
    assert result.api.requests == []
    output = capsys.readouterr()
    # The value as it is, and as the JSON files would escape it.
    forms = [value, json.dumps(value)[1:-1]]
    written = result.written()
    assert written
    for form in forms:
        assert form not in output.out + output.err
        assert all(form.encode("utf-8") not in data for data in written)


def test_the_shipped_table_holds_the_listed_limits_and_columns():
    """The limits are the listed count and total; each column is in the header."""
    table = script.MAPPING
    assert table is not None
    assert table.max_members == len(script.MEMBER_SIZES) == 14
    assert table.max_unpacked_bytes == sum(script.MEMBER_SIZES) == 22475102
    header = next(
        csv.reader(io.StringIO(read_fixture("openstates_synthetic_bulk_row.csv")))
    )
    needed = [table.identifier_column, table.session_column]
    needed += [column for column, _ in table.fields]
    assert set(needed) <= set(header)


def test_the_shipped_table_checks_the_bulk_file_before_the_key(tmp_path):
    """With MAPPING as shipped, a bulk file that is not the pinned one stops first."""
    env = environment()
    api = FakeApi()
    clone = tmp_path / "clone"
    code = script.run(
        tmp_path / "bulk.zip",
        tmp_path / "outside",
        clone,
        script.MAPPING,
        script.BULK_PIN,
        env,
        api,
        lambda seconds: None,
        lambda: START,
    )
    run_dir = clone / "docs" / "data" / "L325_run" / START.strftime("%Y%m%dT%H%M%SZ")
    report = json.loads((run_dir / "run_report.json").read_bytes())
    assert code != 0
    assert report["steps"]["mapping"] == "success"
    assert [f["failure_class"] for f in report["failures"]] == ["bad_bulk_file"]
    assert env.asked == []
    assert script.KEY_VARIABLE in list(env)
    assert api.requests == []


def test_the_shipped_table_compares_each_mapped_field(tmp_path):
    """A synthetic member read by the shipped table gives one entry per field."""
    result = do_run(tmp_path, table=script.MAPPING)
    assert result.code == 0
    entries = json.loads((result.run_dir / "sample_comparison.json").read_bytes())
    fields = [field for _, field in script.COMPARED_FIELDS]
    assert len(entries) == 10 * len(fields)
    assert {entry["field"] for entry in entries} == set(fields)
    keys = {"identifier", "field", "result", "live_sha256", "bulk_sha256"}
    assert all(set(entry) == keys for entry in entries)


class FakeReply:
    """A made-up reply of an opener."""

    def __init__(self, body=b"{}", unread=0):
        """Keep the body and the count of bytes never received."""
        self.status = 200
        self.length = unread
        self._body = body

    def __enter__(self):
        """Give the reply to the with block."""
        return self

    def __exit__(self, *details):
        """Close nothing."""
        return False

    def read(self, limit):
        """Return at most the asked number of bytes."""
        return self._body[:limit]


class FakeOpener:
    """A made-up opener that records what it is asked to open."""

    def __init__(self, outcome):
        """Take a reply to return or an error to raise."""
        self.outcome = outcome
        self.requests = []

    def open(self, request, timeout):
        """Record the request, then answer or raise."""
        self.requests.append(request)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def use_opener(monkeypatch, outcome):
    """Put a made-up opener in place of the real one."""
    opener = FakeOpener(outcome)
    monkeypatch.setattr(script, "build_opener", lambda: opener)
    return opener


def http_error(status, headers=None):
    """Return a made-up HTTP error."""
    return urllib.error.HTTPError(
        BATCH_URL, status, "SYNTHETIC", headers or {}, io.BytesIO()
    )


def test_the_transport_sends_the_key_in_the_header_only(monkeypatch):
    """The one function that sends the key puts it nowhere else."""
    opener = use_opener(monkeypatch, FakeReply(b"[1]"))
    url = BATCH_URL
    response = script.urllib_transport(url, MADE_UP_KEY, 1.0)
    assert response == script.Response(200, b"[1]")
    (request,) = opener.requests
    assert request.full_url == url
    assert request.get_header("X-api-key") == MADE_UP_KEY
    assert MADE_UP_KEY not in request.full_url
    assert request.data is None


def test_the_transport_refuses_another_host_without_opening(monkeypatch):
    """Nothing is opened for a wrong host."""
    opener = use_opener(monkeypatch, FakeReply())
    with pytest.raises(script.StepError) as caught:
        script.urllib_transport("https://example.invalid/bills", MADE_UP_KEY, 1.0)
    assert caught.value.failure_class == "wrong_host"
    assert opener.requests == []


@pytest.mark.parametrize(
    ("outcome", "failure_class"),
    [
        (http_error(302), "redirect"),
        (http_error(401), "bad_key"),
        (urllib.error.URLError(TimeoutError()), "timeout"),
        (urllib.error.URLError("SYNTHETIC"), "network_error"),
        (TimeoutError(), "timeout"),
        (ConnectionError(), "network_error"),
        (FakeReply(b"x" * (script.MAX_BODY_BYTES + 1)), "response_too_large"),
        (FakeReply(b"{", unread=5), "incomplete_response"),
    ],
)
def test_the_transport_names_each_failure(monkeypatch, outcome, failure_class):
    """Errors and bad bodies come out as classes."""
    use_opener(monkeypatch, outcome)
    with pytest.raises(script.StepError) as caught:
        script.urllib_transport(BATCH_URL, MADE_UP_KEY, 1.0)
    assert caught.value.failure_class == failure_class


@pytest.mark.parametrize(("status", "kept"), [(429, "30"), (503, None)])
def test_retry_after_is_kept_for_a_429_only(monkeypatch, status, kept):
    """Another status drops the header."""
    use_opener(monkeypatch, http_error(status, {"Retry-After": "30"}))
    with pytest.raises(script.StepError) as caught:
        script.urllib_transport(BATCH_URL, MADE_UP_KEY, 1.0)
    assert caught.value.retry_after == kept


@pytest.mark.parametrize(("status", "kept"), [(429, "30"), (400, None)])
def test_the_report_holds_retry_after_for_a_429_only(tmp_path, status, kept):
    """The report follows the same rule."""
    error = script.StepError(script.status_failure_class(status), status, "30")
    result = do_run(tmp_path, api=FakeApi(failing(error)))
    assert result.report["retry_after"] == kept


def test_a_run_folder_that_cannot_be_made_prints_one_line(tmp_path, capsys):
    """A file where the folder should be gives a named failure, no traceback."""
    clone = tmp_path / "clone"
    (clone / "docs").mkdir(parents=True)
    (clone / "docs" / "data").write_bytes(b"")
    env = environment()
    code = script.run(
        tmp_path / "bulk.zip",
        tmp_path / "outside",
        clone,
        mapping(),
        script.BULK_PIN,
        env,
        FakeApi(),
        lambda seconds: None,
        lambda: START,
    )
    error = capsys.readouterr().err
    assert code == 1
    assert error == "FAILED step=arguments class=run_folder_unwritable\n"
    assert env.asked == []


def test_a_report_that_cannot_be_written_prints_one_line(tmp_path, monkeypatch, capsys):
    """The run fails by name after the key was read, with no traceback."""
    write = script.Output.write

    def refuse_report(self, path, data):
        """Fail only for the report."""
        if path.name == "run_report.json":
            raise OSError("SYNTHETIC")
        write(self, path, data)

    monkeypatch.setattr(script.Output, "write", refuse_report)
    clone = tmp_path / "clone"
    bulk, pin = make_zip(tmp_path / "bulk", {MEMBER: csv_bytes(bulk_rows())})
    code = script.run(
        bulk,
        tmp_path / "outside",
        clone,
        mapping(),
        pin,
        environment(),
        FakeApi(),
        lambda seconds: None,
        lambda: START,
    )
    error = capsys.readouterr().err
    assert code == 1
    assert error == "FAILED step=report class=report_unwritable\n"


def test_only_the_one_variable_is_read_and_it_is_removed(tmp_path):
    """No other name is asked for, and the key leaves the environment."""
    result = do_run(tmp_path)
    assert set(result.env.asked) == {"OPENSTATES_API_KEY"}
    assert "OPENSTATES_API_KEY" not in list(result.env)


def test_proxy_lookup_is_off(monkeypatch):
    """A proxy variable is not picked up."""
    monkeypatch.setenv("HTTPS_PROXY", "http://example.invalid:9")
    handlers = script.build_opener().handlers
    proxies = [
        h.proxies for h in handlers if isinstance(h, urllib.request.ProxyHandler)
    ]
    assert all(found == {} for found in proxies)


def test_the_key_goes_in_the_header_only(tmp_path, capsys):
    """No address, output, message or file holds the key."""
    request = script.build_request(BATCH_URL, MADE_UP_KEY)
    assert request.get_header("X-api-key") == MADE_UP_KEY
    assert MADE_UP_KEY not in request.full_url
    result = do_run(tmp_path)
    assert all(key == MADE_UP_KEY for _, key in result.api.requests)
    assert all(MADE_UP_KEY not in url for url, _ in result.api.requests)
    assert all(MADE_UP_KEY.encode() not in data for data in result.written())
    assert all(b"X-API-KEY" not in data for data in result.written())
    output = capsys.readouterr()
    assert MADE_UP_KEY not in output.out + output.err


def test_a_refused_key_is_never_tried_in_the_address(tmp_path):
    """After a 401 the run stops; no request carries the key as a parameter."""
    error = script.StepError("bad_key", 401)
    api = FakeApi(failing(error, path="/jurisdictions"))
    result = do_run(tmp_path, api=api)
    assert result.classes() == ["bad_key"]
    assert len(api.requests) == 1
    assert all("apikey" not in url for url, _ in api.requests)


@pytest.mark.parametrize(
    "url",
    [
        "http://v3.openstates.org/bills",
        "https://example.invalid/bills",
        "https://someone@v3.openstates.org/bills",
        "https://v3.openstates.org:8443/bills",
    ],
)
def test_only_https_to_the_one_host_is_allowed(url):
    """Any other address is refused before it is sent."""
    with pytest.raises(script.StepError) as caught:
        script.check_address(url)
    assert caught.value.failure_class == "wrong_host"


def test_a_redirect_is_not_followed(tmp_path):
    """A redirect is a named failure."""
    with pytest.raises(script.StepError) as caught:
        script.NoRedirect().redirect_request(
            None, None, 302, "", {}, "https://example.invalid/"
        )
    assert caught.value.failure_class == "redirect"
    api = FakeApi(lambda url, count: script.Response(302, b""))
    result = do_run(tmp_path, api=api)
    assert result.classes() == ["redirect"]
    assert len(api.requests) == 1


def test_an_echoed_key_stops_the_write(tmp_path):
    """An answer that holds the key is not written anywhere."""
    api = FakeApi(lambda url, count: answer({"echo": MADE_UP_KEY}))
    result = do_run(tmp_path, api=api)
    assert result.classes() == ["key_echoed"]
    assert all(MADE_UP_KEY.encode() not in data for data in result.written())
    output = script.Output()
    output.key = MADE_UP_KEY
    target = tmp_path / "refused.txt"
    with pytest.raises(script.StepError):
        output.write(target, MADE_UP_KEY.encode())
    assert not target.exists()


def test_a_report_that_would_hold_the_key_is_written_without_it(tmp_path):
    """A header value that echoes the key is dropped from the report."""
    error = script.StepError("quota", 429, MADE_UP_KEY)
    result = do_run(tmp_path, api=FakeApi(failing(error)))
    assert result.report["retry_after"] is None
    assert result.classes() == ["quota", "key_echoed"]
    assert all(MADE_UP_KEY.encode() not in data for data in result.written())


@pytest.mark.parametrize(
    ("failure_class", "status"), [("bad_key", 401), ("bad_key", 403), ("quota", 429)]
)
def test_refusals_are_not_retried(tmp_path, failure_class, status):
    """401, 403 and 429 stop the run after one request."""
    api = FakeApi(failing(script.StepError(failure_class, status)))
    result = do_run(tmp_path, api=api)
    assert result.classes() == [failure_class]
    assert len(api.urls("/bills")) == 1


@pytest.mark.parametrize(
    ("failure_class", "status"),
    [
        ("timeout", None),
        ("network_error", None),
        ("incomplete_response", 200),
        ("http_500", 500),
    ],
)
def test_passing_failures_are_retried_twice(tmp_path, failure_class, status):
    """Two failures are retried; a third stops the run."""
    error = script.StepError(failure_class, status)
    recovered = do_run(tmp_path / "two", api=FakeApi(failing(error, times=2)))
    assert recovered.code == 0
    assert len(recovered.api.urls("/bills")) == 7
    api = FakeApi(failing(error, times=3))
    stopped = do_run(tmp_path / "three", api=api)
    assert stopped.classes() == [failure_class]
    assert len(api.urls("/bills")) == 3


def test_no_more_than_twenty_requests_are_sent():
    """The twenty-first request is refused before it is sent."""
    api = FakeApi(lambda url, count: answer({}))
    fetcher = script.Fetcher(api, lambda seconds: None, MADE_UP_KEY)
    for _ in range(20):
        fetcher.fetch(BATCH_URL)
    with pytest.raises(script.StepError) as caught:
        fetcher.fetch(BATCH_URL)
    assert caught.value.failure_class == "request_limit"
    assert len(api.requests) == 20


def test_requests_are_six_seconds_apart(tmp_path):
    """There is one pause of six seconds before each request after the first."""
    result = do_run(tmp_path)
    assert result.sleeps == [6.0] * (len(result.api.requests) - 1)


def test_a_batch_address_asks_for_ten_identifiers_on_one_page():
    """Jurisdiction, session, ten identifier pairs, per_page and page only."""
    asked = [f"SYN {n:04d}" for n in range(1, 11)]
    url = script.batch_url(SESSION, asked)
    assert urllib.parse.urlsplit(url).path == "/bills"
    pairs = query_of(url)
    assert pairs == (
        [("jurisdiction", "Wisconsin"), ("session", SESSION)]
        + [("identifier", identifier) for identifier in asked]
        + [("per_page", "10"), ("page", "1")]
    )
    names = {name for name, _ in pairs}
    assert not names & {"sort", "include", "apikey"}
    assert MADE_UP_KEY not in url


def test_the_five_batches_ask_for_the_selection_in_order(tmp_path):
    """Batch n asks for identifiers 10n-9 to 10n of the selection."""
    result = do_run(tmp_path)
    asked = [identifiers_of(url) for url in result.api.urls("/bills")]
    selected = result.report["selected_identifiers"]
    assert asked == [selected[i : i + 10] for i in range(0, 50, 10)]
    assert selected == [f"SYN {n:04d}" for n in range(1, 51)]


def test_the_five_batches_stay_within_the_limit_and_the_spacing(tmp_path):
    """One lookup and five batches: six requests, six seconds apart."""
    result = do_run(tmp_path)
    assert len(result.api.urls("/bills")) == 5
    assert len(result.api.requests) == 6 <= script.MAX_REQUESTS
    assert result.sleeps == [6.0] * 5


def test_the_report_records_the_selection(tmp_path):
    """The report names the selection, the batch constants and N, not a sort."""
    members = {MEMBER: csv_bytes(bulk_rows(range(1, 101)))}
    result = do_run(tmp_path, members=members)
    assert result.code == 0
    report = result.report
    assert report["selection"] == "bulk_identifiers"
    assert report["batch_size"] == 10
    assert report["batches"] == 5
    assert report["bulk_identifier_count"] == 100
    assert report["selected_identifiers"] == [f"SYN {n:04d}" for n in range(1, 101, 2)]
    assert not {"sort", "per_page", "pages"} & set(report)
    ids = (result.run_dir / "ids.txt").read_text().splitlines()
    assert ids == report["selected_identifiers"]


@pytest.mark.parametrize(
    ("count", "positions"),
    [
        (50, list(range(50))),
        (51, list(range(50))),
        (2655, [i * 2655 // 50 for i in range(50)]),
    ],
)
def test_the_fifty_positions_of_the_sorted_identifiers(count, positions):
    """Positions floor(i * N / 50) of the sorted list, whatever the given order."""
    identifiers = [f"SYN {n:04d}" for n in range(count - 1, -1, -1)]
    assert script.select_identifiers(identifiers) == [f"SYN {n:04d}" for n in positions]


def test_the_positions_for_2655_identifiers_by_hand():
    """A few positions worked out by hand: 0, 53, 106 and 2601."""
    selected = script.select_identifiers([f"SYN {n:04d}" for n in range(2655)])
    assert [selected[i] for i in (0, 1, 2, 49)] == [
        "SYN 0000",
        "SYN 0053",
        "SYN 0106",
        "SYN 2601",
    ]


def test_49_identifiers_are_fewer_than_50():
    """N under 50 stops with its own class."""
    with pytest.raises(script.StepError) as caught:
        script.select_identifiers([f"SYN {n:04d}" for n in range(49)])
    assert caught.value.failure_class == "fewer_than_50"


def test_duplicates_are_dropped_before_the_positions_are_taken():
    """Repeats change neither N nor the positions."""
    distinct = [f"SYN {n:04d}" for n in range(60)]
    repeated = distinct + distinct[:30]
    assert script.select_identifiers(repeated) == script.select_identifiers(distinct)
    with pytest.raises(script.StepError) as caught:
        script.select_identifiers(distinct[:49] * 2)
    assert caught.value.failure_class == "fewer_than_50"


def test_fewer_than_50_bulk_identifiers_stop_before_the_key(tmp_path):
    """The selection runs before the key is read and sends nothing."""
    result = do_run(tmp_path, members={MEMBER: csv_bytes(bulk_rows(range(1, 50)))})
    assert result.classes() == ["fewer_than_50"]
    assert result.report["steps"]["selection"] == "failure"
    assert result.report["bulk_identifier_count"] == 49
    assert result.env.asked == []
    assert result.api.requests == []


def test_rows_in_any_order_give_the_same_kept_output(tmp_path):
    """Each batch is sorted by identifier; the answer's row order is not used."""

    def reversed_rows(url, count):
        """Answer each batch with its rows in reverse order."""
        if "/bills?" not in url:
            return None
        return page_of([bill(number_of(i)) for i in reversed(identifiers_of(url))])

    plain = do_run(tmp_path / "plain")
    turned = do_run(tmp_path / "turned", api=FakeApi(reversed_rows))
    assert turned.code == 0
    for name in ("ids.txt", "sample_comparison.json", "run_summary.json"):
        assert (plain.run_dir / name).read_bytes() == (
            turned.run_dir / name
        ).read_bytes()
    plain_values = (plain.held_dir / "sample_values.json").read_bytes()
    assert plain_values == (turned.held_dir / "sample_values.json").read_bytes()


def test_no_wisconsin_result_records_names_only(tmp_path):
    """The miss report holds the jurisdiction names and nothing else."""
    value = jurisdictions()
    del value["results"][1]
    api = FakeApi(lambda url, count: answer(value))
    result = do_run(tmp_path, api=api)
    assert result.classes() == ["jurisdiction_not_found"]
    assert result.report["lookup_miss"] == {
        "jurisdiction_names": ["SYNTHETIC Other State"]
    }
    assert api.urls("/bills") == []


def test_wisconsin_on_a_second_page_is_found(tmp_path):
    """More pages are asked for only while the state is not found."""
    first = jurisdictions()
    del first["results"][1]
    first["pagination"]["max_page"] = 2

    def override(url, count):
        """Answer page one without the state."""
        if "/jurisdictions?" in url and url.endswith("page=1"):
            return answer(first)
        return None

    result = do_run(tmp_path, api=FakeApi(override))
    assert result.code == 0
    assert len(result.api.urls("/jurisdictions")) == 2


@pytest.mark.parametrize(
    ("names", "failure_class"),
    [
        (["SYNTHETIC Special Session"], "session_not_found"),
        (
            ["2023-2024 Regular Session", "Wisconsin 2023-2024 Regular Session"],
            "session_not_unique",
        ),
    ],
)
def test_zero_or_two_session_matches_stop(tmp_path, names, failure_class):
    """The miss report holds session names and identifiers only."""
    result = do_run(tmp_path, api=FakeApi(with_sessions(names)))
    assert result.classes() == [failure_class]
    sessions = result.report["lookup_miss"]["sessions"]
    assert [set(item) for item in sessions] == [{"name", "identifier"}] * len(names)
    assert result.api.urls("/bills") == []


def test_a_session_name_with_the_state_prefix_matches(tmp_path):
    """A leading state name is removed before the names are compared."""
    api = FakeApi(with_sessions(["Wisconsin 2023-2024 Regular Session"]))
    assert do_run(tmp_path, api=api).code == 0


@pytest.mark.parametrize(
    ("change", "failure_class"),
    [
        (lambda bills: page_of(bills, max_page=2), "selection_mismatch"),
        (lambda bills: page_of(bills, total_items=11), "selection_mismatch"),
        (lambda bills: page_of(bills[:9]), "selection_mismatch"),
        (lambda bills: page_of(bills + [bill(99)]), "selection_mismatch"),
        (lambda bills: page_of(bills[:9] + [bill(99)]), "selection_mismatch"),
        (lambda bills: page_of(bills[:9] + bills[:1]), "repeated_bill"),
        (lambda bills: page_of(bills[:9] + [{"id": "x"}]), "missing_field"),
        (lambda bills: answer({"results": bills}), "bad_data"),
    ],
)
def test_a_bad_batch_stops_the_run(tmp_path, change, failure_class):
    """Nothing is trimmed, filtered or taken as an empty result."""
    result = do_run(tmp_path, api=FakeApi(on_bills(change)))
    assert result.classes() == [failure_class]
    assert not (result.run_dir / "ids.txt").exists()


def test_a_mismatch_lists_the_identifiers_asked_for_and_returned(tmp_path):
    """The report holds identifiers only, for the one batch."""
    change = on_bills(lambda bills: page_of(bills[:9] + [bill(99)]), batch=2)
    result = do_run(tmp_path, api=FakeApi(change))
    assert result.classes() == ["selection_mismatch"]
    assert result.report["selection_mismatch"] == {
        "batch": 2,
        "requested": [f"SYN {n:04d}" for n in range(11, 21)],
        "returned": [f"SYN {n:04d}" for n in [*range(11, 20), 99]],
    }
    assert b"SYNTHETIC title" not in (result.run_dir / "run_report.json").read_bytes()


def with_id(number, id_number):
    """Return a made-up bill whose id is that of another bill."""
    value = bill(number)
    value["id"] = bill(id_number)["id"]
    return value


@pytest.mark.parametrize(
    "change",
    [
        lambda bills: page_of(bills[:9] + [bill(1)]),
        lambda bills: page_of(bills[:9] + [with_id(20, 1)]),
        lambda bills: page_of([with_id(number_of(b["identifier"]), 1) for b in bills]),
    ],
    ids=["identifier", "id", "id_in_every_row"],
)
def test_a_bill_of_an_earlier_batch_is_a_repeated_bill(tmp_path, change):
    """The repeat check runs before the batch's set is compared."""
    result = do_run(tmp_path, api=FakeApi(on_bills(change, batch=2)))
    assert result.classes() == ["repeated_bill"]
    assert result.report["selection_mismatch"] is None
    assert not (result.run_dir / "ids.txt").exists()


@pytest.mark.parametrize("field", ["size", "sha256"])
def test_a_bulk_file_that_is_not_the_pinned_one_is_refused(tmp_path, field):
    """A wrong size or sha256 stops before the key is read."""
    path, pin = make_zip(tmp_path, {MEMBER: csv_bytes(bulk_rows())})
    wrong = {"size": pin.size + 1, "sha256": "0" * 64}[field]
    changed = script.BulkPin(**{"size": pin.size, "sha256": pin.sha256, field: wrong})
    with pytest.raises(script.StepError) as caught:
        script.read_bulk(path, mapping(), changed)
    assert caught.value.failure_class == "bad_bulk_file"


@pytest.mark.parametrize("value", ["", "synthetic-session-b"])
def test_a_bulk_file_without_one_session_stops_before_the_key(tmp_path, value):
    """An empty or second session value fails the bulk check."""
    rows = bulk_rows()
    rows[0]["session_identifier"] = value
    result = do_run(tmp_path, members={MEMBER: csv_bytes(rows)})
    assert result.classes() == ["bulk_session_differs"]
    assert result.env.asked == []


def test_a_bulk_file_of_another_session_stops_before_the_bills(tmp_path):
    """The bulk session value must agree with the session the API names."""
    rows = bulk_rows()
    for row in rows:
        row["session_identifier"] = "synthetic-session-z"
    result = do_run(tmp_path, members={MEMBER: csv_bytes(rows)})
    assert result.classes() == ["bulk_session_differs"]
    assert result.api.urls("/bills") == []


@pytest.mark.parametrize(
    "name",
    ["../up.csv", "/root.csv", "a\\b.csv", "c:drive.csv", "folder/../up.csv"],
)
def test_unsafe_member_names_are_refused(name):
    """Only a plain relative name passes."""
    assert not script.is_safe_member_name(name)


@pytest.mark.parametrize(
    ("members", "table"),
    [
        ({MEMBER: b"x" * 200}, {"max_unpacked_bytes": 100}),
        ({MEMBER: b"x", "other.csv": b"x"}, {"max_members": 1}),
        ({MEMBER: b"x", "second_made_up_bills.csv": b"x"}, {}),
        ({"other.csv": b"x"}, {}),
        ({MEMBER: b"x", "../up.csv": b"x"}, {}),
    ],
)
def test_a_zip_outside_its_limits_is_refused(tmp_path, members, table):
    """Size, count, name and matching limits fail closed."""
    path, pin = make_zip(tmp_path, members)
    with pytest.raises(script.StepError) as caught:
        script.read_bulk(path, mapping(**table), pin)
    assert caught.value.failure_class == "bad_bulk_file"


def test_a_missing_expected_column_stops_the_run(tmp_path):
    """A column named in the mapping table must be in the header."""
    table = mapping(fields=(("made_up_absent", "title"),))
    result = do_run(tmp_path, table=table)
    assert result.classes() == ["missing_field"]
    assert result.api.requests == []


def test_the_ten_sample_positions():
    """Positions 1, 6 and so on to 46 of the sorted identifiers."""
    identifiers = [f"SYN {n:04d}" for n in range(50, 0, -1)]
    expected = [f"SYN {n:04d}" for n in range(1, 47, 5)]
    assert script.sample_identifiers(identifiers) == expected


@pytest.mark.parametrize(
    ("api_text", "bulk_text", "result"),
    [
        ("a", "a", "same"),
        ("", "", "same"),
        ("a", "", "missing_in_bulk"),
        ("", "a", "missing_in_api"),
        ("a", "A", "differs"),
    ],
)
def test_each_comparison_result(api_text, bulk_text, result):
    """Values are compared as given."""
    assert script.compare_value(api_text, bulk_text) == result


def test_an_api_value_becomes_text_by_one_rule():
    """Strings stay, nothing is empty and other values are compact JSON."""
    assert script.text_of(" a ") == " a "
    assert script.text_of(None) == ""
    assert script.text_of(["b", "a"]) == '["b","a"]'


def test_a_selected_bill_the_api_does_not_return_is_a_mismatch(tmp_path):
    """It is selection_mismatch, not missing_in_api, and is not replaced."""
    change = on_bills(lambda bills: page_of(bills[1:]), batch=5)
    result = do_run(tmp_path, api=FakeApi(change))
    assert result.classes() == ["selection_mismatch"]
    assert result.report["selection_mismatch"]["returned"] == [
        f"SYN {n:04d}" for n in range(42, 51)
    ]
    assert not (result.run_dir / "run_summary.json").exists()


@pytest.mark.parametrize("inside", ["bulk_file", "out_dir"])
def test_a_path_inside_the_clone_is_refused(tmp_path, capsys, inside):
    """Neither the bulk file nor the held folder may be in the repository."""
    clone = tmp_path / "clone"
    clone.mkdir()
    paths = {"bulk_file": tmp_path / "bulk.zip", "out_dir": tmp_path / "outside"}
    paths[inside] = clone / "within"
    env = environment()
    code = script.run(
        paths["bulk_file"],
        paths["out_dir"],
        clone,
        mapping(),
        script.BULK_PIN,
        env,
        FakeApi(),
        lambda seconds: None,
        lambda: START,
    )
    assert code != 0
    assert f"{inside}_inside_clone" in capsys.readouterr().err
    assert env.asked == []
    assert not (clone / "docs").exists()


def test_comparing_two_runs_reads_no_variable_and_sends_nothing(tmp_path, monkeypatch):
    """The comparison reads the committed files only."""
    first = do_run(tmp_path, start=START)
    second = do_run(tmp_path, start=LATER)
    watched = environment()
    clone = tmp_path / "clone"
    monkeypatch.setattr(script.os, "environ", watched)
    monkeypatch.setattr(script, "build_opener", refuse_connection)
    monkeypatch.setattr(script, "__file__", str(clone / "connectors" / "x.py"))
    stamps = [first.run_dir.name, second.run_dir.name]
    arguments = ["--bulk-file", "unused", "--out-dir", "unused", "--compare"]
    assert script.main(arguments + stamps) == 0
    # The argument parser may read a terminal size name; the key name is never asked.
    assert script.KEY_VARIABLE not in watched.asked
    name = f"compare_{stamps[0]}_{stamps[1]}.json"
    compared = json.loads((first.run_dir.parent / name).read_bytes())
    assert compared["same_identifiers"] is True
    assert compared["id_counts"] == [50, 50]


def test_runs_with_different_identifiers_do_not_pass(tmp_path):
    """The differing identifiers are listed."""
    first = do_run(tmp_path, start=START)
    second = do_run(tmp_path, start=LATER)
    ids = second.run_dir / "ids.txt"
    ids.write_bytes(ids.read_bytes().replace(b"SYN 0050", b"SYN 0099"))
    clone = tmp_path / "clone"
    stamps = (first.run_dir.name, second.run_dir.name)
    assert script.compare_runs(clone, *stamps) == 1
    name = f"compare_{stamps[0]}_{stamps[1]}.json"
    compared = json.loads((first.run_dir.parent / name).read_bytes())
    assert compared["differing_identifiers"] == ["SYN 0050", "SYN 0099"]


def test_a_comparison_that_cannot_be_written_prints_one_line(
    tmp_path, monkeypatch, capsys
):
    """The comparison fails by name, with no traceback."""
    first = do_run(tmp_path, start=START)
    second = do_run(tmp_path, start=LATER)

    def refuse(self, path, data):
        """Fail as a file system would."""
        raise OSError("SYNTHETIC")

    monkeypatch.setattr(script.Output, "write", refuse)
    capsys.readouterr()
    stamps = (first.run_dir.name, second.run_dir.name)
    assert script.compare_runs(tmp_path / "clone", *stamps) == 1
    output = capsys.readouterr()
    assert output.err == "FAILED step=compare class=compare_unwritable\n"
    assert output.out == ""
    name = f"compare_{stamps[0]}_{stamps[1]}.json"
    assert not (first.run_dir.parent / name).exists()


def test_committed_outputs_hold_no_title_and_no_bulk_file_name(tmp_path):
    """Only identifiers, field names, results, counts and hashes are committed."""
    result = do_run(tmp_path)
    for path in result.run_dir.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            assert b"SYNTHETIC title" not in data
            assert BULK_NAME.encode() not in data
            assert MEMBER.encode() not in data
