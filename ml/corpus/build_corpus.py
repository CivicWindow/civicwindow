"""Sample corpus from a local records copy, with no live pull.

Command:
  build --copy DIR --sums SHA256SUMS --out DIR

The command checks every file named in the sums file first. On a mismatch it
exits 3 and writes nothing. It reads <client>/matters.jsonl for each client and
keeps the nine matter fields of ml/sources/legistar.py (MATTER_FIELDS, :62-72 at
commit 760093c7). The title is MatterName, or MatterTitle when MatterName is
missing or blank, with each run of whitespace (TITLE_SPACE_CODES) made one space and
none left at either end. The nine fields stay as the source has them. A record
with neither is kept and counted as null-title. Records are
ordered by client, then MatterId. Before any write, a privacy scan refuses a
key-like value.

Outputs:
  corpus.jsonl         the records, with text; it stays local, never staged
  corpus_manifest.csv  id, client, title_sha256; no text
  corpus_counts.json   counts per client, the null-title count, the count of
                       titles that the cleaning changed, and the total
  corpus_header.json   the input hashes, this file's sha256, the id-list hash

An --out inside the repository is refused, because corpus.jsonl holds titles.

The four are written through ml/labelling/_atomic_write.py: all or none. A
failed write leaves none of them behind, and the out folder goes too if this
run made it.

Exit codes: 0 done; 1 the out folder's file system cannot make hard links, and
nothing is left behind; 2 a refused input (records, privacy scan, out folder) or
a failed read or write; 3 a sums file or a listed file that cannot be read, or a
file that does not match the sums file.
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
from pathlib import Path

# ml/sources/legistar.py MATTER_FIELDS (:62-72 at 760093c7), copied in order. The
# test checks this copy against legistar.py when that file is next to ml/corpus/.
MATTER_FIELDS = (
    "MatterId",
    "MatterGuid",
    "MatterIntroDate",
    "MatterBodyName",
    "MatterTypeName",
    "MatterStatusName",
    "MatterName",
    "MatterTitle",
    "MatterLastModifiedUtc",
)
MATTERS_FILE = "matters.jsonl"
RUN_REPORT = "run_report.json"
OUTPUT_FILES = (
    "corpus.jsonl",
    "corpus_manifest.csv",
    "corpus_counts.json",
    "corpus_header.json",
)
REPO_ROOT = Path(__file__).resolve().parents[2]
SUMS_LINE = re.compile(r"^([0-9a-fA-F]{64}) [ *](.+)$")
# The privacy scan. A key is a run of 40 or more of A-Z a-z 0-9 _ -, searched
# within a value. A token parameter
# is the shape test_sources_legistar.py refuses (:458, 760093c7). The policy is
# governance/SECURITY_POLICY.md :5: keep tokens and keys out of generated files.
KEY_SHAPE = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{40,}(?![A-Za-z0-9_-])")
TOKEN_PARAM = re.compile(r"token=[^\s<'\"{]")
# Half of a character pair: a JSON escape such as \ud800 with no partner. UTF-8
# cannot hold it, so a title with one cannot be hashed.
HALF_PAIR = re.compile(r"[\ud800-\udfff]")
# The 29 characters that count as whitespace in a title. The app's titles are to be
# cleaned with the same list. It is written out because Python's and Kotlin's own
# whitespace tests differ, so don't replace it with \s, split() or strip().
TITLE_SPACE_CODES = (
    *range(0x0009, 0x000E),
    *range(0x001C, 0x0020),
    0x0020,
    0x0085,
    0x00A0,
    0x1680,
    *range(0x2000, 0x200B),
    0x2028,
    0x2029,
    0x202F,
    0x205F,
    0x3000,
)
TITLE_SPACES = re.compile("[" + "".join(map(chr, TITLE_SPACE_CODES)) + "]+")


class CorpusError(Exception):
    """A refused input. The command exits with `exit_code`."""

    exit_code = 2


class SumsError(CorpusError):
    """A file does not match the sums file, or is not listed in it."""

    exit_code = 3


class NoHardLinkError(CorpusError):
    """The out folder's file system cannot make hard links; nothing was written."""

    exit_code = 1


def _load_atomic_write():
    """Load ml/labelling/_atomic_write.py once, from its path, under one name."""
    name = "ml.labelling._atomic_write"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parents[1] / "labelling" / "_atomic_write.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


atomic_write = _load_atomic_write()


# ----------------------------------------------------------------- helpers


def sha256_file(path):
    """Return the sha256 of a file's bytes."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_text(text):
    """Return the sha256 of a text's UTF-8 bytes."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def dumps(obj):
    """Return one JSON line: sorted keys, no spaces, ASCII only."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def clean_title(text):
    """Return `text` with each TITLE_SPACES run as one space, and none at the ends."""
    return TITLE_SPACES.sub(" ", text).strip(" ")


def source_title(row):
    """Return the first title field that is not blank, as the source has it, or None."""
    for key in ("MatterName", "MatterTitle"):
        value = row.get(key)
        if isinstance(value, str) and clean_title(value):
            return value
    return None


def title_of(row):
    """Return the cleaned MatterName, or MatterTitle when that is blank, or None."""
    text = source_title(row)
    return None if text is None else clean_title(text)


# -------------------------------------------------------------------- copy


def read_sums(sums):
    """Return {relative path: sha256} from a sha256sum-style file."""
    try:
        text = Path(sums).read_text(encoding="utf-8")
    except OSError as err:
        raise SumsError(f"cannot read the sums file: {type(err).__name__}") from None
    except UnicodeDecodeError:
        raise SumsError("the sums file is not UTF-8") from None
    listed = {}
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        match = SUMS_LINE.match(line)
        if not match:
            raise SumsError(f"sums file line {number}: not a sha256sum line")
        rel = match.group(2).strip().replace("\\", "/").removeprefix("./")
        if rel.startswith("/") or ":" in rel or ".." in rel.split("/"):
            raise SumsError(f"sums file line {number}: a path outside the copy")
        if rel in listed:
            raise SumsError(f"sums file line {number}: {rel} is listed twice")
        listed[rel] = match.group(1).lower()
    if not listed:
        raise SumsError("the sums file lists no file")
    return listed


def matters_files(copy):
    """Return the sorted */matters.jsonl files of the copy."""
    try:
        return sorted(Path(copy).glob(f"*/{MATTERS_FILE}"))
    except OSError as err:
        raise CorpusError(f"cannot list the copy: {type(err).__name__}") from None


def verify_copy(copy, sums):
    """Check every listed file, and that every matters file is listed."""
    copy = Path(copy)
    listed = read_sums(sums)
    for rel, digest in sorted(listed.items()):
        path = copy / rel
        try:
            found = sha256_file(path) if path.is_file() else None
        except OSError as err:
            raise SumsError(f"{rel}: cannot read ({type(err).__name__})") from None
        if found is None:
            raise SumsError(f"{rel}: listed in the sums file but missing")
        if found != digest:
            raise SumsError(f"{rel}: sha256 does not match the sums file")
    for path in matters_files(copy):
        rel = path.relative_to(copy).as_posix()
        if rel not in listed:
            raise SumsError(f"{rel}: not listed in the sums file")
    return listed


def read_rows(path, where):
    """Yield (line number, object) for each non-blank line of a JSONL file."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as err:
        raise CorpusError(f"cannot read {where}: {type(err).__name__}") from None
    except UnicodeDecodeError:
        raise CorpusError(f"{where} is not UTF-8") from None
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise CorpusError(f"{where} line {number}: not valid JSON") from None
        if not isinstance(row, dict):
            raise CorpusError(f"{where} line {number}: not an object")
        yield number, row


def read_records(copy):
    """Return the corpus records, ordered by client, then MatterId.

    A record's id is "<client>-<MatterId>". A missing or non-integer MatterId, a
    title with half of a character pair and a duplicate id are refused; the message
    names the line or the id only.
    """
    files = matters_files(copy)
    if not files:
        raise CorpusError(f"the copy holds no */{MATTERS_FILE}")
    records = []
    for path in files:
        client = path.parent.name
        where = f"{client}/{MATTERS_FILE}"
        rows = {}
        for number, row in read_rows(path, where):
            matter_id = row.get("MatterId")
            if not isinstance(matter_id, int) or isinstance(matter_id, bool):
                raise CorpusError(f"{where} line {number}: MatterId not an integer")
            record_id = f"{client}-{matter_id}"
            if matter_id in rows:
                raise CorpusError(f"{where}: duplicate id {record_id}")
            kept = {key: row.get(key) for key in MATTER_FIELDS}
            title = title_of(kept)
            if title is not None and HALF_PAIR.search(title):
                raise CorpusError(
                    f"{where} line {number}: the title holds half of a character pair"
                )
            rows[matter_id] = {
                **kept,
                "id": record_id,
                "client": client,
                "title": title,
            }
        records += [rows[key] for key in sorted(rows)]
    return records


def privacy_scan(records):
    """Refuse a key-like value before any write; name the id and field only."""
    for record in records:
        for key in MATTER_FIELDS:
            value = record[key]
            if isinstance(value, str) and (
                KEY_SHAPE.search(value) or TOKEN_PARAM.search(value)
            ):
                raise CorpusError(
                    f"privacy scan: {record['id']} field {key} holds a key-like value"
                )


# ----------------------------------------------------------------- outputs


def ids_sha256(records):
    """Return the sha256 of the corpus ids, one per line, each line ending in LF."""
    return sha256_text("".join(record["id"] + "\n" for record in records))


def render_outputs(copy, sums, records):
    """Return {file name: text} for the four outputs."""
    manifest = io.StringIO()
    writer = csv.writer(manifest, lineterminator="\n")
    writer.writerow(["id", "client", "title_sha256"])
    per_client = {}
    null_titles = 0
    titles_changed = 0
    for record in records:
        title = record["title"]
        null_titles += title is None
        titles_changed += title != source_title(record)
        per_client[record["client"]] = per_client.get(record["client"], 0) + 1
        digest = "" if title is None else sha256_text(title)
        writer.writerow([record["id"], record["client"], digest])
    counts = {
        "per_client": per_client,
        "null_title": null_titles,
        "titles_changed": titles_changed,
        "total": len(records),
    }
    report = Path(copy) / RUN_REPORT
    try:
        hashes = {
            "sums_sha256": sha256_file(sums),
            "run_report_sha256": sha256_file(report) if report.is_file() else None,
            "code_sha256": sha256_file(__file__),
        }
    except OSError as err:
        raise CorpusError(f"cannot read a file to hash: {type(err).__name__}") from None
    header = {
        "copy_folder": Path(copy).resolve().name,
        **hashes,
        "corpus_ids_sha256": ids_sha256(records),
        "record_count": len(records),
    }
    return {
        "corpus.jsonl": "".join(dumps(record) + "\n" for record in records),
        "corpus_manifest.csv": manifest.getvalue(),
        "corpus_counts.json": json.dumps(counts, indent=2, sort_keys=True) + "\n",
        "corpus_header.json": json.dumps(header, indent=2, sort_keys=True) + "\n",
    }


def build(copy, sums, out):
    """Build the corpus from the copy and write the four outputs to `out`.

    The four outputs are written through ml/labelling/_atomic_write.py: all or
    none. A failed write leaves none of them in `out`, and removes `out` if this
    call made it. If the cleanup cannot remove a file (a scanner may hold it
    open), the leftover file makes the next run into that folder refused, so
    delete it by hand first. A file system without hard links is refused with
    NoHardLinkError, and nothing is written.
    """
    out = Path(out)
    if out.resolve().is_relative_to(REPO_ROOT):
        raise CorpusError("corpus.jsonl holds titles; --out is inside the repository")
    try:
        in_use = out.exists() and (not out.is_dir() or any(out.iterdir()))
    except OSError as err:
        raise CorpusError(f"cannot read the out folder: {type(err).__name__}") from None
    if in_use:
        raise CorpusError("the out folder must be empty or absent")
    verify_copy(copy, sums)
    records = read_records(copy)
    privacy_scan(records)
    files = render_outputs(copy, sums, records)
    data = {name: files[name].encode("utf-8") for name in OUTPUT_FILES}
    try:
        atomic_write.write_all(out, data)
    except atomic_write.LinkUnsupportedError as err:
        raise NoHardLinkError(f"cannot write the outputs: {err}") from None
    except OSError as err:
        raise CorpusError(f"cannot write the outputs: {type(err).__name__}") from None
    return json.loads(files["corpus_counts.json"])


# --------------------------------------------------------------------- CLI


def make_parser():
    """Return the command-line parser."""
    parser = argparse.ArgumentParser(
        prog="build_corpus", description="Sample corpus from a records copy."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    build_parser = commands.add_parser("build", help="build the corpus from a copy")
    build_parser.add_argument("--copy", required=True, help="the records copy folder")
    build_parser.add_argument("--sums", required=True, help="the copy's sums file")
    build_parser.add_argument("--out", required=True, help="an empty or new folder")
    return parser


def main(argv=None):
    """Run the command; return its exit code."""
    args = make_parser().parse_args(argv)
    try:
        counts = build(args.copy, args.sums, args.out)
    except CorpusError as err:
        print(f"build_corpus: {err}", file=sys.stderr)
        return err.exit_code
    print(json.dumps(counts, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
