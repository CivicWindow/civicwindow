"""Weak labels: provisional taxonomy v0 topic labels from rules.

The labels come from the rules file only, never from a model. Each record gets
the sorted union of the labels its rules give, the ids of the rules that fired,
and a queue reason for the review in stage 3.2:

  no_rule        no rule fired
  category_only  only source-category rules fired
  keyword_only   only keyword rules fired
  agree          both kinds fired and their labels share at least one id
  conflict       both kinds fired and their labels share no id

Command:
  run --copy DIR --sums SHA256SUMS --out DIR [--rules FILE] [--taxonomy FILE]

The command checks every file named in the sums file before it reads a record.
On a mismatch it exits 3 and writes nothing. Its three outputs hold ids, labels,
rule ids and counts only, never record text. It makes no network call and
imports no HTTP or SDK module.

Exit codes: 0 done; 1 the out folder's file system cannot make hard links; 2 a
refused input (rules, taxonomy, records, out folder), a failed listing of the
copy or a failed write; 3 a sums file or a listed file that cannot be read, or a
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
from dataclasses import dataclass, field
from pathlib import Path

TAXONOMY_VERSION = "v0"
# The nine taxonomy v0 ids: civic-topics-v0.md :26-34 (sha256 99e278cb).
TAXONOMY_V0_IDS = (
    "housing",
    "zoning",
    "transportation",
    "utilities",
    "taxes",
    "schools",
    "public_space",
    "development",
    "local_services",
)
KINDS = ("source_category", "keyword")
# The text fields of a matter row, from MATTER_FIELDS in ml/sources/legistar.py
# (:62-72 at commit 760093c7). A rule may read only these.
RULE_FIELDS = (
    "MatterName",
    "MatterTitle",
    "MatterBodyName",
    "MatterTypeName",
    "MatterStatusName",
)
QUEUE_REASONS = ("no_rule", "category_only", "keyword_only", "agree", "conflict")
ML_DIR = Path(__file__).resolve().parents[1]
DEFAULT_RULES = ML_DIR / "labelling" / "weak_label_rules_v0_r2.json"
DEFAULT_TAXONOMY = ML_DIR / "taxonomy" / "civic-topics-v0.md"
MATTERS_FILE = "matters.jsonl"
OUTPUT_FILES = ("weak_labels.jsonl", "review_queue.csv", "weak_labels_header.json")
TAXONOMY_ROW = re.compile(r"^\| `([a-z_]+)` \|")
SUMS_LINE = re.compile(r"^([0-9a-fA-F]{64}) [ *](.+)$")


class WeakLabelError(Exception):
    """A refused input. The command exits with `exit_code`."""

    exit_code = 2


class SumsError(WeakLabelError):
    """A file does not match the sums file, or is not listed in it."""

    exit_code = 3


class NoHardLinkError(WeakLabelError):
    """The out folder's file system cannot make hard links."""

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


@dataclass(frozen=True)
class Rule:
    """One checked row of the rules file."""

    rule_id: str
    kind: str
    field: str
    match: tuple[str, ...]
    labels: tuple[str, ...]
    taxonomy_version: str
    folded: frozenset[str] = field(compare=False, default=frozenset())
    pattern: re.Pattern[str] | None = field(compare=False, default=None)


# ----------------------------------------------------------------- helpers


def sha256_file(path):
    """Return the sha256 of a file's bytes."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def dumps(obj):
    """Return one JSON line: sorted keys, no spaces, ASCII only."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def is_null(value):
    """Return True for a value that holds no text."""
    return not isinstance(value, str) or not value.strip()


def decode_text(data, name, error=WeakLabelError):
    """Return UTF-8 `data` as text, line ends translated as read_text does."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise error(f"{name} is not UTF-8") from None
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read_input(path, name, error=WeakLabelError):
    """Return (text, sha256) from one read: parse and hash the same bytes."""
    try:
        data = Path(path).read_bytes()
    except OSError as err:
        raise error(f"cannot read {name}: {type(err).__name__}") from None
    return decode_text(data, name, error), hashlib.sha256(data).hexdigest()


def read_json(path, what):
    """Return (data, sha256) of a JSON file; a failure names the kind, not content."""
    text, digest = read_input(path, f"the {what}")
    try:
        return json.loads(text), digest
    except json.JSONDecodeError as err:
        raise WeakLabelError(
            f"the {what} is not valid JSON (line {err.lineno})"
        ) from None


# ------------------------------------------------------------------- rules


def keyword_pattern(terms):
    """Return one pattern for whole-word, case-folded matches of `terms`."""
    parts = [r"\s+".join(re.escape(w) for w in t.casefold().split()) for t in terms]
    return re.compile(r"(?<!\w)(?:" + "|".join(parts) + r")(?!\w)")


def check_rule(number, row, known, seen):
    """Return a `Rule` for one row of the rules file, or raise naming the rule."""
    if not isinstance(row, dict):
        raise WeakLabelError(f"rule {number}: not an object")
    rule_id = row.get("rule_id")
    if not isinstance(rule_id, str) or not rule_id.strip():
        raise WeakLabelError(f"rule {number}: 'rule_id' must be a non-empty string")
    name = f"rule {rule_id!r}"
    if rule_id in seen:
        raise WeakLabelError(f"{name}: duplicate rule_id")
    seen.add(rule_id)
    kind = row.get("kind")
    if kind not in KINDS:
        raise WeakLabelError(f"{name}: unknown kind {kind!r}")
    source_field = row.get("field")
    if source_field not in RULE_FIELDS:
        raise WeakLabelError(f"{name}: unknown field {source_field!r}")
    match = row.get("match")
    if not isinstance(match, list) or not match or not all(map(is_text, match)):
        raise WeakLabelError(f"{name}: 'match' must be a list of non-empty strings")
    labels = row.get("labels")
    if not isinstance(labels, list) or not labels or not all(map(is_text, labels)):
        raise WeakLabelError(f"{name}: 'labels' must be a list of non-empty strings")
    unknown = sorted(set(labels) - known)
    if unknown:
        raise WeakLabelError(f"{name}: label {unknown[0]!r} is not a taxonomy v0 id")
    if len(set(labels)) != len(labels):
        raise WeakLabelError(f"{name}: a label is listed twice")
    version = row.get("taxonomy_version")
    if version != TAXONOMY_VERSION:
        raise WeakLabelError(f"{name}: 'taxonomy_version' must be 'v0'")
    return Rule(
        rule_id=rule_id,
        kind=kind,
        field=source_field,
        match=tuple(match),
        labels=tuple(labels),
        taxonomy_version=version,
        folded=frozenset(" ".join(m.casefold().split()) for m in match),
        pattern=keyword_pattern(match) if kind == "keyword" else None,
    )


def is_text(value):
    """Return True for a non-empty string."""
    return isinstance(value, str) and bool(value.strip())


def read_rules(path, taxonomy_ids=TAXONOMY_V0_IDS):
    """Return (rules, sha256 of the bytes they were parsed from); see load_rules."""
    data, digest = read_json(path, "rules file")
    rows = data.get("rules") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not rows:
        raise WeakLabelError("the rules file: 'rules' must be a non-empty list")
    known, seen = set(taxonomy_ids), set()
    rules = [check_rule(n, row, known, seen) for n, row in enumerate(rows, start=1)]
    return rules, digest


def load_rules(path, taxonomy_ids=TAXONOMY_V0_IDS):
    """Load and check the rules file.

    It refuses an id not in taxonomy v0, a duplicate rule_id, an unknown kind,
    an unknown field and a malformed row. Each refusal names the rule and makes
    the command exit 2.
    """
    return read_rules(path, taxonomy_ids)[0]


def check_taxonomy(path):
    """Check that the taxonomy file lists exactly the v0 ids; return its sha256."""
    text, digest = read_input(path, "the taxonomy file")
    ids = [m.group(1) for m in map(TAXONOMY_ROW.match, text.splitlines()) if m]
    if sorted(ids) != sorted(TAXONOMY_V0_IDS):
        raise WeakLabelError("the taxonomy file does not list exactly the v0 ids")
    return digest


# ---------------------------------------------------------------- labelling


def field_text(record, source_field):
    """Return a field's text; MatterName falls back to MatterTitle when null."""
    value = record.get(source_field)
    if source_field == "MatterName" and is_null(value):
        value = record.get("MatterTitle")
    return "" if is_null(value) else value


def fires(rule, record):
    """Return True when `rule` fires on `record`."""
    text = field_text(record, rule.field)
    if not text:
        return False
    if rule.kind == "keyword":
        return rule.pattern.search(text.casefold()) is not None
    return " ".join(text.casefold().split()) in rule.folded


def queue_reason(category, keyword):
    """Return the queue reason for the category and keyword label sets."""
    if not category and not keyword:
        return "no_rule"
    if not keyword:
        return "category_only"
    if not category:
        return "keyword_only"
    return "agree" if category & keyword else "conflict"


def label_record(record, rules):
    """Return {id, client, labels, fired, queue_reason} for one record."""
    category, keyword, fired = set(), set(), []
    for rule in rules:
        if fires(rule, record):
            fired.append(rule.rule_id)
            target = category if rule.kind == "source_category" else keyword
            target.update(rule.labels)
    return {
        "id": record["id"],
        "client": record["client"],
        "labels": sorted(category | keyword),
        "fired": sorted(fired),
        "queue_reason": queue_reason(category, keyword),
    }


# -------------------------------------------------------------------- copy


def read_sums(sums):
    """Return ({relative path: sha256}, sha256 of the sums file's bytes)."""
    text, digest = read_input(sums, "the sums file", SumsError)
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
    return listed, digest


def verify_copy(copy, sums):
    """Check every listed file and that every matters file is listed.

    Return ({rel: verified bytes} for each */matters.jsonl, the sums file's sha256).
    Each file is read once; the bytes hashed here are the bytes later parsed.
    """
    copy = Path(copy)
    listed, sums_sha256 = read_sums(sums)
    read = {}
    for rel, digest in sorted(listed.items()):
        path = copy / rel
        try:
            data = path.read_bytes() if path.is_file() else None
        except OSError as err:
            raise SumsError(f"{rel}: cannot read ({type(err).__name__})") from None
        if data is None:
            raise SumsError(f"{rel}: listed in the sums file but missing")
        if hashlib.sha256(data).hexdigest() != digest:
            raise SumsError(f"{rel}: sha256 does not match the sums file")
        read[rel] = data
    verified = {}
    try:
        matters = sorted(copy.glob(f"*/{MATTERS_FILE}"))
    except OSError as err:
        raise WeakLabelError(f"cannot list the copy: {type(err).__name__}") from None
    for path in matters:
        rel = path.relative_to(copy).as_posix()
        if rel not in listed:
            raise SumsError(f"{rel}: not listed in the sums file")
        verified[rel] = read[rel]
    return verified, sums_sha256


def read_rows(data, where):
    """Yield (line number, object) for each non-blank line of verified JSONL bytes."""
    text = decode_text(data, where)
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise WeakLabelError(f"{where} line {number}: not valid JSON") from None
        if not isinstance(row, dict):
            raise WeakLabelError(f"{where} line {number}: not an object")
        yield number, row


def read_records(verified):
    """Return the records of every client, ordered by client, then MatterId.

    A record's id is "<client>-<MatterId>". A missing or non-integer MatterId
    and a duplicate id are refused; the message names the line or the id only.
    Each file is parsed from the bytes verify_copy checked (`verified`); the copy
    is not listed again, so a file removed or added after the check changes nothing.
    """
    if not verified:
        raise WeakLabelError(f"the copy holds no */{MATTERS_FILE}")
    records = []
    for client, rel in sorted((rel.split("/")[0], rel) for rel in verified):
        where = f"{client}/{MATTERS_FILE}"
        rows = {}
        for number, row in read_rows(verified[rel], where):
            matter_id = row.get("MatterId")
            if not isinstance(matter_id, int) or isinstance(matter_id, bool):
                raise WeakLabelError(f"{where} line {number}: MatterId not an int")
            record_id = f"{client}-{matter_id}"
            if matter_id in rows:
                raise WeakLabelError(f"{where}: duplicate id {record_id}")
            rows[matter_id] = {**row, "id": record_id, "client": client}
        records += [rows[key] for key in sorted(rows)]
    return records


# ----------------------------------------------------------------- outputs


def build_header(copy, sums_sha256, rules_sha256, taxonomy_sha256, rows):
    """Return the header: input hashes and counts, no record text."""
    per_label = {label: 0 for label in TAXONOMY_V0_IDS}
    per_reason = {reason: 0 for reason in QUEUE_REASONS}
    per_client = {}
    for row in rows:
        for label in row["labels"]:
            per_label[label] += 1
        per_reason[row["queue_reason"]] += 1
        per_client[row["client"]] = per_client.get(row["client"], 0) + 1
    return {
        "copy_folder": Path(copy).resolve().name,
        "sums_sha256": sums_sha256,
        "rules_sha256": rules_sha256,
        "taxonomy_sha256": taxonomy_sha256,
        "taxonomy_version": TAXONOMY_VERSION,
        "record_count": len(rows),
        "counts_per_label": per_label,
        "counts_per_queue_reason": per_reason,
        "counts_per_client": per_client,
    }


def render_outputs(rows, header):
    """Return {file name: text} for the three outputs."""
    queue = io.StringIO()
    writer = csv.writer(queue, lineterminator="\n")
    writer.writerow(["id", "client", "queue_reason"])
    for row in rows:
        writer.writerow([row["id"], row["client"], row["queue_reason"]])
    header_text = json.dumps(header, indent=2, sort_keys=True) + "\n"
    return {
        "weak_labels.jsonl": "".join(dumps(row) + "\n" for row in rows),
        "review_queue.csv": queue.getvalue(),
        "weak_labels_header.json": header_text,
    }


def write_outputs(out, files):
    """Write the outputs through ml/labelling/_atomic_write.py: all or none.

    A final name that exists, or appears before its link, is refused, never
    overwritten. On any failure the files this call made are removed, and the
    folder too if this call created it. A file system without hard links exits 1.
    If the cleanup cannot remove a file (a scanner may hold it open), the leftover
    file (a ``.<name>.tmp`` or a final) makes the command refuse its next run into
    that folder (the out folder must be empty or absent), and makes a direct call
    to this function raise a WeakLabelError that names FileExistsError but no path:
    delete it by hand.
    """
    data = {name: files[name].encode("utf-8") for name in OUTPUT_FILES}
    try:
        atomic_write.write_all(out, data)
    except atomic_write.LinkUnsupportedError as err:
        raise NoHardLinkError(f"cannot write the outputs: {err}") from None
    except OSError as err:
        raise WeakLabelError(
            f"cannot write the outputs: {type(err).__name__}"
        ) from None


def run(copy, sums, out, rules_path=DEFAULT_RULES, taxonomy_path=DEFAULT_TAXONOMY):
    """Label every record of the copy and write the three outputs to `out`."""
    out = Path(out)
    try:
        in_use = out.exists() and (not out.is_dir() or any(out.iterdir()))
    except OSError as err:
        raise WeakLabelError(
            f"cannot read the out folder: {type(err).__name__}"
        ) from None
    if in_use:
        raise WeakLabelError("the out folder must be empty or absent")
    rules, rules_sha256 = read_rules(rules_path)
    taxonomy_sha256 = check_taxonomy(taxonomy_path)
    verified, sums_sha256 = verify_copy(copy, sums)
    rows = [label_record(r, rules) for r in read_records(verified)]
    header = build_header(copy, sums_sha256, rules_sha256, taxonomy_sha256, rows)
    files = render_outputs(rows, header)
    write_outputs(out, files)
    return header


# --------------------------------------------------------------------- CLI


def make_parser():
    """Return the command-line parser."""
    parser = argparse.ArgumentParser(
        prog="weak_labels", description="Weak topic labels from rules."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="label every record of a copy")
    run_parser.add_argument("--copy", required=True, help="the records copy folder")
    run_parser.add_argument("--sums", required=True, help="the copy's sums file")
    run_parser.add_argument("--out", required=True, help="an empty or new folder")
    run_parser.add_argument("--rules", default=str(DEFAULT_RULES))
    run_parser.add_argument("--taxonomy", default=str(DEFAULT_TAXONOMY))
    return parser


def main(argv=None):
    """Run the command; return its exit code."""
    args = make_parser().parse_args(argv)
    try:
        header = run(args.copy, args.sums, args.out, args.rules, args.taxonomy)
    except WeakLabelError as err:
        print(f"weak_labels: {err}", file=sys.stderr)
        return err.exit_code
    print(json.dumps(header, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
