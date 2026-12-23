"""Offline tests for the Legistar connector's reference model (ticket L328).

Every reply here is synthetic: written by hand and copied from no source. A pass
shows that the model keeps the stated rules over those reply shapes. It shows
nothing about the real service and nothing about the Kotlin connector. Any real
network connection fails the test.
"""

import importlib.util
import json
import re
import socket
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

CONNECTORS = Path(__file__).resolve().parent.parent
MODEL = CONNECTORS / "legistar_connector_model.py"
CHECKER = CONNECTORS / "check_civic_record.py"
FIXTURES = CONNECTORS / "fixtures"
REGISTRY = CONNECTORS / "registry" / "legistar_registry_example.json"
APPROVED = CONNECTORS / "registry" / "legistar_approved_municipalities.json"
SCHEMA_DIR = CONNECTORS.parent / "schemas" / "civic_record"
SCHEMA = SCHEMA_DIR / "civic_record.schema.json"
DECISION_RECORD = CONNECTORS.parent / "docs/adr/0010-supported-jurisdiction-set.md"
LEGISTAR_ROW = r"Legistar Web API, JSON \(`([a-z0-9]+)`\)"

TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
REPLY_SECONDS = 2
FOUR_FIELDS = {"municipality", "source_id", "source_link", "retrieved_at"}
CASES = {
    "page_of_matters",
    "last_short_page",
    "empty_page",
    "empty_first_page",
    "timeout",
    "http_401",
    "http_403",
    "http_429_then_page",
    "http_500",
    "malformed_reply",
    "duplicate_id",
}
# L323's validated pair (docs/data/LEGISTAR_SOURCE_TERMS.md, "Chosen
# municipalities"): client, municipality and base address. Used only to build
# test entries. It is not the approved list.
PAIR = [
    ("madison", "Madison", "https://webapi.legistar.com/v1/madison"),
    ("seattle", "Seattle", "https://webapi.legistar.com/v1/seattle"),
]
# The retry rule of validate_legistar.py: (failure class, status, retried).
RETRY_RULE = [
    ("timeout", None, True),
    ("network_error", None, True),
    ("incomplete_response", None, True),
    ("http_429", 429, True),
    ("http_500", 500, True),
    ("http_503", 503, True),
    ("http_401", 401, False),
    ("http_403", 403, False),
    ("http_404", 404, False),
    ("not_https", 302, False),
    ("response_too_large", 200, False),
]
BAD_BODIES = [
    ("<html>SYNTHETIC not json</html>", "bad_data"),
    ('{"MatterId": 1}', "unexpected_shape"),
    ('[{"MatterTitle": "SYNTHETIC"}]', "missing_field"),
    ('[{"MatterId": "9100001"}]', "unexpected_shape"),
    ('[{"MatterId": 2}, {"MatterId": 1}]', "order_violation"),
    ("[1]", "unexpected_shape"),
]


def load_module(name, path):
    """Import a module from its file."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


model = load_module("legistar_connector_model", MODEL)
checker = load_module("check_civic_record", CHECKER)
builder = load_module("approved_list_adr_reader", CONNECTORS / "build_zip_lookup.py")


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


def read(path):
    """Read one JSON file."""
    return json.loads(path.read_text(encoding="utf-8"))


def example_entry():
    """Return a fresh copy of the synthetic registry entry."""
    return read(REGISTRY)["entry"]


def load_case(name):
    """Read one connector fixture by its case name."""
    return read(FIXTURES / f"legistar_connector_{name}.json")


def fixture_names():
    """List the connector fixtures on disk by case name."""
    paths = FIXTURES.glob("legistar_connector_*.json")
    return {path.stem.removeprefix("legistar_connector_") for path in paths}


class Clock:
    """A clock that moves one second at each reading."""

    def __init__(self):
        """Start at a fixed time."""
        self.moment = datetime(2030, 1, 1, tzinfo=timezone.utc)

    def __call__(self):
        """Return the next time."""
        self.moment += timedelta(seconds=1)
        return self.moment


def run_case(case, entry=None):
    """Run the model over one case and return its parts."""
    sleeps = []
    replies = model.Replies(case["replies"])
    entry = example_entry() if entry is None else entry
    connector = model.Connector(entry, replies, sleeps.append, Clock())
    records, failure = connector.collect(case["wanted"])
    return SimpleNamespace(
        connector=connector,
        replies=replies,
        sleeps=sleeps,
        records=records,
        failure=failure,
    )


def test_the_fixtures_on_disk_are_the_cases_the_tests_name():
    """No fixture is left unused, and none is missing."""
    assert fixture_names() == CASES


def test_the_synthetic_entry_is_usable():
    """The example entry passes the model's entry check."""
    entry = example_entry()
    model.check_entry(entry)
    assert entry["client"] == "examplecity"


@pytest.mark.parametrize("name", sorted(CASES))
def test_each_case_gives_its_expected_result(name):
    """Each fixture gives its expected records, attempts and failure class."""
    case = load_case(name)
    result = run_case(case)
    expected = case["expected"]
    assert [r["source_id"] for r in result.records] == expected["source_ids"]
    assert result.failure == expected["failure_class"]
    assert result.connector.attempts == expected["attempts"]
    assert len(result.replies.calls) == expected["attempts"]


@pytest.mark.parametrize("name", sorted(CASES))
def test_every_record_passes_the_civic_record_checker(name):
    """Each record the model returns is valid under the L327 schema."""
    schema = read(SCHEMA)
    for record in run_case(load_case(name)).records:
        assert checker.check_record(schema, record) == []


def test_only_an_empty_first_page_means_the_source_answered_with_nothing():
    """No failure and no records is that one case; the others differ."""
    nothing = run_case(load_case("empty_first_page"))
    exhausted = run_case(load_case("empty_page"))
    failed = run_case(load_case("timeout"))
    assert (nothing.records, nothing.failure) == ([], None)
    assert exhausted.failure is None
    assert 0 < len(exhausted.records) < load_case("empty_page")["wanted"]
    assert (failed.records, failed.failure) == ([], "timeout")


def test_a_failure_after_records_keeps_them_and_names_the_failure():
    """A short list with a failure class is partial, not an exhausted source."""
    first = load_case("page_of_matters")["replies"][0]
    case = {"replies": [first, {"status": 404}], "wanted": 5}
    result = run_case(case)
    assert len(result.records) == 3
    assert result.failure == "http_404"


def test_a_record_has_the_four_observed_fields_and_no_official_page_key():
    """The record holds only the four fields L323 stored."""
    result = run_case(load_case("page_of_matters"))
    assert len(result.records) == 3
    for record in result.records:
        assert set(record) == FOUR_FIELDS


def test_no_fixture_or_registry_file_has_an_official_page_key():
    """The key is absent everywhere, and not set empty."""
    paths = [REGISTRY, APPROVED, *FIXTURES.glob("legistar_connector_*.json")]
    for path in paths:
        assert "official_page_link" not in path.read_text(encoding="utf-8"), path.name


def test_every_file_is_marked_synthetic_and_any_address_is_reserved():
    """Each file says it is synthetic, and each address is on example.invalid."""
    paths = [REGISTRY, *FIXTURES.glob("legistar_connector_*.json")]
    for path in paths:
        assert read(path)["synthetic"].startswith("SYNTHETIC"), path.name
        for piece in path.read_text(encoding="utf-8").split('"'):
            if piece.startswith(("http:", "https:")):
                assert piece.startswith("https://example.invalid/"), path.name


def test_the_approved_list_loads_and_every_entry_is_usable():
    """The one config value is a list, and each element is a registry entry."""
    document = read(APPROVED)
    assert set(document) == {"approved_municipalities"}
    entries = document["approved_municipalities"]
    assert isinstance(entries, list)
    for entry in entries:
        model.check_entry(entry)


def test_the_approved_list_is_the_supported_legistar_rows_of_the_record():
    """The list holds ADR 0010's supported Legistar rows, and no others."""
    supported = []
    for line in DECISION_RECORD.read_text(encoding="utf-8").splitlines():
        cells = builder.adr_cells(line) if line.startswith("|") else []
        found = re.fullmatch(LEGISTAR_ROW, cells[1]) if len(cells) == 4 else None
        if found and re.match(builder.ADR_SUPPORTED, cells[2]):
            supported.append((found[1], cells[0]))
    entries = read(APPROVED)["approved_municipalities"]
    assert supported
    assert [(entry["client"], entry["municipality"]) for entry in entries] == supported


@pytest.mark.parametrize(("client", "municipality", "base"), PAIR)
def test_the_validated_pair_runs_from_an_entry_alone(client, municipality, base):
    """The entry alone sets the addresses, the links and the municipality."""
    entry = example_entry()
    entry["client"] = client
    entry["api_root"] = base.removesuffix(f"/{client}")
    entry["municipality"] = municipality
    case = load_case("page_of_matters")
    result = run_case(case, entry)
    assert result.failure is None
    links = [f"{base}/matters/{i}" for i in case["expected"]["source_ids"]]
    assert [record["source_link"] for record in result.records] == links
    assert {record["municipality"] for record in result.records} == {municipality}
    for url, _ in result.replies.calls:
        assert url.startswith(f"{base}/matters?")


def test_the_model_names_neither_city_of_the_pair():
    """Which municipalities are used is configuration, not code."""
    text = MODEL.read_text(encoding="utf-8").lower()
    for client, _, _ in PAIR:
        assert client not in text, client


def test_the_source_link_and_the_municipality_come_from_the_entry():
    """The link is the entry's root, the client and the matter ID."""
    entry = example_entry()
    records = run_case(load_case("page_of_matters")).records
    link = f"{entry['api_root']}/examplecity/matters/9100001"
    assert records[0]["source_link"] == link
    assert {record["municipality"] for record in records} == {entry["municipality"]}


@pytest.mark.parametrize(("failure_class", "status", "expected"), RETRY_RULE)
def test_the_retry_rule(failure_class, status, expected):
    """Three classes, HTTP 429 and 500 or more are retried; 401 and 403 are not."""
    error = model.ModelError(failure_class, status)
    assert model.is_retryable(error) is expected


def test_a_timeout_and_a_bad_token_give_distinct_errors():
    """A timeout is retried; HTTP 401 and 403 are not; the classes differ."""
    timeout = run_case(load_case("timeout"))
    denied = run_case(load_case("http_401"))
    forbidden = run_case(load_case("http_403"))
    failures = [timeout.failure, denied.failure, forbidden.failure]
    assert failures == ["timeout", "http_401", "http_403"]
    assert timeout.connector.attempts == 3
    assert denied.connector.attempts == 1
    assert forbidden.connector.attempts == 1


def test_a_pause_comes_before_every_request_but_the_first():
    """Each request after the first follows the pause the entry sets."""
    result = run_case(load_case("http_500"))
    pause = example_entry()["health_policy"]["pause_seconds"]
    assert len(result.sleeps) == len(result.replies.calls) - 1
    assert set(result.sleeps) == {pause}


def test_a_second_page_skips_the_first_and_asks_for_the_rest():
    """The second page skips three records and asks for two."""
    result = run_case(load_case("last_short_page"))
    first, second = (url for url, _ in result.replies.calls)
    assert "$top=3&$skip=0" in first
    assert "$top=2&$skip=3" in second
    for url in (first, second):
        assert "$filter=MatterId%20gt%200" in url
        assert "$orderby=MatterId%20asc" in url


def test_every_request_carries_the_entry_timeout():
    """The transport is given the entry's timeout at each attempt."""
    result = run_case(load_case("timeout"))
    timeouts = {timeout for _, timeout in result.replies.calls}
    assert timeouts == {example_entry()["health_policy"]["timeout_seconds"]}


@pytest.mark.parametrize(("body", "expected"), BAD_BODIES)
def test_bad_replies_fail_closed(body, expected):
    """A body the model does not expect is a named failure, tried once."""
    case = {"replies": [{"status": 200, "body_text": body}], "wanted": 3}
    result = run_case(case)
    assert result.failure == expected
    assert result.connector.attempts == 1


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("client", "Example City"),
        ("client", ""),
        ("api_root", "http://example.invalid/v1"),
        ("api_root", "https://example.invalid/v1/"),
        ("municipality", " "),
        ("page_size", 0),
        ("page_size", 1001),
        ("max_retries", -1),
        ("max_retries", 11),
        ("pause_seconds", 0.5),
        ("timeout_seconds", 0),
        ("max_body_bytes", 0),
    ],
)
def test_an_unusable_entry_is_refused(key, value):
    """A bad client, root, name or health value stops the model."""
    entry = example_entry()
    if key in entry["health_policy"]:
        entry["health_policy"][key] = value
    else:
        entry[key] = value
    with pytest.raises(model.ModelError) as caught:
        model.check_entry(entry)
    assert caught.value.failure_class == "bad_entry"


def test_ten_retries_are_accepted():
    """The highest number of retries the format allows is usable."""
    entry = example_entry()
    entry["health_policy"]["max_retries"] = 10
    model.check_entry(entry)


@pytest.mark.parametrize("change", ["missing", "extra"])
def test_an_entry_holds_exactly_the_keys_of_the_format(change):
    """A missing key, or a key such as a token, is refused."""
    entry = example_entry()
    if change == "missing":
        del entry["owner"]
    else:
        entry["token"] = "SYNTHETIC"
    with pytest.raises(model.ModelError):
        model.check_entry(entry)


class Timeline:
    """One shared time for a clock, a sleep and a transport."""

    def __init__(self):
        """Start at a fixed time."""
        self.moment = datetime(2030, 1, 1, tzinfo=timezone.utc)

    def __call__(self):
        """Return the time without moving it."""
        return self.moment

    def sleep(self, seconds):
        """Move the time by the pause."""
        self.moment += timedelta(seconds=seconds)


class TimedReplies(model.Replies):
    """Replies that note the shared time at each call, then let time pass."""

    def __init__(self, replies, timeline):
        """Take the replies and the shared timeline."""
        super().__init__(replies)
        self.timeline = timeline
        self.sent = []

    def __call__(self, url, timeout):
        """Note the send time, serve the reply, and let the reply take time."""
        self.sent.append(self.timeline.moment)
        try:
            return super().__call__(url, timeout)
        finally:
            self.timeline.moment += timedelta(seconds=REPLY_SECONDS)


def test_retrieved_at_is_read_after_the_reply():
    """The record time is read after the reply, not at the send."""
    case = load_case("page_of_matters")
    timeline = Timeline()
    replies = TimedReplies(case["replies"], timeline)
    connector = model.Connector(example_entry(), replies, timeline.sleep, timeline)
    records, failure = connector.collect(case["wanted"])
    assert failure is None
    later = replies.sent[0] + timedelta(seconds=REPLY_SECONDS)
    expected = later.strftime(TIME_FORMAT)
    assert {record["retrieved_at"] for record in records} == {expected}


def test_the_model_has_no_network_environment_key_or_write_call():
    """The source has no call that reaches out, reads settings or writes."""
    text = MODEL.read_text(encoding="utf-8")
    for word in (
        "socket",
        "urllib.request",
        "http.client",
        "requests",
        "subprocess",
        "os.environ",
        "getenv",
        "netrc",
        "Authorization",
        "write_text",
        "write_bytes",
        "open(",
    ):
        assert word not in text, word


def test_the_model_uses_only_the_standard_library():
    """Every import in the model is a standard library module."""
    names = set()
    for line in MODEL.read_text(encoding="utf-8").splitlines():
        if line.startswith(("import ", "from ")):
            names.add(line.split()[1].split(".")[0])
    assert names <= set(sys.stdlib_module_names)
