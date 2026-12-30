"""Write and check the public manifest of the stored records; it holds no record text.

Commands:
  bills --folder DIR --out FILE
  make --corpus DIR --run-report FILE --bills FILE --out DIR
  check --folder DIR

``bills`` chooses 100 bills from each session in state_bills.SOURCES and writes one
JSON line for each, with its title. The rule: the ids of the bills with a title, sorted
as text, at the positions floor(i * N / 100) for i from 0 to 99. The file stays local;
an --out inside the repository is refused.

``make`` takes that file and the folder that build_corpus.py wrote. It writes
manifest.csv and manifest_header.json into --out, where terms.csv must be already. The
run report gives the time of the request for each client. A link that does not have the
form of LINK_FORMS is refused.

``check`` reads the three files. It stops on a missing field, a field that is not in
COLUMNS, a column that stands twice, a source or client without a row in terms.csv, a
terms row that says forbids, a repeated id, a link that two rows have, and fewer than
1,000 rows. ``make`` checks the same before it writes.

No command prints a title or a link.

Exit codes: 0 done; 1 the file system cannot make hard links; 2 a refused input or a
failed check; 3 a zip is not the file that state_bills.SOURCES names.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
VERSION = "1"
PER_SESSION = 100
MIN_ROWS = 1000
MANIFEST, HEADER, TERMS = "manifest.csv", "manifest_header.json", "terms.csv"
COLUMNS = ("id", "source", "client_or_state", "link", "retrieved_at", "sha256")
TERMS_COLUMNS = (
    "source",
    "client_or_state",
    "place",
    "terms",
    "found",
    "where",
    "when",
    "license",
)
WORDS = ("permits", "forbids", "not found")
TIME = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ"
FORMS = {
    "link": re.compile(r"https?://\S+|\S+\.zip [0-9a-f]{64} \S+"),
    "retrieved_at": re.compile(rf"{TIME}(/{TIME})?|\d{{4}}-\d\d-\d\d"),
    "sha256": re.compile("[0-9a-f]{64}"),
}
# The downloads of five files lie in this span; for Wisconsin only the day is recorded.
SPAN = "2026-12-17T23:17:45Z/2026-12-17T23:20:34Z"
RETRIEVED = {
    "Wisconsin": "2026-12-03",
    "Washington": SPAN,
    "Georgia": SPAN,
    "North Carolina": SPAN,
    "Texas": SPAN,
    "Florida": SPAN,
}
# The whole form of a state's links in its bulk file. A link of another form is refused.
LINK_FORMS = {
    "Wisconsin": r"https://docs\.legis\.wisconsin\.gov/2023/proposals/reg/[a-z_/]+\d+",
    "Washington": (
        r"http://apps\.leg\.wa\.gov/billinfo/summary\.aspx\?bill=(\d+)&year=2023"
    ),
    "Georgia": r"https://www\.legis\.ga\.gov/legislation/\d+",
    "North Carolina": r"https://www\.ncleg\.gov/BillLookUp/2023/[A-Z]+\d+",
    "Texas": (
        r"https://capitol\.texas\.gov/BillLookup/History\.aspx"
        r"\?LegSess=88&Bill=([A-Z]+\d+)"
    ),
    "Florida": r"https://flsenate\.gov/Session/Bill/2023/\d+/ByCategory",
}
# The address that takes the place of the link; the other states keep theirs.
PAGES = {
    "Washington": r"https://app.leg.wa.gov/billsummary?BillNumber=\1&Year=2023",
    "Texas": r"https://capitol.texas.gov/BillLookup/History.aspx?LegSess=88R&Bill=\1",
}
LICENSE = {
    "legistar": "No license and no terms of use were found. This is not a permission.",
    "openstates": "Public domain dedication, unless otherwise noted.",
}
NOTES = {
    "id": "Legistar: the client and the MatterId. Open States: the bill's own id.",
    "source": "legistar or openstates.",
    "client_or_state": "The client in the Legistar web API, or the state of the bill.",
    "link": (
        "Legistar: the record's address in the web API, not a web page. One such "
        "address was checked for each of the clients madison, seattle, charlottenc "
        "and austintexas. Open States: of the bill's links in its bulk file, the "
        "first in text order; for Georgia the addresses of web services are passed "
        "over. For Texas and Washington the link is written in the form of the "
        "present bill pages, and two such addresses were opened for each. For a "
        "bill without a link, the name of the bulk file, its SHA-256 and the "
        "bill's id stand here."
    ),
    "retrieved_at": (
        "UTC. Legistar: the time of the request that returned the client's records. "
        "Open States: the span in which the bulk files were downloaded. For Wisconsin "
        "only the day is given, because no time of day is recorded."
    ),
    "sha256": (
        "Over the bytes of the record's line in the local file it was read from, "
        "without the line end. The local files hold the text and are not published."
    ),
}


def _load(stem):
    """Load a module of this folder once, from its path, under its package name."""
    name = f"ml.corpus.{stem}"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().with_name(f"{stem}.py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


build_corpus = _load("build_corpus")
source_link = _load("source_link")
state_bills = _load("state_bills")
KEY_LIKE = (build_corpus.KEY_SHAPE, build_corpus.TOKEN_PARAM)


class ManifestError(Exception):
    """A refused input or a failed check."""

    exit_code = 2


def sha256(data):
    """Return the sha256 of some bytes."""
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------- bills


def choose(bills):
    """Return the ids of the chosen bills of one session, in text order."""
    ids = sorted(bill_id for bill_id, bill in bills.items() if bill["title"])
    if len(ids) < PER_SESSION:
        raise ManifestError(f"{len(ids)} bills with a title, fewer than {PER_SESSION}")
    return [ids[i * len(ids) // PER_SESSION] for i in range(PER_SESSION)]


def bill_records(folder, source):
    """Return the records of the chosen bills, and how many share their link."""
    bills, links, summary = state_bills.load(folder, source)
    if summary["bills"]["repeated_id"]:
        raise ManifestError("an id is given twice")
    chosen = choose(bills)
    having = Counter(links.values())
    shared = sum(having[links.get(bill_id)] > 1 for bill_id in chosen)
    records = [
        {
            "id": bill_id,
            "source": "openstates",
            "state": source.state,
            "session": source.session,
            "identifier": bills[bill_id]["identifier"],
            "title": bills[bill_id]["title"],
            "link": links.get(bill_id),
            "zip": source.name,
            "zip_sha256": source.sha256,
            "retrieved_at": RETRIEVED[source.state],
        }
        for bill_id in chosen
    ]
    return records, shared


def write_bills(folder, out):
    """Write the local file of the chosen bills; return the lines to print."""
    out = Path(out).resolve()
    if out.is_relative_to(REPO_ROOT):
        raise ManifestError("the file holds titles; --out is inside the repository")
    records, lines = [], []
    for source in state_bills.SOURCES:
        try:
            chosen, shared = bill_records(folder, source)
        except (ManifestError, state_bills.BillsError) as err:
            raise type(err)(f"{source.name}: {err}") from None
        without = sum(record["link"] is None for record in chosen)
        lines.append(
            f"{source.state}: {len(chosen)} bills, {without} without a link, "
            f"{shared} with a link that another bill of the file has too"
        )
        records += chosen
    data = "".join(build_corpus.dumps(record) + "\n" for record in records).encode()
    build_corpus.atomic_write.write_all(out.parent, {out.name: data})
    return [*lines, f"OK: {len(records)} bills, sha256 {sha256(data)}"]


# -------------------------------------------------------------------- make


def read_lines(path):
    """Return (the line's bytes without its end, its object) for each line."""
    lines = Path(path).read_bytes().split(b"\n")
    return [(line, json.loads(line)) for line in lines if line]


def make_row(line, *values):
    """Return one manifest row: the five values, and the hash of the line."""
    return dict(zip(COLUMNS, (*values, sha256(line)), strict=True))


def legistar_rows(folder, run_report):
    """Return the rows of the corpus, if its ids and the run report fit its header."""
    facts = json.loads((Path(folder) / "corpus_header.json").read_bytes())
    lines = read_lines(Path(folder) / "corpus.jsonl")
    report = Path(run_report).read_bytes()
    if facts["corpus_ids_sha256"] != build_corpus.ids_sha256([r for _, r in lines]):
        raise ManifestError("the ids of corpus.jsonl do not fit its corpus_header.json")
    if facts["run_report_sha256"] != sha256(report):
        raise ManifestError("the run report is not the one of corpus_header.json")
    clients = json.loads(report)["clients"]
    rows = []
    for line, record in lines:
        client = record["client"]
        link = source_link.source_link(client, record["MatterId"], record["MatterGuid"])
        time = clients[client]["matters"]["time"]
        rows.append(make_row(line, record["id"], "legistar", client, link, time))
    return rows


def page(bill_id, state, link):
    """Return the address for a bill's link, or refuse a link of another form."""
    found = re.fullmatch(LINK_FORMS[state], link)
    if found is None:
        raise ManifestError(f"{bill_id}: its link has another form")
    return found.expand(PAGES.get(state, r"\g<0>"))


def bill_rows(path):
    """Return the rows of the file that ``bills`` wrote."""
    rows = []
    for line, record in read_lines(path):
        link = record["link"]
        if link is None:
            link = f"{record['zip']} {record['zip_sha256']} {record['id']}"
        elif any(shape.search(link) for shape in KEY_LIKE):
            raise ManifestError(f"{record['id']}: its link holds a key-like value")
        else:
            link = page(record["id"], record["state"], link)
        values = (record["id"], record["source"], record["state"], link)
        rows.append(make_row(line, *values, record["retrieved_at"]))
    return rows


def render(rows):
    """Return the bytes of manifest.csv and of manifest_header.json."""
    out = io.StringIO()
    writer = csv.DictWriter(out, COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    manifest = out.getvalue().encode("utf-8")
    facts = {
        "name": "Stored public records, without their text",
        "version": VERSION,
        "license": LICENSE,
        "rows": len(rows),
        "rows_by_source": dict(sorted(Counter(r["source"] for r in rows).items())),
        "rows_without_link": sum(not r["link"].startswith("http") for r in rows),
        "columns": NOTES,
        "manifest_sha256": sha256(manifest),
    }
    return manifest, (json.dumps(facts, indent=2) + "\n").encode("utf-8")


def write_manifest(corpus, run_report, bills, out):
    """Write the manifest and its header if the check passes; return its lines."""
    terms = (Path(out) / TERMS).read_bytes()
    manifest, header = render(legistar_rows(corpus, run_report) + bill_rows(bills))
    lines = check(manifest, terms, header)
    build_corpus.atomic_write.write_all(out, {MANIFEST: manifest, HEADER: header})
    return lines


# ------------------------------------------------------------------- check


def read_table(data, columns, name):
    """Return (rows, problems) of a CSV that must have exactly these columns."""
    text = io.StringIO(data.decode("utf-8"), newline="")
    reader = csv.DictReader(text, strict=True)
    rows = list(reader)
    names = reader.fieldnames or []
    found = [f"{name}: no column {column}" for column in columns if column not in names]
    found += [
        f"{name}: column {column} stands twice"
        for column in columns
        if names.count(column) > 1
    ]
    # The text of an unknown column may be a record's, so only its place is named.
    found += [
        f"{name}: column {place} is not on the list"
        for place, given in enumerate(names, start=1)
        if given not in columns
    ]
    for number, row in enumerate(rows, start=1):
        if None in row:
            found.append(f"{name} row {number}: a field too many")
        found += [
            f"{name} row {number}: no {column}"
            for column in columns
            if column in names and not (row[column] or "").strip()
        ]
    return rows, found


def problems(manifest, terms, header):
    """Return what stops the manifest, from the bytes of its files."""
    rows, found = read_table(manifest, COLUMNS, MANIFEST)
    table, others = read_table(terms, TERMS_COLUMNS, TERMS)
    if found or others:
        return found + others
    known, forbidden = set(), set()
    for number, row in enumerate(table, start=1):
        key = (row["source"], row["client_or_state"])
        known.add(key)
        if row["terms"] == "forbids":
            forbidden.add(key)
        if row["terms"] not in WORDS or row["terms"] == "forbids":
            found.append(f"{TERMS} row {number}: its word is {row['terms']!r}")
    seen, links = set(), set()
    for number, row in enumerate(rows, start=1):
        where = f"{MANIFEST} row {number}"
        key = (row["source"], row["client_or_state"])
        if key not in known:
            found.append(f"{where}: its source or client has no row in {TERMS}")
        if key in forbidden:
            found.append(f"{where}: the terms of its source forbid it")
        if row["id"] in seen:
            found.append(f"{where}: a repeated id")
        seen.add(row["id"])
        if row["link"] in links:
            found.append(f"{where}: a link that another row has")
        links.add(row["link"])
        for name, form in FORMS.items():
            if not form.fullmatch(row[name]):
                found.append(f"{where}: {name} does not have the right form")
    if len(rows) < MIN_ROWS:
        found.append(f"{MANIFEST}: {len(rows)} rows, fewer than {MIN_ROWS}")
    facts = json.loads(header)
    found += [f"{HEADER}: no {n}" for n in ("version", "license") if not facts.get(n)]
    # Git may check the file out with other line ends; the hash is over LF.
    if facts.get("manifest_sha256") != sha256(manifest.replace(b"\r\n", b"\n")):
        found.append(f"{HEADER}: it belongs to another {MANIFEST}")
    return found


def check(manifest, terms, header):
    """Return the lines to print, or raise with the problems found."""
    found = problems(manifest, terms, header)
    if found:
        more = f"; and {len(found) - 20} more" if len(found) > 20 else ""
        raise ManifestError("; ".join(found[:20]) + more)
    rows, _ = read_table(manifest, COLUMNS, MANIFEST)
    table, _ = read_table(terms, TERMS_COLUMNS, TERMS)
    words = {(t["source"], t["client_or_state"]): t["terms"] for t in table}
    counts = Counter(
        (row["source"], words[row["source"], row["client_or_state"]]) for row in rows
    )
    lines = [f"{s}: {n} rows, terms: {word}" for (s, word), n in sorted(counts.items())]
    return [*lines, f"OK: {len(rows)} rows"]


# --------------------------------------------------------------------- CLI


def make_parser():
    """Return the command-line parser."""
    parser = argparse.ArgumentParser(
        prog="record_manifest", description="The public manifest of the records."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    options = {
        "bills": ("folder", "out"),
        "make": ("corpus", "run-report", "bills", "out"),
        "check": ("folder",),
    }
    for command, names in options.items():
        sub = commands.add_parser(command)
        for name in names:
            sub.add_argument(f"--{name}", required=True)
    return parser


def run(args):
    """Run one command; return the lines to print."""
    if args.command == "bills":
        return write_bills(args.folder, args.out)
    if args.command == "make":
        return write_manifest(args.corpus, args.run_report, args.bills, args.out)
    files = (Path(args.folder) / name for name in (MANIFEST, TERMS, HEADER))
    return check(*(path.read_bytes() for path in files))


def main(argv=None):
    """Run the command; return its exit code."""
    args = make_parser().parse_args(argv)
    refused = (
        ManifestError,
        state_bills.BillsError,
        source_link.SourceLinkError,
        build_corpus.atomic_write.LinkUnsupportedError,
    )
    try:
        lines = run(args)
    except refused as err:
        print(f"record_manifest: {err}", file=sys.stderr)
        return getattr(err, "exit_code", 2)
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as err:
        print(f"record_manifest: {type(err).__name__}", file=sys.stderr)
        return 2
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
