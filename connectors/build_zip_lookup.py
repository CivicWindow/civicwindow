"""Build the ZIP lookup file from two Census relationship files (ticket L376).

The builder reads three local files and writes one:

    --place-file       the Census ZCTA-to-place relationship file
    --county-file      the Census ZCTA-to-county relationship file
    --supported-file   the supported-set input file (JSON, in UTF-8)
    --out              the lookup file to write

These four options are all of them, and each is required: there are no defaults. The
format is described in connectors/registry/zip_lookup_format.md.

The builder uses the standard library only and makes no network call. Importing it
runs nothing; main(argv) takes the argument list, so tests call it directly.

Nothing is written unless every check has passed. A file that is not what the format
note says stops the build with ``bad_data``. Every message names a column, a field, a
file option or a line number. No message holds a row value or the found header line,
because a file with no header would show a data row there.
"""

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

LOOKUP_FORMAT = "civicwindow-zip-lookup"
LOOKUP_VERSION = "v0.1"
SUPPORTED_SET_FORMAT = "civicwindow-zip-supported-set"
SUPPORTED_SET_VERSION = "v0.1"
CITY = "city"
STATE = "state"
LIMITS = (
    "A ZCTA approximates a ZIP code's area and is not the ZIP code. The match is "
    "approximate: for some addresses it can miss or add a jurisdiction. The manual "
    "list is always offered."
)
NOTICE = (
    "Filtered to CivicWindow's supported jurisdictions; not produced or endorsed "
    "by the U.S. Census Bureau."
)
OPTIONS = ("--place-file", "--county-file", "--supported-file", "--out")
CREDIT_FORM = (
    'Source: {author}, "{title} ({file})," {product}, {vintage}, {url}, '
    "accessed {accessed}."
)

# The delimiter, the encoding and the column names below come from the public layout
# of the two files. The headers of the real files confirmed them.
CENSUS_DELIMITER = "|"
CENSUS_ENCODING = "utf-8-sig"
ZCTA_COLUMN = "GEOID_ZCTA5_20"
ZCTA_AREA_COLUMN = "AREALAND_ZCTA5_20"
PART_COLUMN = "AREALAND_PART"
PLACE_COLUMN = "GEOID_PLACE_20"
COUNTY_COLUMN = "GEOID_COUNTY_20"
ZCTA_LENGTH = 5
PLACE_GEOID_LENGTH = 7
COUNTY_GEOID_LENGTH = 5
STATE_CODE_LENGTH = 2
MAX_DIGITS = 18

REVIEW_BELOW = 0.01
SHARE_PLACES = Decimal("0.001")

CREDIT_FIELDS = (
    "author",
    "title",
    "file",
    "product",
    "vintage",
    "url",
    "accessed",
    "layout_url",
)
SOURCE_FILE_FIELDS = (*CREDIT_FIELDS, "sha256", "credit")
SUPPORTED_FIELDS = ("format", "version", "supported_set", "census_files", "entries")
SUPPORTED_SET_FIELDS = ("record", "blob", "status")
ENTRY_FIELDS = ("key", "name", "kind", "state", "geoid", "source_line")
KEY_PATTERN = r"[a-z0-9]+(?:-[a-z0-9]+)*"
STATE_PATTERN = r"[A-Z]{2}"
DATE_PATTERN = r"[0-9]{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12][0-9]|3[01])"
SHA256_PATTERN = r"[0-9a-f]{64}"
DIGITS_PATTERN = r"[0-9]+"

ADR_HEADING = "## Decision outcome"
ADR_STATE_COLUMN = "Validation state"
# The whole bold label that opens the cell of a supported row: "Validated." alone, or
# with its ticket, as in "Validated (L361).".
ADR_SUPPORTED = r"\*\*Validated(?: \(L[0-9]+\))?\.\*\*"
# How the cell of a row starts that is known and not supported.
ADR_NOT_SUPPORTED = ("**Counted", "**Owner-added")
ADR_STATE_SOURCE = r"State source: [^,]+, (?P<name>.+?) [0-9]{4}(?:-[0-9]{4})?"
ADR_SEPARATOR = r"[\s|:-]+"


class BadDataError(Exception):
    """Stop the build because a file is not what the format note says."""

    def __init__(self, problem):
        """Keep the problem text, led by the bad_data code."""
        super().__init__(f"bad_data: {problem}")


@dataclass
class FileRows:
    """Hold what the build takes from one Census file."""

    parts: dict
    totals: dict
    skipped: int
    sha256: str


@dataclass
class Built:
    """Hold the result of one build: the lookup, the review list, the skips."""

    lookup: dict
    review: list
    skipped: dict


def credit_line(meta):
    """Return the credit line that the fields of one Census file give."""
    return CREDIT_FORM.format(**meta)


def share_of(part, total):
    """Return part over total, rounded half up to three places."""
    exact = Decimal(part) / Decimal(total)
    return float(exact.quantize(SHARE_PLACES, rounding=ROUND_HALF_UP))


# --- Small checks that name a field and never the value found there


def require_text(value, where):
    """Check that a value is text with something in it."""
    if not isinstance(value, str) or value.strip() == "":
        raise BadDataError(f"{where} is empty or not text")


def require_date(value, where):
    """Check that a value is a date written YYYY-MM-DD."""
    if not isinstance(value, str) or re.fullmatch(DATE_PATTERN, value) is None:
        raise BadDataError(f"{where} is not a date written YYYY-MM-DD")


def is_digits(value):
    """Return True when a text is one or more ASCII digits and nothing else."""
    return re.fullmatch(DIGITS_PATTERN, value) is not None


def check_fields(data, listed, where):
    """Check that an object holds exactly the listed fields, naming no other."""
    if not isinstance(data, dict):
        raise BadDataError(f"{where} is not an object")
    lacking = ", ".join(name for name in listed if name not in data)
    if lacking:
        raise BadDataError(f"{where} lacks: {lacking}")
    if len(data) != len(listed):
        raise BadDataError(f"{where} has a field that the format does not list")


def check_source_file(entry, where):
    """Check one entry of source.files: its fields, its sha256 and its credit."""
    check_fields(entry, SOURCE_FILE_FIELDS, where)
    for name in CREDIT_FIELDS:
        require_text(entry[name], f"{where}.{name}")
    require_date(entry["accessed"], f"{where}.accessed")
    sha256 = entry["sha256"]
    if not isinstance(sha256, str) or re.fullmatch(SHA256_PATTERN, sha256) is None:
        raise BadDataError(f"{where}.sha256 is not 64 lowercase hex digits")
    if entry["credit"] != credit_line(entry):
        raise BadDataError(f"{where}.credit is empty or does not match its fields")


def check_source(source):
    """Check the source block: the fixed limits and notice, and every file entry."""
    if not isinstance(source, dict):
        raise BadDataError("source is not an object")
    if source.get("limits") != LIMITS:
        raise BadDataError("source.limits is not the fixed text")
    if source.get("notice") != NOTICE:
        raise BadDataError("source.notice is not the fixed text")
    files = source.get("files")
    if not isinstance(files, list) or not files:
        raise BadDataError("source.files is not a non-empty list")
    for index, entry in enumerate(files):
        check_source_file(entry, f"source.files[{index}]")


# --- The supported-set input file (W-3)


def check_census_file(meta, where):
    """Check the source fields that the supported-set file gives for one file."""
    if not isinstance(meta, dict):
        raise BadDataError(f"{where} is not an object")
    if set(meta) - set(CREDIT_FIELDS) - {"credit"}:
        raise BadDataError(f"{where} has a field that the format does not list")
    for name in CREDIT_FIELDS:
        if name not in meta:
            raise BadDataError(f"{where}.{name} is missing")
        require_text(meta[name], f"{where}.{name}")
    require_date(meta["accessed"], f"{where}.accessed")
    if "credit" in meta and meta["credit"] != credit_line(meta):
        raise BadDataError(f"{where}.credit does not match its fields")


def check_census_files(files, needs_county):
    """Check the census_files block; the county record is needed for a state."""
    if not isinstance(files, dict) or "place" not in files:
        raise BadDataError("census_files must be an object with a place record")
    if set(files) - {"place", "county"}:
        raise BadDataError("census_files has a field that the format does not list")
    check_census_file(files["place"], "census_files.place")
    if needs_county and "county" not in files:
        raise BadDataError("census_files.county is missing, and a state entry needs it")
    if "county" in files:
        check_census_file(files["county"], "census_files.county")


def check_entry(entry, where):
    """Check the fields of one supported place."""
    check_fields(entry, ENTRY_FIELDS, where)
    for name in ENTRY_FIELDS:
        require_text(entry[name], f"{where}.{name}")
    if entry["kind"] not in (CITY, STATE):
        raise BadDataError(f"{where}.kind is not city or state")
    if re.fullmatch(KEY_PATTERN, entry["key"]) is None:
        raise BadDataError(f"{where}.key is not a lowercase slug")
    if re.fullmatch(STATE_PATTERN, entry["state"]) is None:
        raise BadDataError(f"{where}.state is not two capital letters")
    length = PLACE_GEOID_LENGTH if entry["kind"] == CITY else STATE_CODE_LENGTH
    if len(entry["geoid"]) != length or not is_digits(entry["geoid"]):
        raise BadDataError(f"{where}.geoid is not a {length}-digit code")


def check_entries(entries):
    """Check every supported place and that none repeats a key, name or code."""
    if not isinstance(entries, list) or not entries:
        raise BadDataError("entries is not a non-empty list")
    keys = set()
    names = set()
    geoids = set()
    states = set()
    for index, entry in enumerate(entries):
        where = f"entries[{index}]"
        check_entry(entry, where)
        if entry["key"] in keys:
            raise BadDataError(f"{where}.key repeats an earlier entry")
        if entry["name"].casefold() in names:
            raise BadDataError(f"{where}.name repeats an earlier entry")
        if entry["geoid"] in geoids:
            raise BadDataError(f"{where}.geoid repeats an earlier entry")
        if entry["kind"] == STATE and entry["state"] in states:
            raise BadDataError(f"{where}.state already has a state entry")
        keys.add(entry["key"])
        names.add(entry["name"].casefold())
        geoids.add(entry["geoid"])
        if entry["kind"] == STATE:
            states.add(entry["state"])


def check_supported_set(data):
    """Check the supported-set input file; raise BadDataError on the first fault."""
    check_fields(data, SUPPORTED_FIELDS, "the supported-set file")
    if data["format"] != SUPPORTED_SET_FORMAT:
        raise BadDataError("format is not the supported-set format")
    if data["version"] != SUPPORTED_SET_VERSION:
        raise BadDataError("version is not the supported-set version")
    record = data["supported_set"]
    check_fields(record, SUPPORTED_SET_FIELDS, "supported_set")
    for name in SUPPORTED_SET_FIELDS:
        require_text(record[name], f"supported_set.{name}")
    check_entries(data["entries"])
    needs_county = any(entry["kind"] == STATE for entry in data["entries"])
    check_census_files(data["census_files"], needs_county)


# --- Reading the Census files


def read_bytes(path, option):
    """Return the bytes of a file, or raise bad_data naming the option."""
    try:
        return Path(path).read_bytes()
    except OSError:
        raise BadDataError(f"{option} could not be read") from None


def read_json(path, option):
    """Return the parsed JSON of a UTF-8 file, or raise bad_data naming the option."""
    raw = read_bytes(path, option)
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except ValueError:
        raise BadDataError(f"{option} is not JSON text in UTF-8") from None


def check_header(columns, expected, option):
    """Check that each expected column appears once in the header.

    The message names the expected columns that are missing or repeated. It never
    holds the found header, because a file with no header would show a data row.
    """
    missing = ", ".join(name for name in expected if columns.count(name) == 0)
    repeated = ", ".join(name for name in expected if columns.count(name) > 1)
    if missing or repeated:
        found = []
        if missing:
            found.append(f"missing: {missing}")
        if repeated:
            found.append(f"repeated: {repeated}")
        detail = "; ".join(found)
        raise BadDataError(f"header of {option} lacks the expected columns ({detail})")


def whole_number(value, where):
    """Return a text of ASCII digits as an integer, or raise bad_data."""
    if len(value) > MAX_DIGITS or not is_digits(value):
        raise BadDataError(f"{where} is not a whole number")
    return int(value)


def read_relationship(path, option, geoid_column, geoid_length, owner_length, owners):
    """Read one relationship file and return the parts that supported places hold.

    ``owners`` maps the first ``owner_length`` characters of a place's code to the
    key of the supported place that owns them. Rows for any other place are skipped
    before any number in them is read. A row with an empty GEOID_ZCTA5_20 names no
    ZIP code, so it is skipped and counted.
    """
    raw = read_bytes(path, option)
    try:
        lines = raw.decode(CENSUS_ENCODING).split("\n")
    except UnicodeDecodeError:
        raise BadDataError(f"{option} is not UTF-8 text") from None
    header = lines[0].rstrip("\r")
    if header == "":
        raise BadDataError(f"header of {option}: the file is empty")
    columns = header.split(CENSUS_DELIMITER)
    names = (ZCTA_COLUMN, ZCTA_AREA_COLUMN, geoid_column, PART_COLUMN)
    check_header(columns, names, option)
    at = {name: columns.index(name) for name in names}
    parts = {}
    totals = {}
    skipped = 0
    for number, line in enumerate(lines[1:], start=2):
        row = line.rstrip("\r")
        if row == "":
            continue
        where = f"{option} line {number}"
        fields = row.split(CENSUS_DELIMITER)
        if len(fields) != len(columns):
            raise BadDataError(f"{where} has the wrong number of columns")
        zcta = fields[at[ZCTA_COLUMN]]
        if zcta == "":
            skipped += 1
            continue
        geoid = fields[at[geoid_column]]
        if geoid != "" and (len(geoid) != geoid_length or not is_digits(geoid)):
            raise BadDataError(
                f"{where}: {geoid_column} is not a {geoid_length}-digit code"
            )
        owner = owners.get(geoid[:owner_length])
        if owner is None:
            continue
        if len(zcta) != ZCTA_LENGTH or not is_digits(zcta):
            raise BadDataError(
                f"{where}: {ZCTA_COLUMN} is not a {ZCTA_LENGTH}-digit code"
            )
        total_where = f"{where}: {ZCTA_AREA_COLUMN}"
        total = whole_number(fields[at[ZCTA_AREA_COLUMN]], total_where)
        part = whole_number(fields[at[PART_COLUMN]], f"{where}: {PART_COLUMN}")
        if total == 0 or part > total:
            raise BadDataError(f"{where}: the area columns do not fit one another")
        if totals.setdefault(zcta, total) != total:
            raise BadDataError(f"{total_where} differs between rows of a ZCTA")
        pair = (zcta, owner)
        parts[pair] = parts.get(pair, 0) + part
        if parts[pair] > total:
            raise BadDataError(f"{total_where} is exceeded by the parts of one place")
    return FileRows(parts, totals, skipped, hashlib.sha256(raw).hexdigest())


# --- Building the lookup


def source_entry(meta, sha256):
    """Return one source.files entry from a file's fields and its sha256."""
    entry = {name: meta[name] for name in CREDIT_FIELDS if name != "layout_url"}
    entry["sha256"] = sha256
    entry["layout_url"] = meta["layout_url"]
    entry["credit"] = credit_line(meta)
    return entry


def collect_pairs(rows, zips, review):
    """Add each pair of one file to zips, and list the pairs below the cut."""
    for (zcta, key), part in rows.parts.items():
        if part == 0:
            continue
        share = share_of(part, rows.totals[zcta])
        if share < REVIEW_BELOW:
            review.append((zcta, key, share))
        if share > 0:
            zips.setdefault(zcta, {})[key] = share


def build_lookup(place_path, county_path, supported):
    """Build the lookup from the two files and the supported-set data.

    The county file is read only when the supported set has a state entry.
    """
    check_supported_set(supported)
    entries = supported["entries"]
    cities = {row["geoid"]: row["key"] for row in entries if row["kind"] == CITY}
    states = {row["geoid"]: row["key"] for row in entries if row["kind"] == STATE}
    meta = supported["census_files"]
    place = read_relationship(
        place_path,
        "--place-file",
        PLACE_COLUMN,
        PLACE_GEOID_LENGTH,
        PLACE_GEOID_LENGTH,
        cities,
    )
    files = [source_entry(meta["place"], place.sha256)]
    county = None
    if states:
        county = read_relationship(
            county_path,
            "--county-file",
            COUNTY_COLUMN,
            COUNTY_GEOID_LENGTH,
            STATE_CODE_LENGTH,
            states,
        )
        files.append(source_entry(meta["county"], county.sha256))
    zips = {}
    review = []
    collect_pairs(place, zips, review)
    if county is not None:
        collect_pairs(county, zips, review)
    if not zips:
        raise BadDataError("no ZIP code matched a supported place")
    source = {"limits": LIMITS, "notice": NOTICE, "files": files}
    check_source(source)
    record = {name: supported["supported_set"][name] for name in SUPPORTED_SET_FIELDS}
    lookup = {
        "format": LOOKUP_FORMAT,
        "version": LOOKUP_VERSION,
        "supported_set": record,
        "source": source,
        "jurisdictions": [
            {name: row[name] for name in ("key", "name", "kind", "state")}
            for row in sorted(entries, key=lambda row: row["key"])
        ],
        "zips": {
            zcta: [{"j": key, "share": share} for key, share in sorted(found.items())]
            for zcta, found in sorted(zips.items())
        },
    }
    skipped = {
        "place": place.skipped,
        "county": None if county is None else county.skipped,
    }
    return Built(lookup, sorted(review), skipped)


def encode_lookup(lookup):
    """Return the bytes of the lookup file: ASCII, newline ends, the same each run."""
    return (json.dumps(lookup, indent=2, ensure_ascii=True) + "\n").encode("ascii")


def write_lookup(path, data):
    """Write the bytes through a temporary file, so a failure leaves no half file."""
    target = Path(path)
    temporary = target.with_name(target.name + ".part")
    try:
        temporary.write_bytes(data)
        temporary.replace(target)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


# --- The agreement with the ADR table (Z-12)


def adr_cells(line):
    """Return the cells of one line of a table, without the space around them."""
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def adr_entries(adr_text):
    """Return the entry and the state of each row of the ADR's decision table.

    An entry is a (kind, name) pair, from the first column. A state is the text
    of the column headed ADR_STATE_COLUMN. Return None when the heading, its
    table or that column is not found. A table with a header and no rows gives
    the empty list.
    """
    lines = adr_text.splitlines()
    start = None
    for number, line in enumerate(lines):
        if line.strip() == ADR_HEADING:
            start = number + 1
            break
    if start is None:
        return None
    table = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        if line.startswith("|"):
            table.append(line)
        elif table:
            break
    if len(table) < 2 or re.fullmatch(ADR_SEPARATOR, table[1]) is None:
        return None
    headers = adr_cells(table[0])
    if ADR_STATE_COLUMN not in headers:
        return None
    column = headers.index(ADR_STATE_COLUMN)
    rows = []
    for line in table[2:]:
        cells = adr_cells(line)
        found = re.fullmatch(ADR_STATE_SOURCE, cells[0])
        entry = (STATE, found["name"]) if found else (CITY, cells[0])
        rows.append((entry, cells[column] if column < len(cells) else ""))
    return rows


def check_agreement(jurisdictions, adr_text):
    """Return the problems between the file's places and the ADR's supported rows.

    A row is supported when its state opens with the whole label ADR_SUPPORTED.
    A row whose state starts with one of ADR_NOT_SUPPORTED is left out. Each
    problem is a code: adr_table_not_found, adr_state_unknown with a row number
    for any other state, adr_table_empty when no row is supported, file_only
    with a key, or adr_only with a row number. A row number counts every row of
    the table. An empty list means the two agree.
    """
    rows = adr_entries(adr_text)
    if rows is None:
        return ["adr_table_not_found"]
    problems = []
    supported = []
    for number, (entry, state) in enumerate(rows, start=1):
        if re.match(ADR_SUPPORTED, state):
            supported.append((number, entry))
        elif not state.startswith(ADR_NOT_SUPPORTED):
            problems.append(f"adr_state_unknown: row {number}")
    if not supported:
        return [*problems, "adr_table_empty"]
    in_file = {(place["kind"], place["name"]) for place in jurisdictions}
    in_adr = {entry for _, entry in supported}
    for place in sorted(jurisdictions, key=lambda place: place["key"]):
        if (place["kind"], place["name"]) not in in_adr:
            key = place["key"]
            problems.append(f"file_only: {key}")
    for number, entry in supported:
        if entry not in in_file:
            problems.append(f"adr_only: row {number}")
    return problems


# --- The command line


def make_parser():
    """Return the parser for the builder's four options and no others."""
    parser = argparse.ArgumentParser(
        prog="build_zip_lookup.py",
        description="Build the ZIP lookup file from two Census relationship files.",
        add_help=False,
        allow_abbrev=False,
    )
    for option in OPTIONS:
        parser.add_argument(option, required=True, metavar="PATH")
    return parser


def skipped_line(label, count):
    """Return the line that tells how many rows of one file were skipped."""
    if count is None:
        return f"{label} file: not read (no state entry)"
    return f"{label} file: rows skipped for an empty {ZCTA_COLUMN}: {count}"


def report(built):
    """Show the pairs below the cut, the skipped rows and the number of ZIP codes."""
    if built.review:
        print(f"pairs with a share below {REVIEW_BELOW} (the match drops them):")
        for zcta, key, share in built.review:
            print(f"{zcta} {key} {share:.3f}")
    print(skipped_line("place", built.skipped["place"]))
    print(skipped_line("county", built.skipped["county"]))
    count = len(built.lookup["zips"])
    print(f"ZIP codes written: {count}")


def main(argv=None):
    """Run the build from an argument list and return the exit code.

    The exit code is 0 for a written file, 1 for bad data or a failed write, and 2
    for a command line that is not exactly the four options.
    """
    try:
        args = make_parser().parse_args(argv)
    except SystemExit as stop:
        return stop.code
    try:
        supported = read_json(args.supported_file, "--supported-file")
        built = build_lookup(args.place_file, args.county_file, supported)
    except BadDataError as stop:
        print(stop, file=sys.stderr)
        return 1
    try:
        write_lookup(args.out, encode_lookup(built.lookup))
    except OSError:
        print("write_failed: --out could not be written", file=sys.stderr)
        return 1
    report(built)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
