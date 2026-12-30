"""Read the bills of six state sessions, and their links, from Open States bulk files.

Command:
  check --folder DIR

DIR holds the six zips of SOURCES. Each zip has CSV files for one session. Two members
are read, in memory: the one that ends in _bills.csv (for Texas in _88_bills.csv,
because two of its members end in _bills.csv), and the one that ends in
_bill_sources.csv, which gives the links. For its counts the command also reads the
ids and the addresses in the two members with the versions of the bills and the links
to their text. No other member is opened, because some hold people's names. The title
follows the rule of build_corpus.py.

The command prints counts, and for each zip its name, its state, its session, the
file's jurisdiction and session_identifier, the names of its other columns, and the
forms of its source addresses: N stands for each run of digits, and the values of a
query are left out. A form is named only if at least two bills and at least one in a
hundred of the session's bills have it, ten at most; the others are counted. It prints
no title field and no id field, and an address only in its form. A form keeps the
letters of its address, so a named one can show words, and an address with no number
and no query value is then shown whole. A member that cannot be read stops the command;
the message names the zip and, where there is one, the member, the line or a column.
Only for the two members with the versions the message takes the place of the count.

Exit codes: 0 done; 2 a refused input; 3 a zip is not the file that SOURCES names.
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
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

BILLS = "_bills.csv"
LINKS = "_bill_sources.csv"
VERSIONS = "_bill_versions.csv"
TEXTS = "_bill_version_links.csv"
BILL_FIELDS = ("id", "identifier", "title", "session_identifier", "jurisdiction")
LINK_FIELDS = ("bill_id", "url")
VERSION_FIELDS = ("id", "bill_id")
TEXT_FIELDS = ("version_id", "url")
WEB = ("https://", "http://")
FORMS_NAMED = 10
BILL_COUNTS = (
    "rows",
    "bills",
    "missing_title",
    "titles_changed",
    "repeated_id",
    "repeated_identifier",
    "suspect_text",
)
LINK_COUNTS = (
    "rows",
    "unknown_bill",
    "no_web_address",
    "bills_without_link",
    "bills_with_several_links",
)
# Signs of a wrong encoding: the replacement character, a control character of the
# range 0080 to 009F (0085 is whitespace in the title rule), or some of the pairs that
# UTF-8 text shows when it was read as Windows-1252.
SUSPECT = re.compile(
    "[\ufffd\u0080-\u0084\u0086-\u009f]"
    "|\u00c2[\u00a0-\u00bf]"
    "|\u00c3[\u0080-\u00bf\u0152-\u0192\u02c6\u02dc\u2013-\u2122]"
    "|\u00e2\u20ac"
)


@dataclass(frozen=True)
class Source:
    """One bulk file: its name, its sha256, and the state and session it holds.

    `bills` is the ending of the member that holds the bills.
    """

    name: str
    sha256: str
    state: str
    session: str
    bills: str = BILLS


SOURCES = (
    Source(
        "WI_2023_csv_3qcoxR24Z22u4pjl56iyLb.zip",
        "d97e29a3e6ac0990060abc0c9b769a734530409595be07c29acb04b753894c4d",
        "Wisconsin",
        "2023-2024",
    ),
    Source(
        "WA_2023-2024_csv_5L2zS7sZbaCMVTWlv9BDVw.zip",
        "7957bb5d614246d7f5236a75aff605faa7abec7d1eb4713e9f9183199e158f3b",
        "Washington",
        "2023-2024",
    ),
    Source(
        "GA_2023_24_csv_1KjYyyHcamwcBEk5SSehhq.zip",
        "da2dc819ae05a0af7b1f7b97445b6e205fa574b7339d6773ce542cec95e45b8a",
        "Georgia",
        "2023-2024",
    ),
    Source(
        "NC_2023_csv_2AGiWt3JwIxMPk1UiVIWKG.zip",
        "22a26e28ad410e6075f1be3c5a59f57f26245e12ef3ded076922427c8c028002",
        "North Carolina",
        "2023-2024",
    ),
    Source(
        "TX_88_csv_770AhBtio32avpumoYCWQM.zip",
        "9712b355665973d9415e2da190029f0cfd2792154ef2d7dac5902aecdd704698",
        "Texas",
        "88th Legislature, regular session (2023)",
        bills="_88_bills.csv",
    ),
    Source(
        "FL_2023_csv_1IKnCRQYJV0UX3xWfUDhJe.zip",
        "29e7079937a2c4919e66652bbe9d1d3521c989d822152b779861b3d286dea2a8",
        "Florida",
        "2023, regular session",
    ),
)


class BillsError(Exception):
    """A refused input. The command exits with `exit_code`."""

    exit_code = 2


class WrongFileError(BillsError):
    """A zip does not have the sha256 that SOURCES gives."""

    exit_code = 3


def _load_build_corpus():
    """Load ml/corpus/build_corpus.py once, from its path, under one name."""
    name = "ml.corpus.build_corpus"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parent / "build_corpus.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


build_corpus = _load_build_corpus()


def read_zip(folder, source):
    """Return the bytes of one source's zip if their hash is the right one."""
    try:
        data = (Path(folder) / source.name).read_bytes()
    except OSError as err:
        raise BillsError(f"cannot read the zip: {type(err).__name__}") from None
    if hashlib.sha256(data).hexdigest() != source.sha256:
        raise WrongFileError("the zip's sha256 is not the one in SOURCES")
    return data


def read_member(data, suffix):
    """Return the bytes of the one member of the zip whose name ends in `suffix`."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            found = [m for m in archive.infolist() if m.filename.endswith(suffix)]
            if len(found) != 1:
                raise BillsError(f"{len(found)} members end in {suffix}, not 1")
            return archive.read(found[0])
    except (
        zipfile.BadZipFile,
        zlib.error,
        EOFError,
        NotImplementedError,
        OSError,
        RuntimeError,
    ) as err:
        raise BillsError(f"cannot read the zip: {type(err).__name__}") from None


def read_table(content, fields, suffix):
    """Return (rows, other columns) of a CSV; a row is (line number, its `fields`)."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise BillsError(f"{suffix} is not UTF-8") from None
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    rows = []
    try:
        header = list(reader.fieldnames or [])
        missing = [name for name in fields if name not in header]
        if missing or len(set(header)) != len(header):
            # In a file without a header, anything else could be a value.
            names = [name for name in header if re.fullmatch("[a-z_]+", name)]
            raise BillsError(
                f"{suffix} lacks {missing} or names a column twice; it has {names}"
            )
        for row in reader:
            if None in row or None in row.values():
                raise BillsError(f"{suffix} line {reader.line_num}: a ragged row")
            rows.append((reader.line_num, {name: row[name] for name in fields}))
    except csv.Error:
        raise BillsError(f"{suffix} line {reader.line_num}: not valid CSV") from None
    return rows, [name for name in header if name not in fields]


def read_bills(content):
    """Return ({id: bill}, counts, other columns) from the bytes of the bills CSV.

    A bill has the BILL_FIELDS; its title is cleaned, or None when it is blank. Of two
    rows with one id the first is kept, and the counts say so.
    """
    rows, others = read_table(content, BILL_FIELDS, BILLS)
    for name in ("jurisdiction", "session_identifier"):
        values = {row[name] for _, row in rows}
        if len(values) != 1:
            raise BillsError(f"{BILLS} has {len(values)} values of {name}, not 1")
        if not next(iter(values)).strip():
            raise BillsError(f"{BILLS} has a blank {name}")
    bills, identifiers = {}, set()
    counts = dict.fromkeys(BILL_COUNTS, 0)
    for line, row in rows:
        if not row["id"].strip():
            raise BillsError(f"{BILLS} line {line}: no id")
        title = build_corpus.clean_title(row["title"])
        counts["rows"] += 1
        counts["missing_title"] += not title
        counts["titles_changed"] += bool(title) and title != row["title"]
        counts["suspect_text"] += SUSPECT.search(title) is not None
        if row["id"] in bills:
            counts["repeated_id"] += 1
            continue
        number = row["identifier"]
        counts["repeated_identifier"] += bool(number.strip()) and number in identifiers
        identifiers.add(number)
        bills[row["id"]] = {**row, "title": title or None}
    counts["bills"] = len(bills)
    return bills, counts, others


def read_links(content, bills):
    """Return ({id: link}, counts, other columns) from the bytes of the links CSV.

    A bill with several links gets the first in text order. An address that ends in
    ?wsdl describes a web service and is taken only if the bill has no other.
    """
    rows, others = read_table(content, LINK_FIELDS, LINKS)
    counts = dict.fromkeys(LINK_COUNTS, 0)
    found = {}
    for _, row in rows:
        counts["rows"] += 1
        if row["bill_id"] not in bills:
            counts["unknown_bill"] += 1
        elif not row["url"].startswith(WEB):
            counts["no_web_address"] += 1
        else:
            found.setdefault(row["bill_id"], set()).add(row["url"])
    counts["bills_without_link"] = len(bills) - len(found)
    counts["bills_with_several_links"] = sum(len(urls) > 1 for urls in found.values())
    links = {
        bill_id: min(urls, key=lambda url: (url.endswith("?wsdl"), url))
        for bill_id, urls in found.items()
    }
    return links, counts, others


def load(folder, source):
    """Return (bills, links, summary) of one source; the summary has no record text."""
    data = read_zip(folder, source)
    bills, bill_counts, bill_others = read_bills(read_member(data, source.bills))
    links, link_counts, link_others = read_links(read_member(data, LINKS), bills)
    first = next(iter(bills.values()))
    summary = {
        "zip": source.name,
        "state": source.state,
        "session": source.session,
        "jurisdiction": first["jurisdiction"],
        "session_identifier": first["session_identifier"],
        "bills": bill_counts,
        "links": link_counts,
        "other_columns": {BILLS: bill_others, LINKS: link_others},
    }
    return bills, links, summary


def address_form(url):
    """Return an address with N for each run of digits, without its query's values."""
    path, mark, query = url.partition("?")
    return re.sub(r"[0-9]+", "N", path + mark + re.sub(r"=[^&#]*", "=", query))


def address_forms(content, bills):
    """Return the forms of the source addresses, the one with the most bills first.

    A form is named only if at least two bills and at least one in a hundred of the
    session's bills have it, ten at most; the others are counted in not_named. A form
    of few bills can be a bill's own address or hold words of theirs. Each named form
    has its number of bills and of different addresses.
    """
    having, addresses = {}, {}
    for _, row in read_table(content, LINK_FIELDS, LINKS)[0]:
        if row["bill_id"] in bills and row["url"].startswith(WEB):
            form = address_form(row["url"])
            having.setdefault(form, set()).add(row["bill_id"])
            addresses.setdefault(form, set()).add(row["url"])
    order = sorted(having, key=lambda form: (-len(having[form]), form))
    named = [
        form
        for form in order
        if len(having[form]) > 1 and 100 * len(having[form]) >= len(bills)
    ][:FORMS_NAMED]
    return {
        "named": [
            {
                "form": form,
                "bills": len(having[form]),
                "addresses": len(addresses[form]),
            }
            for form in named
        ],
        "not_named": len(order) - len(named),
    }


def count_texts(data, bills):
    """Return the number of bills with a link to their text, or why there is none."""
    try:
        content = read_member(data, VERSIONS)
        versions, version_others = read_table(content, VERSION_FIELDS, VERSIONS)
        content = read_member(data, TEXTS)
        texts, text_others = read_table(content, TEXT_FIELDS, TEXTS)
    except BillsError as err:
        return {"not_counted": str(err)}
    bill_of = {row["id"]: row["bill_id"] for _, row in versions}
    linked = [row["version_id"] for _, row in texts if row["url"].startswith(WEB)]
    found = {bill_of.get(version_id) for version_id in linked}
    return {
        "bills_with_text_link": len(bills.keys() & found),
        "other_columns": {VERSIONS: version_others, TEXTS: text_others},
    }


def look_closer(folder, source, bills):
    """Return what only ``check`` says: the address forms and the links to a text."""
    data = read_zip(folder, source)
    return {
        "source_addresses": address_forms(read_member(data, LINKS), bills),
        "text_links": count_texts(data, bills),
    }


def make_parser():
    """Return the command-line parser."""
    parser = argparse.ArgumentParser(
        prog="state_bills", description="Read the stored state bills."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="print the counts of the six zips")
    check.add_argument("--folder", required=True, help="the folder with the zips")
    return parser


def main(argv=None):
    """Run the command; return its exit code."""
    args = make_parser().parse_args(argv)
    summaries = []
    for source in SOURCES:
        try:
            bills, _, summary = load(args.folder, source)
            summaries.append({**summary, **look_closer(args.folder, source, bills)})
        except BillsError as err:
            print(f"state_bills: {source.name}: {err}", file=sys.stderr)
            return err.exit_code
    print(json.dumps(summaries, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
