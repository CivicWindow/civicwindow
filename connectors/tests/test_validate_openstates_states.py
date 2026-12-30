"""Offline tests of the per-state rows, T-1 to T-7 and TX-1 to TX-4.

The made-up parts are those of test_validate_openstates.py. A real connection
fails here too. The one committed input is a list of 50 bill identifiers from
a Wisconsin run. Every zip, bill and bulk row is made up; the pins, sizes and
member names of the five further states are those of their real files.
"""

import dataclasses
import hashlib
import json
import socket

import pytest
from test_validate_openstates import (
    BULK_NAME,
    LATER,
    MADE_UP_KEY,
    MEMBER,
    SESSION,
    START,
    FakeApi,
    answer,
    bill,
    bulk_rows,
    csv_bytes,
    environment,
    identifiers_of,
    jurisdictions,
    make_zip,
    page_of,
    query_of,
    refuse_connection,
    script,
)

CLONE = script.Path(__file__).resolve().parents[2]
WISCONSIN_IDS = CLONE / "docs" / "data" / "L325_run" / "20261209T165752Z" / "ids.txt"
# The sha256 both Wisconsin runs record (docs/data/OPENSTATES_SOURCE_NOTES.md).
WISCONSIN_IDS_SHA256 = (
    "0eb6ac9943e67754850b0f23896e35d1f90ea5fe48c23f598cde6b321723759e"
)
FURTHER = ["washington", "georgia", "north_carolina", "texas", "florida"]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Block real connections in every test."""
    monkeypatch.setattr(socket.socket, "connect", refuse_connection)
    monkeypatch.setattr(socket, "create_connection", refuse_connection)


def filled(row, sizes=(100_000,)):
    """Return a state's row with made-up member sizes, ending and columns."""
    return dataclasses.replace(
        row,
        member_sizes=sizes,
        member_suffix="_made_up_bills.csv",
        identifier_column="identifier",
        session_column="session_identifier",
        compared_fields=(("id", "id"), ("title", "title")),
    )


def pinned(tmp_path, row, members=None):
    """Build a zip and pin it in the row; return the zip's path and the row."""
    members = members or {MEMBER: csv_bytes(bulk_rows())}
    path, pin = make_zip(tmp_path / "bulk", members)
    return path, dataclasses.replace(row, bulk_size=pin.size, bulk_sha256=pin.sha256)


def api_for(row, names=None):
    """Return a made-up API whose one jurisdiction is the row's state."""
    value = jurisdictions()
    value["results"][1]["name"] = row.name
    names = names or [f"{row.name} {row.session_name}", "SYNTHETIC Special Session"]
    value["results"][1]["legislative_sessions"] = [
        {"identifier": SESSION if i == 0 else f"synthetic-{i}", "name": name}
        for i, name in enumerate(names)
    ]

    def override(url, count):
        """Replace the jurisdiction answer only."""
        return answer(value) if "/jurisdictions?" in url else None

    return FakeApi(override)


def run_row(tmp_path, row, bulk, api, env, start=START):
    """Run one row; return the exit code, the run folder and the report."""
    clone = tmp_path / "clone"
    (clone / "docs" / "data").mkdir(parents=True, exist_ok=True)
    code = script.run(
        bulk,
        tmp_path / "outside",
        clone,
        row.mapping(),
        row.pin(),
        env,
        api,
        lambda seconds: None,
        lambda: start,
        row,
    )
    run_dir = clone / "docs" / "data" / row.folder / start.strftime("%Y%m%dT%H%M%SZ")
    report = json.loads((run_dir / "run_report.json").read_bytes())
    return code, run_dir, report


def classes(report):
    """Return the failure classes of a report."""
    return [item["failure_class"] for item in report["failures"]]


def stand_in(monkeypatch, clone):
    """Put a made-up script file in the clone and point the script at it."""
    path = clone / "connectors" / "x.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"# made up\n")
    monkeypatch.setattr(script, "__file__", str(path))


def test_the_wisconsin_row_gives_the_recorded_identifier_file(tmp_path):
    """T-1. The 50 committed identifiers give ids.txt with the recorded sha256."""
    identifiers = WISCONSIN_IDS.read_text(encoding="utf-8").splitlines()
    assert len(identifiers) == 50
    assert script.select_identifiers(identifiers[::-1]) == identifiers
    rows = bulk_rows()
    for row, identifier in zip(rows, identifiers, strict=True):
        row["identifier"] = identifier
    bulk, row = pinned(
        tmp_path, filled(script.WISCONSIN), {MEMBER: csv_bytes(rows[::-1])}
    )

    def made_up_bills(url, count):
        """Answer a batch with made-up bills under the asked identifiers."""
        if "/bills?" not in url:
            return None
        asked = identifiers_of(url)
        found = [bill(identifiers.index(name) + 1) for name in asked]
        for value, name in zip(found, asked, strict=True):
            value["identifier"] = name
        return page_of(found)

    api = FakeApi(made_up_bills)
    code, run_dir, report = run_row(tmp_path, row, bulk, api, environment())
    assert code == 0
    assert run_dir.parent.name == "L325_run"
    assert report["selected_identifiers"] == identifiers
    written = (run_dir / "ids.txt").read_bytes()
    assert hashlib.sha256(written).hexdigest() == WISCONSIN_IDS_SHA256


def test_the_wisconsin_row_holds_the_pinned_parts():
    """The row the run uses is made of the constants the L325 runs used."""
    row = script.STATES["wisconsin"]
    assert row.mapping() == script.MAPPING
    assert row.pin() == script.BULK_PIN
    assert (row.name, row.session_name, row.folder) == (
        "Wisconsin",
        "2023-2024 Regular Session",
        "L325_run",
    )


# State, session, file bytes, sha256, members, unpacked bytes and member ending.
PINNED = [
    (
        "washington",
        "2023-2024 Regular Session",
        47536140,
        "7957bb5d614246d7f5236a75aff605faa7abec7d1eb4713e9f9183199e158f3b",
        14,
        47533938,
        "_bills.csv",
    ),
    (
        "georgia",
        "2023-2024 Regular Session",
        57060028,
        "da2dc819ae05a0af7b1f7b97445b6e205fa574b7339d6773ce542cec95e45b8a",
        13,
        57058096,
        "_bills.csv",
    ),
    (
        "north_carolina",
        "2023-2024 Session",
        20691722,
        "22a26e28ad410e6075f1be3c5a59f57f26245e12ef3ded076922427c8c028002",
        12,
        20690078,
        "_bills.csv",
    ),
    (
        "texas",
        "88th Legislature (2023)",
        56768783,
        "9712b355665973d9415e2da190029f0cfd2792154ef2d7dac5902aecdd704698",
        11,
        56767311,
        "_88_bills.csv",
    ),
    (
        "florida",
        "2023 Regular Session",
        30013509,
        "29e7079937a2c4919e66652bbe9d1d3521c989d822152b779861b3d286dea2a8",
        15,
        30011423,
        "_bills.csv",
    ),
]


@pytest.mark.parametrize(
    ("state", "session", "size", "digest", "count", "unpacked", "ending"), PINNED
)
def test_a_further_state_row_loads(
    state, session, size, digest, count, unpacked, ending
):
    """T-7. The row gives its session, its pinned file and its mapping table."""
    row = script.STATES[state]
    assert (row.session_name, row.folder) == (session, f"L365_run/{state}")
    assert row.pin() == script.BulkPin(size, digest)
    mapping = row.mapping()
    assert (mapping.member_suffix, mapping.max_members) == (ending, count)
    assert mapping.max_unpacked_bytes == unpacked
    assert mapping.identifier_column == "identifier"
    assert mapping.session_column == "session_identifier"
    assert mapping.fields == script.COMPARED_FIELDS


def emptied(row):
    """Return the row with no pinned file and no mapping."""
    return dataclasses.replace(
        row,
        bulk_size=0,
        bulk_sha256="",
        member_sizes=(),
        member_suffix="",
        identifier_column="",
        session_column="",
        compared_fields=(),
    )


@pytest.mark.parametrize("state", FURTHER)
def test_an_empty_row_is_refused_before_the_key(tmp_path, monkeypatch, state):
    """T-2. From the command line, an empty row stops with no key read."""
    monkeypatch.setitem(script.STATES, state, emptied(script.STATES[state]))
    watched = environment()
    api = FakeApi()
    clone = tmp_path / "clone"
    monkeypatch.setattr(script.os, "environ", watched)
    monkeypatch.setattr(script, "urllib_transport", api)
    stand_in(monkeypatch, clone)
    paths = ["--bulk-file", str(tmp_path / "bulk.zip")]
    paths += ["--out-dir", str(tmp_path / "outside")]
    assert script.main(["--state", state, *paths]) == 1
    assert script.KEY_VARIABLE not in watched.asked
    assert api.requests == []
    [report_path] = (clone / "docs" / "data" / "L365_run" / state).rglob("*.json")
    assert classes(json.loads(report_path.read_bytes())) == ["mapping_not_fixed"]


@pytest.mark.parametrize("part", ["bulk_sha256", "bulk_size"])
def test_a_row_without_its_pin_is_refused_before_the_key(tmp_path, part):
    """T-2. A row with a full mapping and no sha256 or size stops too."""
    bulk, row = pinned(tmp_path, filled(script.STATES["texas"]))
    row = dataclasses.replace(row, **{part: type(getattr(row, part))()})
    env = environment()
    api = api_for(row)
    code, _, report = run_row(tmp_path, row, bulk, api, env)
    assert code == 1
    assert classes(report) == ["pin_not_fixed"]
    assert env.asked == []
    assert api.requests == []


@pytest.mark.parametrize(
    ("sizes", "extra", "expected"),
    [
        ((100_000,), {}, []),
        ((100_000,), {"other.txt": b"x"}, ["bad_bulk_file"]),
        ((10,), {}, ["bad_bulk_file"]),
    ],
)
def test_a_zip_is_bounded_by_its_rows_sizes(tmp_path, sizes, extra, expected):
    """T-3. The row's member count and byte total are the zip's limits."""
    members = {MEMBER: csv_bytes(bulk_rows()), **extra}
    bulk, row = pinned(tmp_path, filled(script.STATES["georgia"], sizes), members)
    env = environment()
    _, _, report = run_row(tmp_path, row, bulk, api_for(row), env)
    assert classes(report) == expected
    assert (env.asked == []) == bool(expected)


TEXAS_BILLS = "TX/88/TX_88_bills.csv"
TEXAS_RELATED = "TX/88/TX_88_bill_related_bills.csv"
# A made-up related-bills member: it has no session column, so reading it fails.
RELATED = b"id,identifier\r\nmade-up-1,AB 1\r\n"


def texas_zip(tmp_path, with_bills=True):
    """Pin a made-up zip with the related-bills member and maybe the bills one."""
    members = {TEXAS_RELATED: RELATED}
    if with_bills:
        members[TEXAS_BILLS] = csv_bytes(bulk_rows())
    return pinned(tmp_path, script.STATES["texas"], members)


def refusal(bulk, mapping, pin):
    """Return the failure class that reading the bulk file raises."""
    with pytest.raises(script.StepError) as caught:
        script.read_bulk(bulk, mapping, pin)
    return caught.value.failure_class


def test_the_shared_ending_is_refused_for_the_texas_names(tmp_path):
    """TX-1. With the other states' ending, two names match and none is read."""
    bulk, row = texas_zip(tmp_path)
    mapping = dataclasses.replace(row.mapping(), member_suffix=script.MEMBER_SUFFIX)
    assert refusal(bulk, mapping, row.pin()) == "bad_bulk_file"


def test_the_texas_ending_reads_the_bills_member(tmp_path):
    """TX-2. The row's own ending reads the bills, not the related bills."""
    bulk, row = texas_zip(tmp_path)
    rows, _ = script.read_bulk(bulk, row.mapping(), row.pin())
    assert list(rows) == [item["identifier"] for item in bulk_rows()]


def test_the_related_bills_member_alone_is_refused(tmp_path):
    """TX-3. With no bills member, no name has the Texas ending."""
    bulk, row = texas_zip(tmp_path, with_bills=False)
    assert refusal(bulk, row.mapping(), row.pin()) == "bad_bulk_file"


# Each further state's member names: its folder and prefix, then the member kind.
FOLDERS = {
    "washington": "WA/2023-2024/WA_2023-2024_",
    "georgia": "GA/2023_24/GA_2023_24_",
    "north_carolina": "NC/2023/NC_2023_",
    "texas": "TX/88/TX_88_",
    "florida": "FL/2023/FL_2023_",
}
COMMON_KINDS = (
    "bills",
    "bill_actions",
    "bill_sources",
    "bill_sponsorships",
    "bill_versions",
    "bill_version_links",
    "organizations",
)
VOTE_KINDS = ("votes", "vote_people", "vote_counts", "vote_sources")
DOCUMENT_KINDS = ("bill_documents", "bill_document_links")
OTHER_KINDS = {
    "washington": (*DOCUMENT_KINDS, *VOTE_KINDS),
    "georgia": ("bill_abstracts", *VOTE_KINDS),
    "north_carolina": VOTE_KINDS,
    "texas": ("bill_related_bills", *DOCUMENT_KINDS),
    "florida": ("bill_abstracts", *DOCUMENT_KINDS, *VOTE_KINDS),
}


@pytest.mark.parametrize("state", FURTHER)
def test_one_name_of_a_states_members_has_the_rows_ending(tmp_path, state):
    """TX-4. Of each row's own member names, only the bills name is picked."""
    kinds = COMMON_KINDS + OTHER_KINDS[state]
    names = [f"{FOLDERS[state]}{kind}.csv" for kind in kinds] + ["README"]
    members = {name: b"made up" for name in names}
    members[names[0]] = csv_bytes(bulk_rows())
    bulk, row = pinned(tmp_path, script.STATES[state], members)
    assert len(names) == row.mapping().max_members
    assert [name for name in names if name.endswith(row.member_suffix)] == names[:1]
    rows, _ = script.read_bulk(bulk, row.mapping(), row.pin())
    assert list(rows) == [item["identifier"] for item in bulk_rows()]


@pytest.mark.parametrize("state", FURTHER)
def test_the_session_match_strips_the_rows_own_prefix(state):
    """T-4. The state's own name is removed, and nothing else is."""
    row = script.STATES[state]
    full = f"{row.name} {row.session_name}"
    assert script.session_matches(full, row)
    assert script.session_matches(row.session_name, row)
    assert not script.session_matches(f"Wisconsin {row.session_name}", row)
    assert not script.session_matches(f"{full} Special Session", row)
    assert not script.session_matches(f"{row.name}  {row.session_name}", row)


@pytest.mark.parametrize("state", FURTHER)
def test_a_filled_row_runs_for_its_own_state(tmp_path, state):
    """T-4. The run asks for the row's state and writes to the row's folder."""
    bulk, row = pinned(tmp_path, filled(script.STATES[state]))
    api = api_for(row)
    code, run_dir, report = run_row(tmp_path, row, bulk, api, environment())
    assert code == 0
    assert run_dir.parent.name == state
    assert run_dir.parent.parent.name == "L365_run"
    assert (report["jurisdiction"], report["session_name"]) == (
        row.name,
        row.session_name,
    )
    asked = [dict(query_of(url))["jurisdiction"] for url in api.urls("/bills")]
    assert asked == [row.name] * 5
    assert not (tmp_path / "clone" / "docs" / "data" / "L325_run").exists()


@pytest.mark.parametrize(
    "name",
    ["North Carolina 2023-2024 Regular Session", "Wisconsin 2023-2024 Session"],
)
def test_a_session_name_that_is_not_exact_stops_the_run(tmp_path, name):
    """T-4. A near name is no match."""
    bulk, row = pinned(tmp_path, filled(script.STATES["north_carolina"]))
    api = api_for(row, [name])
    _, _, report = run_row(tmp_path, row, bulk, api, environment())
    assert classes(report) == ["session_not_found"]
    assert api.urls("/bills") == []


def test_a_429_stops_a_further_states_run_with_no_retry(tmp_path):
    """T-5. One 429 ends the run after that one request for bills."""
    bulk, row = pinned(tmp_path, filled(script.STATES["florida"]))
    api = api_for(row)
    jurisdiction_only = api.override

    def limited(url, count):
        """Refuse the first request for bills."""
        if "/bills?" in url:
            raise script.StepError("quota", 429, "30")
        return jurisdiction_only(url, count)

    api.override = limited
    code, _, report = run_row(tmp_path, row, bulk, api, environment())
    assert code == 1
    assert classes(report) == ["quota"]
    assert len(api.urls("/bills")) == 1
    assert len(api.requests) == 2


def test_the_twenty_first_request_is_refused():
    """T-5. The limit is twenty requests for one run."""
    api = FakeApi(lambda url, count: answer({}))
    fetcher = script.Fetcher(api, lambda seconds: None, MADE_UP_KEY)
    url = script.batch_url(SESSION, ["SYN 0001"], "Texas")
    for _ in range(script.MAX_REQUESTS):
        fetcher.fetch(url)
    with pytest.raises(script.StepError) as caught:
        fetcher.fetch(url)
    assert script.MAX_REQUESTS == 20
    assert caught.value.failure_class == "request_limit"
    assert len(api.requests) == 20


def test_the_command_line_removes_the_key_and_writes_none(tmp_path, monkeypatch):
    """T-6. With --state, the key leaves the environment and no file holds it."""
    bulk, row = pinned(tmp_path, filled(script.STATES["washington"]))
    watched = environment()
    api = api_for(row)
    clone = tmp_path / "clone"
    (clone / "docs" / "data").mkdir(parents=True)
    monkeypatch.setitem(script.STATES, "washington", row)
    monkeypatch.setattr(script.os, "environ", watched)
    monkeypatch.setattr(script, "urllib_transport", api)
    monkeypatch.setattr(script.time, "sleep", lambda seconds: None)
    stand_in(monkeypatch, clone)
    paths = ["--bulk-file", str(bulk), "--out-dir", str(tmp_path / "outside")]
    assert script.main(["--state", "washington", *paths]) == 0
    assert script.KEY_VARIABLE in watched.asked
    assert script.KEY_VARIABLE not in list(watched)
    folders = (clone, tmp_path / "outside")
    written = [p for f in folders for p in f.rglob("*") if p.is_file()]
    assert any(p.name == "run_report.json" for p in written)
    assert all(MADE_UP_KEY.encode() not in p.read_bytes() for p in written)
    assert all(BULK_NAME.encode() not in p.read_bytes() for p in clone.rglob("*.json"))


def two_runs(tmp_path, state):
    """Make two successful runs of a filled row; return the clone and stamps."""
    bulk, row = pinned(tmp_path, filled(script.STATES[state]))
    stamps = []
    for start in (START, LATER):
        code, run_dir, _ = run_row(
            tmp_path, row, bulk, api_for(row), environment(), start
        )
        assert code == 0
        stamps.append(run_dir.name)
    return tmp_path / "clone", stamps


def no_key_no_network(monkeypatch, clone):
    """Set an environment without the key, and refuse every way out."""
    watched = environment(None)
    monkeypatch.setattr(script.os, "environ", watched)
    monkeypatch.setattr(script, "build_opener", refuse_connection)
    monkeypatch.setattr(script, "urllib_transport", refuse_connection)
    monkeypatch.setattr(script, "__file__", str(clone / "connectors" / "x.py"))
    return watched


def test_the_comparison_reads_the_run_root_it_is_given(tmp_path, monkeypatch):
    """T-6a. Runs below L365_run are compared there, and only there."""
    clone, stamps = two_runs(tmp_path, "texas")
    # Folders of the same stamps below L325_run, which would not compare.
    for stamp in stamps:
        decoy = clone / "docs" / "data" / "L325_run" / stamp
        decoy.mkdir(parents=True)
        (decoy / "ids.txt").write_text(f"DECOY {stamp}\n", encoding="utf-8")
    watched = no_key_no_network(monkeypatch, clone)
    root = "docs/data/L365_run/texas"
    assert script.main(["--compare", *stamps, "--run-root", root]) == 0
    assert script.KEY_VARIABLE not in watched.asked
    name = f"compare_{stamps[0]}_{stamps[1]}.json"
    assert json.loads((clone / root / name).read_bytes())["same_identifiers"]
    assert not (clone / "docs" / "data" / "L325_run" / name).exists()


def test_the_comparison_without_a_run_root_reads_l325_run(tmp_path, monkeypatch):
    """T-6a. With no root given, the folder is Wisconsin's, as before."""
    clone, stamps = two_runs(tmp_path, "texas")
    watched = no_key_no_network(monkeypatch, clone)
    assert script.main(["--compare", *stamps]) == 1
    (clone / "docs" / "data" / "L365_run" / "texas").rename(
        clone / "docs" / "data" / "L325_run"
    )
    assert script.main(["--compare", *stamps]) == 0
    assert script.KEY_VARIABLE not in watched.asked


@pytest.mark.parametrize(
    "root", ["docs", "docs/data/../..", "docs/data/L365_run/../../.."]
)
def test_a_run_root_outside_docs_data_is_refused(tmp_path, monkeypatch, capsys, root):
    """The comparison reads and writes below docs/data only."""
    clone, stamps = two_runs(tmp_path, "texas")
    no_key_no_network(monkeypatch, clone)
    capsys.readouterr()
    assert script.main(["--compare", *stamps, "--run-root", root]) == 1
    assert capsys.readouterr().err == "FAILED step=compare class=bad_run_root\n"
    assert not list(tmp_path.rglob("compare_*.json"))


@pytest.mark.parametrize(
    "arguments",
    [
        ["--state", "texas", "--compare", "20260101T000000Z", "20260101T010000Z"],
        ["--run-root", "docs/data/L365_run/texas"],
        ["--state", "ohio", "--bulk-file", "unused", "--out-dir", "unused"],
        ["--state", "texas"],
    ],
)
def test_options_that_do_not_fit_together_are_refused(monkeypatch, arguments):
    """The parser stops before anything is read or written."""
    watched = environment()
    monkeypatch.setattr(script.os, "environ", watched)
    with pytest.raises(SystemExit) as caught:
        script.main(arguments)
    assert caught.value.code == 2
    assert script.KEY_VARIABLE not in watched.asked
