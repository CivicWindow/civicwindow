"""Tests of the record manifest, on made-up records only."""

import csv
import hashlib
import io
import json
import zipfile
from collections import Counter
from pathlib import Path

import pytest

from ml.corpus import build_corpus, record_manifest, source_link, state_bills

DATASET = Path(__file__).resolve().parents[1] / "datasets" / "records"
COLUMNS = record_manifest.COLUMNS
MARK = "Madeupword"
REPORT = json.dumps(
    {"clients": {"seattle": {"matters": {"time": "2026-01-02T03:04:05Z"}}}}
).encode()


def table(rows):
    """Return a list of rows, the header first, as the bytes of a CSV."""
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    return out.getvalue().encode("utf-8")


def terms(word="permits"):
    """Return a terms table for the test's client and state."""
    rest = ("found", "where", "when", "license")
    return table(
        [
            record_manifest.TERMS_COLUMNS,
            ("legistar", "seattle", "place", "not found", *rest),
            ("openstates", "Example", "place", word, *rest),
        ]
    )


@pytest.fixture
def stored(tmp_path, monkeypatch):
    """Write a corpus of two records, a zip with 101 bills, and the terms table."""
    records = [
        {
            "MatterId": number,
            "MatterGuid": f"0a1b2c3d-0000-0000-0000-{number:012d}",
            "id": f"seattle-{number}",
            "client": "seattle",
            "title": f"{MARK} {number}",
        }
        for number in (1, 2)
    ]
    facts = {
        "corpus_ids_sha256": build_corpus.ids_sha256(records),
        "run_report_sha256": hashlib.sha256(REPORT).hexdigest(),
    }
    for name in ("corpus", "local", "public"):
        (tmp_path / name).mkdir()
    lines = "".join(build_corpus.dumps(record) + "\n" for record in records)
    (tmp_path / "corpus" / "corpus.jsonl").write_bytes(lines.encode())
    header = json.dumps(facts).encode()
    (tmp_path / "corpus" / "corpus_header.json").write_bytes(header)
    (tmp_path / "report.json").write_bytes(REPORT)
    (tmp_path / "public" / "terms.csv").write_bytes(terms())
    # The bill 000 has no title, and the bill 001 has no link.
    bills = [state_bills.BILL_FIELDS]
    links = [state_bills.LINK_FIELDS]
    for number in range(101):
        title = f"{MARK} {number}" if number else ""
        bills.append((f"bill/{number:03d}", f"AB {number}", title, "2023", "Example"))
        if number != 1:
            links.append((f"bill/{number:03d}", f"https://example.org/{number}"))
    path = tmp_path / "state.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("a_bills.csv", table(bills))
        archive.writestr("a_bill_sources.csv", table(links))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    source = state_bills.Source("state.zip", digest, "Example", "2023")
    monkeypatch.setattr(state_bills, "SOURCES", (source,))
    monkeypatch.setitem(record_manifest.RETRIEVED, "Example", "2026-12-03")
    form = r"https://example\.org/\d+"
    monkeypatch.setitem(record_manifest.LINK_FORMS, "Example", form)
    monkeypatch.setattr(record_manifest, "MIN_ROWS", 102)
    pattern = "https://example.invalid/{client}/{matter_id}"
    monkeypatch.setattr(source_link, "SOURCE_LINK_PATTERN", pattern)
    return tmp_path


def run_bills(folder):
    """Run the first command; return its exit code."""
    out = str(folder / "local" / "bills.jsonl")
    return record_manifest.main(["bills", "--folder", str(folder), "--out", out])


def run_make(folder):
    """Run the second command; return its exit code."""
    argv = ["make", "--corpus", str(folder / "corpus")]
    argv += ["--run-report", str(folder / "report.json")]
    argv += ["--bills", str(folder / "local" / "bills.jsonl")]
    return record_manifest.main([*argv, "--out", str(folder / "public")])


# Fails on: another rule for the choice, or a bill without a title that is chosen.
def test_the_bills_are_chosen_by_the_rule():
    """Check the positions for 250 bills with a title, and 99 as too few."""
    bills = {f"b{number:03d}": {"title": "x"} for number in reversed(range(250))}
    few = dict(list(bills.items())[:99])
    bills["a"] = {"title": None}
    chosen = record_manifest.choose(bills)
    assert chosen[:5] == ["b000", "b002", "b005", "b007", "b010"]
    assert (len(set(chosen)), chosen[-1]) == (100, "b247")
    with pytest.raises(record_manifest.ManifestError, match="99 bills with a title"):
        record_manifest.choose(few)


# Fails on: a shared link that is not counted, or a missing one counted as shared.
def test_the_chosen_bills_with_a_shared_link_are_counted(monkeypatch):
    """Check a link of an unchosen bill, one of two chosen bills, and two missing."""
    bills = {f"b{n:03d}": {"identifier": "", "title": "x"} for n in range(100)}
    bills["c"] = {"identifier": "", "title": None}
    links = {bill_id: f"https://example.org/{bill_id}" for bill_id in bills}
    links["c"] = links["b000"]
    links["b002"] = links["b001"]
    del links["b003"], links["b004"]
    summary = {"bills": {"repeated_id": 0}}
    monkeypatch.setattr(state_bills, "load", lambda *_: (bills, links, summary))
    records, shared = record_manifest.bill_records("folder", state_bills.SOURCES[0])
    assert (len(records), shared) == (100, 3)


# Fails on: a wrong link, time or hash, a lost record, or a title that gets out.
def test_the_manifest_has_every_record_and_no_title(stored, capsys):
    """Check all three commands, one row of each kind, and the hash of a line."""
    assert run_bills(stored) == 0
    assert run_make(stored) == 0
    public = stored / "public"
    assert record_manifest.main(["check", "--folder", str(public)]) == 0
    data = (public / "manifest.csv").read_bytes()
    rows = list(csv.DictReader(io.StringIO(data.decode())))
    assert len(rows) == 102
    first = (stored / "corpus" / "corpus.jsonl").read_bytes().split(b"\n")[0]
    assert rows[0] == {
        "id": "seattle-1",
        "source": "legistar",
        "client_or_state": "seattle",
        "link": "https://example.invalid/seattle/1",
        "retrieved_at": "2026-01-02T03:04:05Z",
        "sha256": hashlib.sha256(first).hexdigest(),
    }
    bills = (stored / "local" / "bills.jsonl").read_bytes().split(b"\n")
    digest = state_bills.SOURCES[0].sha256
    assert rows[2] == {
        "id": "bill/001",
        "source": "openstates",
        "client_or_state": "Example",
        "link": f"state.zip {digest} bill/001",
        "retrieved_at": "2026-12-03",
        "sha256": hashlib.sha256(bills[0]).hexdigest(),
    }
    assert rows[3]["link"] == "https://example.org/2"
    header = (public / "manifest_header.json").read_text("utf-8")
    facts = json.loads(header)
    assert facts["rows_by_source"] == {"legistar": 2, "openstates": 100}
    assert facts["rows_without_link"] == 1
    screen = capsys.readouterr()
    assert "100 bills, 1 without a link, 0 with a link that another" in screen.out
    assert "legistar: 2 rows, terms: not found" in screen.out
    for text in (data.decode(), header, screen.out, screen.err):
        assert MARK not in text
    # Git may check the manifest out with CRLF; the header still belongs to it.
    windows = data.replace(b"\n", b"\r\n")
    assert record_manifest.problems(windows, terms(), header.encode()) == []


# Fails on: the file with the titles written into the repository.
def test_the_bills_are_refused_inside_the_repository(stored, monkeypatch, capsys):
    """Check the refusal, with the test's own folder in place of the repository."""
    monkeypatch.setattr(record_manifest, "REPO_ROOT", stored.resolve())
    assert run_bills(stored) == 2
    assert "inside the repository" in capsys.readouterr().err
    assert not (stored / "local" / "bills.jsonl").exists()


# Fails on: a changed zip read, or its own exit code lost.
def test_a_wrong_zip_is_refused_by_name(stored, capsys):
    """Check a zip that isn't the one in SOURCES."""
    (stored / "state.zip").write_bytes(b"made up")
    assert run_bills(stored) == 3
    assert "state.zip: the zip's sha256" in capsys.readouterr().err


# Fails on: a repeated id that is dropped without a word.
def test_a_repeated_bill_is_refused(stored, monkeypatch, capsys):
    """Check a session in which one id is given twice."""
    summary = {"bills": {"repeated_id": 1}}
    monkeypatch.setattr(state_bills, "load", lambda *_: ({}, {}, summary))
    assert run_bills(stored) == 2
    assert "state.zip: an id is given twice" in capsys.readouterr().err


# Fails on: the times of another copy, a corpus with other ids, or a key in a link.
@pytest.mark.parametrize(
    ("name", "old", "new", "message"),
    [
        ("report.json", b"03:04:05", b"03:04:06", "the run report is not the one"),
        ("corpus/corpus.jsonl", b"seattle-2", b"seattle-3", "do not fit"),
        ("local/bills.jsonl", b"example.org/2", b"example.org/?token=2", "key-like"),
        ("local/bills.jsonl", b"example.org/2", b"example.net/2", "another form"),
    ],
    ids=["run-report", "corpus", "link", "form"],
)
def test_make_refuses_a_changed_input(stored, capsys, name, old, new, message):
    """Check that nothing is written."""
    assert run_bills(stored) == 0
    path = stored / name
    path.write_bytes(path.read_bytes().replace(old, new))
    assert run_make(stored) == 2
    assert message in capsys.readouterr().err
    assert not (stored / "public" / "manifest.csv").exists()


# Fails on: a manifest that is written before its check.
def test_make_writes_nothing_if_the_check_stops(stored, monkeypatch, capsys):
    """Check a manifest with one row too few."""
    assert run_bills(stored) == 0
    monkeypatch.setattr(record_manifest, "MIN_ROWS", 103)
    assert run_make(stored) == 2
    assert "102 rows, fewer than 103" in capsys.readouterr().err
    assert [path.name for path in (stored / "public").iterdir()] == ["terms.csv"]


TEXAS = "https://capitol.texas.gov/BillLookup/History.aspx"
WASHINGTON = "http://apps.leg.wa.gov/billinfo/summary.aspx"
FLORIDA = "https://flsenate.gov/Session/Bill/2023"


# Fails on: a link in a form that does not lead to the bill, or one changed for nothing.
@pytest.mark.parametrize(
    ("state", "link", "expected"),
    [
        ("Texas", f"{TEXAS}?LegSess=88&Bill=HB0", f"{TEXAS}?LegSess=88R&Bill=HB0"),
        (
            "Washington",
            f"{WASHINGTON}?bill=0&year=2023",
            "https://app.leg.wa.gov/billsummary?BillNumber=0&Year=2023",
        ),
        (
            "Wisconsin",
            "https://docs.legis.wisconsin.gov/2023/proposals/reg/sen/bill/sb0",
            None,
        ),
        ("Georgia", "https://www.legis.ga.gov/legislation/0", None),
        ("North Carolina", "https://www.ncleg.gov/BillLookUp/2023/H0", None),
        ("Florida", f"{FLORIDA}/0/ByCategory", None),
    ],
)
def test_a_link_gets_the_form_of_its_state(state, link, expected):
    """Check two links that are written anew and four that stay."""
    assert record_manifest.page("bill/1", state, link) == (expected or link)


# Fails on: a link of an unknown form that goes through, or that the message shows.
@pytest.mark.parametrize(
    ("state", "link"),
    [
        ("Texas", f"{TEXAS}?LegSess=881&Bill=HB0"),
        ("Washington", f"{WASHINGTON}?bill=0&year=2025"),
        ("Florida", f"{FLORIDA}/0/ByCategory/more"),
        ("Georgia", "http://webservices.legis.ga.gov/Service.svc?wsdl"),
    ],
)
def test_a_link_of_another_form_is_refused(state, link):
    """Check another session, another year, a longer path and the service."""
    with pytest.raises(record_manifest.ManifestError) as refused:
        record_manifest.page("bill/1", state, link)
    assert str(refused.value) == "bill/1: its link has another form"


ONE = ("a", "openstates", "Example", "https://example.org/1", "2026-12-03", "0" * 64)
TWO = ("b", *ONE[1:3], "https://example.org/2", *ONE[4:])


# Fails on: a stop of the check that doesn't come.
@pytest.mark.parametrize(
    ("rows", "word", "message"),
    [
        ([COLUMNS[:5], ONE[:5], TWO[:5]], "permits", "no column sha256"),
        ([(*COLUMNS, "topic"), (*ONE, "x")], "permits", "column 7 is not on the list"),
        ([(*COLUMNS, "link"), (*ONE, "x")], "permits", "column link stands twice"),
        ([COLUMNS, (*ONE, "x"), TWO], "permits", "row 1: a field too many"),
        ([COLUMNS, (*ONE[:3], " ", *ONE[4:]), TWO], "permits", "row 1: no link"),
        ([COLUMNS, ONE, ("b", "openstates", "Ohio", *ONE[3:])], "permits", "no row in"),
        ([COLUMNS, ONE, TWO], "forbids", "row 2: its word is 'forbids'"),
        ([COLUMNS, ONE, TWO], "maybe", "row 2: its word is 'maybe'"),
        ([COLUMNS, ONE, ONE], "permits", "row 2: a repeated id"),
        ([COLUMNS, ONE], "permits", "1 rows, fewer than 2"),
        ([COLUMNS, ONE, (*TWO[:3], "x", *ONE[4:])], "permits", "row 2: link does"),
        ([COLUMNS, ONE, (*TWO[:4], "x", ONE[5])], "permits", "row 2: retrieved_at"),
        ([COLUMNS, ONE, (*TWO[:5], "x")], "permits", "row 2: sha256 does"),
        ([COLUMNS, ONE, ("b", *ONE[1:])], "permits", "row 2: a link that another"),
    ],
)
def test_the_check_stops(monkeypatch, rows, word, message):
    """Check each stop on a manifest of two rows."""
    monkeypatch.setattr(record_manifest, "MIN_ROWS", 2)
    manifest = table(rows)
    digest = hashlib.sha256(manifest).hexdigest()
    facts = {"version": "1", "license": "x", "manifest_sha256": digest}
    with pytest.raises(record_manifest.ManifestError) as stopped:
        record_manifest.check(manifest, terms(word), json.dumps(facts))
    assert message in str(stopped.value)


# Fails on: a "forbids" hidden by a second row, or a header that isn't the right one.
def test_the_check_reads_every_terms_row_and_the_header(monkeypatch):
    """Check a state with two rows, and a header without a license or a hash."""
    monkeypatch.setattr(record_manifest, "MIN_ROWS", 1)
    manifest = table([COLUMNS, ONE])
    both = terms("forbids") + terms().split(b"\n", 1)[1]
    found = record_manifest.problems(manifest, both, '{"version": "1"}')
    assert found == [
        "terms.csv row 2: its word is 'forbids'",
        "manifest.csv row 1: the terms of its source forbid it",
        "manifest_header.json: no license",
        "manifest_header.json: it belongs to another manifest.csv",
    ]


# Fails on: a client or a state without its row, or a wrong place name for occompt.
def test_the_terms_table_has_every_client_and_state():
    """Check the committed table against the lists in the code."""
    data = (DATASET / "terms.csv").read_bytes()
    columns = record_manifest.TERMS_COLUMNS
    rows, found = record_manifest.read_table(data, columns, "terms.csv")
    assert found == []
    keys = [(row["source"], row["client_or_state"]) for row in rows]
    wanted = [("legistar", client) for client in source_link.KNOWN_CLIENTS]
    wanted += [("openstates", source.state) for source in state_bills.SOURCES]
    # The reader in ml/sources knows this client, but no record of it is stored.
    wanted.append(("legistar", "nyc"))
    assert sorted(keys) == sorted(wanted)
    assert {row["terms"] for row in rows} == {"permits", "not found"}
    places = {row["client_or_state"]: row["place"] for row in rows}
    assert places["occompt"] == "Orange County, FL"


# Fails on: a committed manifest that the check would stop.
def test_the_committed_manifest_passes():
    """Check the three files of ml/datasets/records."""
    assert record_manifest.main(["check", "--folder", str(DATASET)]) == 0


# Fails on: a count in the committed header that the rows do not bear out.
def test_the_committed_header_counts_the_rows():
    """Check the three counts; the check itself does not look at them."""
    data = (DATASET / "manifest.csv").read_bytes()
    rows, _ = record_manifest.read_table(data, COLUMNS, "manifest.csv")
    facts = json.loads((DATASET / "manifest_header.json").read_bytes())
    without = [row for row in rows if not row["link"].startswith("http")]
    assert facts["rows"] == len(rows)
    assert facts["rows_by_source"] == dict(Counter(row["source"] for row in rows))
    assert facts["rows_without_link"] == len(without)
