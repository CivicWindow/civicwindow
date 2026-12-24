"""Check a file of reviewed labels and count its topics, clients and decisions.

Command:
  check --selection selection.csv --labels labels_300.jsonl
        --weak weak_labels.jsonl --taxonomy civic-topics-v1.md
        --join-header join_header.json
        --stale-client NAME [--stale-client NAME ...] --out FILE [--n 300]

The checks:
  1. there are exactly n rows, each with a decision, their ids and clients are
     those of the selection, and no id in either file is one that the join
     header lists as untitled (refused_ids.null_title);
  2. every label is a topic id of taxonomy v1;
  3. every row has label_source "reviewed" and holds each field of ROW_FIELDS
     and no other, so no weak-label field;
  4. the client counts add up to n, and no topic count is above n.
Each decision must also agree with the labels: "confirm" equals the weak labels,
"correct" differs from them, and a row has no label exactly when its decision is
"none_fits", whatever the weak labels say.

A "correct" or "none_fits" row has one reason code from its decision's own list in
REASON_CODES, and a "confirm" row's reason_code is null. The code of a "correct"
row must also fit the change from the weak labels, as CORRECT_CHANGES gives it.

The weak-label file must be the one the join was made from: its sha256 must equal
weak_labels_sha256 in the join header.

Each topic gets two counts: all rows, and the rows without the stale clients. A
topic is covered only when its second count is above 0.

The report holds counts, client names and input hashes. No message or report
holds a record id. The command opens only the five inputs and the report, none of
which holds record text, and makes no network call.

Exit codes: 0 every check passed and the report was written; 1 a check failed;
2 a refused input or report path. No report is written on 1 or 2.

add-topics joins the topics of a later pass to the settled labels and writes one
new file:
  add-topics --labels FILE --weak FILE --first FILE --second FILE
             --decisions FILE --taxonomy civic-topics-v1.md
             --new-topic ID [--new-topic ID ...] --out FILE
--first and --second are the two reviews of that pass, which give new topics
only. As in compare, each row of --second with no labels carries a none_code.
--decisions has a row for each record where they differ, and for each
record with local_services that gets a new topic: final is the new topics that
stand, and removed is [] or ["local_services"]. Where the two reviews agree,
final has to be what they give. A record with a new topic becomes "correct",
with "topic_missed", or with "wrong_and_missed" if one of its weak labels is no
longer among its labels. Every other row is written as it was. The rows are
sorted by client and id. The command prints how many rows there are and how many
changed, and exits as compare does.

Two more commands read the labels of the 300 records and write one new file each:
  compare --labels FILE --second FILE --taxonomy civic-topics-v1.md --out FILE
          [--split split_300.csv]
  publish --labels FILE --split split_300.csv --taxonomy civic-topics-v1.md
          --model NAME [--model NAME ...] --second-reviewer ai-review-data-lead
          [--person-review lead_labels_100.jsonl] --out FILE

compare reads id, client and labels from both files, and none_code from the
second, and from the first in a row that has the key. It writes one row per
record, sorted by client and id, with id, client, first, second (each a sorted
list of topic ids) and same. It prints how
many rows are the same, how many differ, and for each topic how often only one
side gave it. publish writes the five fields id, client, labels, split and
reviewed_by of each record, sorted by client and id. reviewed_by lists the models
in the order given, and for the 30 second-review rows the second reviewer
follows. Neither command writes a decision, a reason code or a title.

With --split, compare takes from the first file only the records that the split
marks for the second review; the second file then holds these 30 and no other.
With or without --split it prints labels_shared, the topics that both sides gave,
added up over the records, and labels_total, the different topics that either side
gave. A record to which neither side gave a topic counts as 1 in both.

With --person-review, publish reads the file that lead-labels of join_items.py
writes, and the 100 held_out rows end with person-review-project-owner, the mark
for a person's review, which names a role. The file holds these 100 records and
no other, and its settled_labels are the labels of the labels file. Without the
option no row has that mark, and the command prints by_person as 0.

Both exit with 2 and write nothing on a refused input: an id that is missing,
extra or repeated, a client that differs between the files, a label that is not a
topic of taxonomy v1, and, for compare, a none_code on a row with labels or none
on a row without. publish also refuses a labels file in which no row has one of
the four topics that v1 adds, or in which no row has one of the other nine, a
split without exactly 100 held_out rows and 30 second_review rows, a
second_review row that is not held_out, a second reviewer other than
ai-review-data-lead, a repeated name, a call without a model, and a --model
name that holds anything but letters, digits, dots and hyphens. The out path
must be a new file. A file system without hard links exits 1. No message holds a
record's id; a fault in a row names its file and line.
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

TAXONOMY_VERSION = "v1"
TAXONOMY_VERSION_ROW = re.compile(r"^\| Version \| (\S+) \|")
TAXONOMY_ROW = re.compile(r"^\| `([a-z_]+)` \|")
LABEL_SOURCE = "reviewed"
DECISIONS = ("confirm", "correct", "none_fits")
# Each "correct" code: (a weak label was removed, a topic was added).
CORRECT_CHANGES = {
    "weak_label_wrong": (True, False),
    "topic_missed": (False, True),
    "wrong_and_missed": (True, True),
}
REASON_CODES = {
    "confirm": (None,),
    "correct": tuple(CORRECT_CHANGES),
    "none_fits": ("no_v0_topic", "title_unclear"),
}
ROW_FIELDS = ("id", "client", "labels", "label_source", "decision", "reason_code")
# The topics that v1 adds. A labels file of the first pass has none of them.
NEW_TOPICS = {"government_elections", "courts_justice", "health", "business_work"}
# publish writes a --model name as it is typed. This form keeps out an e-mail
# address, and a name with a blank in it.
MODEL_NAME = re.compile(r"[A-Za-z0-9.-]+")


class InputError(Exception):
    """An input that cannot be used, or a report that cannot be written."""


# ------------------------------------------------------------------ inputs


def read_input(path, name):
    """Return (text, sha256) from one read: parse and hash the same bytes."""
    try:
        data = Path(path).read_bytes()
    except OSError as err:
        raise InputError(f"cannot read {name}: {type(err).__name__}") from None
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InputError(f"{name} is not UTF-8") from None
    return text, hashlib.sha256(data).hexdigest()


def is_text(value):
    """Return True for a string that is not blank."""
    return isinstance(value, str) and bool(value.strip())


def is_label_list(value):
    """Return True for a list of strings with no repeat; it may be empty."""
    return (
        isinstance(value, list)
        and all(map(is_text, value))
        and len(set(value)) == len(value)
    )


def unique_keys(pairs):
    """Return a dict of a JSON object's pairs; refuse a repeated key."""
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("a repeated key")
    return row


def read_jsonl(path, name):
    """Return ([(line number, object)], sha256) of a JSONL file."""
    text, digest = read_input(path, name)
    rows = []
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line, object_pairs_hook=unique_keys)
        except ValueError:
            raise InputError(f"{name} line {number}: not valid JSON") from None
        if not isinstance(row, dict):
            raise InputError(f"{name} line {number}: not an object")
        rows.append((number, row))
    return rows, digest


def read_selection(path):
    """Return ({id: (line number, client)}, sha256) of the selection."""
    text, digest = read_input(path, "the selection")
    reader = csv.reader(io.StringIO(text, newline=""))
    selected = {}
    try:
        if next(reader, None) != ["client", "id"]:
            raise InputError("the selection: the columns must be client,id")
        for row in reader:
            where = f"the selection line {reader.line_num}"
            if len(row) != 2 or not all(map(is_text, row)):
                raise InputError(f"{where}: needs a client and an id")
            client, record_id = row
            if record_id in selected:
                raise InputError(f"{where}: a repeated id")
            selected[record_id] = (reader.line_num, client)
    except csv.Error:
        raise InputError(
            f"the selection line {reader.line_num}: not valid CSV"
        ) from None
    return selected, digest


def read_taxonomy(path):
    """Return (topic ids in file order, sha256) of the taxonomy v1 file."""
    text, digest = read_input(path, "the taxonomy")
    lines = text.splitlines()
    versions = [m.group(1) for m in map(TAXONOMY_VERSION_ROW.match, lines) if m]
    if versions != [TAXONOMY_VERSION]:
        raise InputError(f"the taxonomy is not version {TAXONOMY_VERSION}")
    topics = [m.group(1) for m in map(TAXONOMY_ROW.match, lines) if m]
    if not topics or len(set(topics)) != len(topics):
        raise InputError("the taxonomy needs a topic table with no repeated id")
    return topics, digest


def read_weak(path, selected, topics, name="the selection"):
    """Return ({id: set of weak labels}, sha256) for the selected ids.

    The file may hold other records too. Every selected id must be in it, with
    the same client. `name` is the file that a message blames for them.
    """
    rows, digest = read_jsonl(path, "the weak labels")
    weak = {}
    for number, row in rows:
        where = f"the weak labels line {number}"
        record_id, labels = row.get("id"), row.get("labels")
        if not is_text(record_id) or not is_label_list(labels):
            raise InputError(f"{where}: needs an id and a list of labels")
        if record_id in weak:
            raise InputError(f"{where}: a repeated id")
        if not set(labels) <= set(topics):
            raise InputError(f"{where}: a label outside the taxonomy")
        if record_id in selected and row.get("client") != selected[record_id][1]:
            raise InputError(f"{where}: the client differs from {name}")
        weak[record_id] = set(labels)
    for record_id, (number, _) in selected.items():
        if record_id not in weak:
            raise InputError(f"{name} line {number}: no weak-label row")
    return {record_id: weak[record_id] for record_id in selected}, digest


def read_join_header(path):
    """Return (untitled record ids, weak-label sha256, the header's sha256)."""
    text, digest = read_input(path, "the join header")
    try:
        header = json.loads(text, object_pairs_hook=unique_keys)
    except ValueError:
        raise InputError("the join header: not valid JSON") from None
    refused = header.get("refused_ids") if isinstance(header, dict) else None
    ids = refused.get("null_title") if isinstance(refused, dict) else None
    if not is_label_list(ids):
        raise InputError("the join header: refused_ids.null_title is not a list of ids")
    if not is_text(header.get("weak_labels_sha256")):
        raise InputError("the join header: no weak_labels_sha256")
    return set(ids), header["weak_labels_sha256"], digest


# ------------------------------------------------------------------ checks


def decision_problems(row, weak_labels):
    """Return what is wrong between a row's decision, labels and reason code."""
    labels, decision = set(row["labels"]), row["decision"]
    changed = labels != weak_labels
    problems = []
    if decision == "confirm" and changed:
        problems.append("'confirm', but the labels differ from the weak labels")
    if decision == "correct" and not changed:
        problems.append("'correct', but the labels equal the weak labels")
    if decision == "none_fits" and labels:
        problems.append("'none_fits', but the row has a label")
    if decision != "none_fits" and not labels:
        problems.append(f"'{decision}', but the row has no label")
    code = row.get("reason_code")
    change = (bool(weak_labels - labels), bool(labels - weak_labels))
    if code not in REASON_CODES[decision]:
        problems.append(f"'{decision}', but reason_code is not one it may have")
    elif decision == "correct" and CORRECT_CHANGES[code] != change:
        problems.append("reason_code does not fit the change from the weak labels")
    return problems


def row_problems(row, selected, weak, topics):
    """Return what is wrong with one labels row; no message holds a value."""
    problems = [f"no {field} field" for field in ROW_FIELDS if field not in row]
    record_id = row.get("id")
    known = is_text(record_id) and record_id in selected
    if not known:
        problems.append("the id is not in the selection")
    elif row.get("client") != selected[record_id][1]:
        problems.append("the client differs from the selection")
    if set(row) - set(ROW_FIELDS):
        problems.append("a field that a reviewed row may not hold")
    if row.get("label_source") != LABEL_SOURCE:
        problems.append(f"label_source is not '{LABEL_SOURCE}'")
    decided = row.get("decision") in DECISIONS
    if not decided:
        problems.append(f"the decision is not one of {', '.join(DECISIONS)}")
    if not is_label_list(row.get("labels")):
        problems.append("labels is not a list of topic ids with no repeat")
    elif not set(row["labels"]) <= set(topics):
        problems.append("a label outside the taxonomy")
    elif known and decided:
        problems += decision_problems(row, weak[record_id])
    return problems


def check_rows(rows, selected, weak, topics, untitled, n):
    """Return every problem found by checks 1 to 3, as a list of messages."""
    problems = []
    if len(selected) != n:
        problems.append(f"the selection has {len(selected)} rows, expected {n}")
    if len(rows) != n:
        problems.append(f"the labels have {len(rows)} rows, expected {n}")
    seen = set()
    for number, row in rows:
        found = row_problems(row, selected, weak, topics)
        record_id = row.get("id")
        if is_text(record_id):
            if record_id in seen:
                found.append("a repeated id")
            if record_id in untitled:
                found.append("an untitled record")
            seen.add(record_id)
        problems += [f"the labels line {number}: {problem}" for problem in found]
    for record_id, (number, _) in selected.items():
        if record_id in untitled:
            problems.append(f"the selection line {number}: an untitled record")
        if record_id not in seen:
            problems.append(f"the selection line {number}: no labels row")
    return problems


# ------------------------------------------------------------------ counts


def count_rows(rows, weak, topics, stale_clients):
    """Return the report's counts for rows that passed checks 1 to 3."""
    stale = set(stale_clients)
    per_topic = {
        topic: {"all": 0, "without_stale_clients": 0, "covered": False}
        for topic in topics
    }
    per_client = {}
    per_decision = dict.fromkeys(DECISIONS, 0)
    agree = fresh = unlabelled = 0
    for _, row in rows:
        client, labels = row["client"], row["labels"]
        is_fresh = client not in stale
        fresh += is_fresh
        per_client[client] = per_client.get(client, 0) + 1
        per_decision[row["decision"]] += 1
        agree += set(labels) == weak[row["id"]]
        unlabelled += not labels
        for label in labels:
            per_topic[label]["all"] += 1
            per_topic[label]["without_stale_clients"] += is_fresh
    for counts in per_topic.values():
        counts["covered"] = counts["without_stale_clients"] > 0
    return {
        "rows": len(rows),
        "rows_without_stale_clients": fresh,
        "rows_without_labels": unlabelled,
        "stale_clients": sorted(stale),
        "topics": per_topic,
        "topics_not_covered": [t for t in topics if not per_topic[t]["covered"]],
        "clients": per_client,
        "decisions": per_decision,
        "agreement_with_weak_labels": {
            "rows": agree,
            "rate": round(agree / len(rows), 4),
        },
    }


def check_counts(counts, n):
    """Return every problem found by check 4, as a list of messages."""
    problems = []
    total = sum(counts["clients"].values())
    if total != n:
        problems.append(f"the client counts add up to {total}, expected {n}")
    for topic, topic_counts in counts["topics"].items():
        if topic_counts["all"] > n:
            problems.append(f"the count of topic {topic} is above {n}")
    return problems


def check(selection, labels, weak_labels, taxonomy, join_header, stale_clients, n=300):
    """Run the four checks; return (report, problems), one of them empty."""
    selected, selection_sha256 = read_selection(selection)
    clients = {client for _, client in selected.values()}
    if not stale_clients or not set(stale_clients) <= clients:
        raise InputError("a stale client is not a client of the selection")
    topics, taxonomy_sha256 = read_taxonomy(taxonomy)
    weak, weak_sha256 = read_weak(weak_labels, selected, topics)
    untitled, joined_weak_sha256, join_sha256 = read_join_header(join_header)
    if weak_sha256 != joined_weak_sha256:
        raise InputError("the weak labels are not the file that the join header names")
    rows, labels_sha256 = read_jsonl(labels, "the labels")
    problems = check_rows(rows, selected, weak, topics, untitled, n)
    if problems:
        return {}, problems
    counts = count_rows(rows, weak, topics, stale_clients)
    problems = check_counts(counts, n)
    if problems:
        return {}, problems
    inputs = {
        "selection_sha256": selection_sha256,
        "labels_sha256": labels_sha256,
        "weak_labels_sha256": weak_sha256,
        "taxonomy_sha256": taxonomy_sha256,
        "join_header_sha256": join_sha256,
    }
    return {"inputs": inputs, "taxonomy_version": TAXONOMY_VERSION, **counts}, []


# ------------------------------------------------------- compare and publish

NONE_CODES = REASON_CODES["none_fits"]
SECOND_REVIEWER = "ai-review-data-lead"
# The mark for a person's review of the held_out records: a role, not a name.
PERSON = "person-review-project-owner"
HELD_OUT = "held_out"
SPLIT_SIDES = (HELD_OUT, "train")
SPLIT_COLUMNS = ["client", "id", "split", "second_review"]
HELD_OUT_COUNT = 100
SECOND_REVIEW_COUNT = 30


class NoHardLinkError(InputError):
    """The out folder's file system cannot make hard links. The command exits 1."""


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


def write_new_file(path, data):
    """Write `data` to a new file at `path`: all or none, never over a file.

    The write goes through ml/labelling/_atomic_write.py, which refuses a name that
    exists and leaves nothing behind after a failure. The folder is made if it is
    absent. A file system without hard links raises NoHardLinkError.
    """
    atomic_write = _load_atomic_write()
    out = Path(path)
    try:
        atomic_write.write_all(out.parent, {out.name: data})
    except atomic_write.LinkUnsupportedError as err:
        raise NoHardLinkError(f"cannot write the output: {err}") from None
    except (OSError, ValueError) as err:
        raise InputError(f"cannot write the output: {type(err).__name__}") from None


def json_line(row):
    """Return one JSON line: keys in the order given, compact, ASCII only."""
    text = json.dumps(row, separators=(",", ":"), ensure_ascii=True)
    return text + "\n"


def read_label_rows(path, name, topics, second=False):
    """Return ({id: (line number, client, set of labels)}, sha256) of one file.

    Only id, client and labels are read, and none_code too when `second` is set or
    the row has that key. A message names the file and the line, never an id.
    """
    rows, digest = read_jsonl(path, name)
    found = {}
    for number, row in rows:
        where = f"{name} line {number}"
        record_id, client, labels = row.get("id"), row.get("client"), row.get("labels")
        if not is_text(record_id) or not is_text(client) or not is_label_list(labels):
            raise InputError(f"{where}: needs an id, a client and a list of labels")
        if record_id in found:
            raise InputError(f"{where}: a repeated id")
        if not set(labels) <= set(topics):
            raise InputError(f"{where}: a label outside the taxonomy")
        if second or "none_code" in row:
            code = row.get("none_code")
            if labels and code is not None:
                raise InputError(f"{where}: a none_code on a row with labels")
            if not labels and code not in NONE_CODES:
                raise InputError(f"{where}: no none_code on a row without labels")
        found[record_id] = (number, client, set(labels))
    return found, digest


def same_ids(first, second, names):
    """Refuse two files whose ids or clients differ; `names` gives their names.

    Each file maps an id to a tuple that starts with its line number and client.
    The first fault found is the one given, and the message names a file and a
    line, never an id.
    """
    left, right = names
    for record_id, row in first.items():
        number, client = row[:2]
        if record_id not in second:
            raise InputError(f"{left} line {number}: the id is not in {right}")
        if second[record_id][1] != client:
            raise InputError(f"{left} line {number}: the client differs from {right}")
    for record_id, row in second.items():
        if record_id not in first:
            raise InputError(f"{right} line {row[0]}: the id is not in {left}")


def compare(labels, second, taxonomy, out, split=None):
    """Compare two labels files, write the comparison and return the counts.

    With `split`, only the records of the second review are taken from `labels`.
    """
    topics, taxonomy_sha256 = read_taxonomy(taxonomy)
    first, first_sha256 = read_label_rows(labels, "the labels", topics)
    other, second_sha256 = read_label_rows(second, "the second labels", topics, True)
    if not first:
        raise InputError("the labels hold no row")
    inputs = {
        "labels_sha256": first_sha256,
        "second_labels_sha256": second_sha256,
        "taxonomy_sha256": taxonomy_sha256,
    }
    if split is not None:
        first, inputs["split_sha256"] = second_review_only(first, split)
    same_ids(first, other, ("the labels", "the second labels"))
    only = {topic: {"first": 0, "second": 0} for topic in topics}
    lines, differ, shared, total = [], 0, 0, 0
    for record_id in sorted(first, key=lambda key: (first[key][1], key)):
        _, client, mine = first[record_id]
        theirs = other[record_id][2]
        row = {
            "id": record_id,
            "client": client,
            "first": sorted(mine),
            "second": sorted(theirs),
            "same": mine == theirs,
        }
        lines.append(json_line(row))
        differ += mine != theirs
        shared += len(mine & theirs) if mine | theirs else 1
        total += len(mine | theirs) or 1
        for topic in mine - theirs:
            only[topic]["first"] += 1
        for topic in theirs - mine:
            only[topic]["second"] += 1
    data = "".join(lines).encode("utf-8")
    write_new_file(out, data)
    return {
        "rows": len(lines),
        "same": len(lines) - differ,
        "different": differ,
        "labels_shared": shared,
        "labels_total": total,
        "only_one_side": only,
        "inputs": inputs,
        "comparison_sha256": hashlib.sha256(data).hexdigest(),
    }


def read_split(path):
    """Return ({id: (line number, client, side, second review)}, sha256).

    The side is "held_out" or "train"; the second review is True or False.
    """
    text, digest = read_input(path, "the split")
    reader = csv.reader(io.StringIO(text, newline=""))
    sides = {}
    try:
        if next(reader, None) != SPLIT_COLUMNS:
            columns = ",".join(SPLIT_COLUMNS)
            raise InputError(f"the split: the columns must be {columns}")
        for row in reader:
            where = f"the split line {reader.line_num}"
            if len(row) != len(SPLIT_COLUMNS) or not all(map(is_text, row)):
                raise InputError(f"{where}: needs {len(SPLIT_COLUMNS)} values")
            client, record_id, side, review = row
            if side not in SPLIT_SIDES or review not in ("yes", "no"):
                raise InputError(f"{where}: a bad split or second_review value")
            if record_id in sides:
                raise InputError(f"{where}: a repeated id")
            sides[record_id] = (reader.line_num, client, side, review == "yes")
    except csv.Error:
        raise InputError(f"the split line {reader.line_num}: not valid CSV") from None
    return sides, digest


def check_split(sides):
    """Refuse a split without 100 held_out rows and 30 second_review rows."""
    held = sum(1 for _, _, side, _ in sides.values() if side == HELD_OUT)
    asked = [row for row in sides.values() if row[3]]
    if held != HELD_OUT_COUNT:
        raise InputError(f"the split has {held} held_out rows, not {HELD_OUT_COUNT}")
    if len(asked) != SECOND_REVIEW_COUNT:
        message = f"the split has {len(asked)} second_review rows"
        raise InputError(f"{message}, not {SECOND_REVIEW_COUNT}")
    for number, _, side, _ in asked:
        if side != HELD_OUT:
            where = f"the split line {number}"
            raise InputError(f"{where}: a second_review row that is not held_out")


def second_review_only(rows, split):
    """Return (the rows of the split's second-review records, the split's sha256).

    The split has to hold the same records as the labels file, as for publish.
    """
    sides, split_sha256 = read_split(split)
    check_split(sides)
    same_ids(rows, sides, ("the labels", "the split"))
    return {key: row for key, row in rows.items() if sides[key][3]}, split_sha256


def check_reviewers(models, second_reviewer):
    """Refuse no model, a wrong second reviewer, a repeat or a badly formed model."""
    if not models:
        raise InputError("publish needs at least one --model")
    if second_reviewer != SECOND_REVIEWER:
        raise InputError(f"--second-reviewer must be {SECOND_REVIEWER}")
    names = [*models, second_reviewer, PERSON]
    if not all(map(is_text, names)):
        raise InputError("a model name is blank")
    if len(set(names)) != len(names):
        raise InputError("a model or second reviewer name is repeated")
    if not all(map(MODEL_NAME.fullmatch, models)):
        message = "a --model name may hold only letters, digits, dots and hyphens"
        raise InputError(message)


def read_person_review(path, marks, sides):
    """Return the sha256 of the person's review; refuse one that does not fit.

    The file is the one that lead-labels of join_items.py writes, with one row for
    each held_out record. Its settled_labels have to be the labels of `marks`.
    """
    name = "the person's review"
    rows, digest = read_jsonl(path, name)
    found = set()
    for number, row in rows:
        where = f"{name} line {number}"
        record_id, client = row.get("id"), row.get("client")
        blind, settled = row.get("blind_labels"), row.get("settled_labels")
        lists = is_label_list(blind) and is_label_list(settled)
        if not is_text(record_id) or not is_text(client) or not lists:
            raise InputError(f"{where}: needs an id, a client and two lists of labels")
        if record_id in found:
            raise InputError(f"{where}: a repeated id")
        if record_id not in sides or sides[record_id][2] != HELD_OUT:
            raise InputError(f"{where}: the record is not held out")
        if client != sides[record_id][1]:
            raise InputError(f"{where}: the client differs from the split")
        if set(settled) != marks[record_id][2]:
            raise InputError(f"{where}: settled_labels differ from the labels file")
        found.add(record_id)
    if len(found) != HELD_OUT_COUNT:
        message = f"{name} has {len(found)} records"
        raise InputError(f"{message}, not {HELD_OUT_COUNT}")
    return digest


def publish(labels, split, taxonomy, models, second_reviewer, out, person_review=None):
    """Write the published labels file and return the counts.

    `person_review` is the file of lead-labels, or None while no person has
    reviewed the held_out records.
    """
    check_reviewers(models, second_reviewer)
    topics, taxonomy_sha256 = read_taxonomy(taxonomy)
    marks, labels_sha256 = read_label_rows(labels, "the labels", topics)
    sides, split_sha256 = read_split(split)
    check_split(sides)
    same_ids(marks, sides, ("the labels", "the split"))
    if not any(given & NEW_TOPICS for _, _, given in marks.values()):
        raise InputError("the labels: no row has a topic that v1 adds")
    if not any(given - NEW_TOPICS for _, _, given in marks.values()):
        raise InputError("the labels: no row has one of the nine topics")
    inputs = {
        "labels_sha256": labels_sha256,
        "split_sha256": split_sha256,
        "taxonomy_sha256": taxonomy_sha256,
    }
    if person_review is not None:
        digest = read_person_review(person_review, marks, sides)
        inputs["person_review_sha256"] = digest
    per_topic = dict.fromkeys(topics, 0)
    lines = []
    for record_id in sorted(marks, key=lambda key: (marks[key][1], key)):
        _, client, label_set = marks[record_id]
        _, _, side, asked = sides[record_id]
        reviewers = [*models, second_reviewer] if asked else list(models)
        if person_review is not None and side == HELD_OUT:
            reviewers.append(PERSON)
        row = {
            "id": record_id,
            "client": client,
            "labels": sorted(label_set),
            "split": side,
            "reviewed_by": reviewers,
        }
        lines.append(json_line(row))
        for topic in label_set:
            per_topic[topic] += 1
    data = "".join(lines).encode("utf-8")
    write_new_file(out, data)
    held = sum(1 for _, _, side, _ in sides.values() if side == HELD_OUT)
    return {
        "rows": len(lines),
        "held_out": held,
        "train": len(lines) - held,
        "second_review": SECOND_REVIEW_COUNT,
        "by_person": 0 if person_review is None else held,
        "models": list(models),
        "second_reviewer": second_reviewer,
        "topics": per_topic,
        "inputs": inputs,
        "published_sha256": hashlib.sha256(data).hexdigest(),
    }


# -------------------------------------------------------------------- add-topics


# The one topic that a new topic may take away from a record.
SECOND_LOOK = "local_services"


def read_reviewed(path, topics):
    """Return ({id: (line number, client, row)}, sha256) of the settled labels."""
    rows, digest = read_jsonl(path, "the labels")
    found = {}
    for number, row in rows:
        where = f"the labels line {number}"
        if set(row) != set(ROW_FIELDS):
            raise InputError(f"{where}: needs the fields of a reviewed row, no other")
        record_id, client, labels = row["id"], row["client"], row["labels"]
        if not is_text(record_id) or not is_text(client) or not is_label_list(labels):
            raise InputError(f"{where}: needs an id, a client and a list of labels")
        if record_id in found:
            raise InputError(f"{where}: a repeated id")
        if not set(labels) <= set(topics):
            raise InputError(f"{where}: a label outside the taxonomy")
        found[record_id] = (number, client, row)
    return found, digest


def read_decisions(path, records):
    """Return ({id: (line number, final, removed)}, sha256) of the working file.

    `final` and `removed` are sets. Every row must name a record of `records`,
    with its client. Other keys of a row are not read.
    """
    rows, digest = read_jsonl(path, "the decisions")
    found = {}
    for number, row in rows:
        where = f"the decisions line {number}"
        record_id, final = row.get("id"), row.get("final")
        removed = row.get("removed")
        lists = is_label_list(final) and is_label_list(removed)
        if not is_text(record_id) or not lists:
            raise InputError(f"{where}: needs an id and the lists final and removed")
        if record_id in found:
            raise InputError(f"{where}: a repeated id")
        if record_id not in records:
            raise InputError(f"{where}: the id is not in the labels")
        if row.get("client") != records[record_id][1]:
            raise InputError(f"{where}: the client differs from the labels")
        found[record_id] = (number, set(final), set(removed))
    return found, digest


def standing_topics(number, before, first, second, decision, added):
    """Return (the new topics that stand, the topics removed) for one record.

    `number` is the record's line in the labels and `before` its labels there.
    `first` and `second` are what the two reviews gave, `decision` is its row of
    the working file or None, and `added` holds the new topics.
    """
    second_look = SECOND_LOOK in before and bool(first)
    if decision is None:
        where = f"the labels line {number}"
        if first != second:
            raise InputError(f"{where}: the two reviews differ, with no decision row")
        if second_look:
            raise InputError(f"{where}: no decision row for its {SECOND_LOOK}")
        return first, set()
    line, final, removed = decision
    where = f"the decisions line {line}"
    if first == second and not second_look:
        raise InputError(f"{where}: the record needs no decision")
    if first == second and final != first:
        raise InputError(f"{where}: final is not what both reviews give")
    if not final <= added:
        raise InputError(f"{where}: a label that is not a new topic")
    if not removed <= {SECOND_LOOK}:
        raise InputError(f"{where}: removed may name {SECOND_LOOK} only")
    if not removed <= before:
        raise InputError(f"{where}: removed names a topic the record does not have")
    if removed and not final:
        raise InputError(f"{where}: removed on a record that gets no new topic")
    return final, removed


def add_topics(
    labels, weak_labels, first, second, decisions, taxonomy, new_topics, out
):
    """Write the settled labels with the new topics joined; return the counts."""
    topics, taxonomy_sha256 = read_taxonomy(taxonomy)
    added = set(new_topics)
    if len(added) != len(new_topics) or not added <= set(topics):
        raise InputError("a --new-topic is repeated or not in the taxonomy")
    records, labels_sha256 = read_reviewed(labels, topics)
    if not records:
        raise InputError("the labels hold no row")
    clients = {key: (number, client) for key, (number, client, _) in records.items()}
    weak, weak_sha256 = read_weak(weak_labels, clients, topics, "the labels")
    mine, first_sha256 = read_label_rows(first, "the first labels", topics)
    theirs, second_sha256 = read_label_rows(second, "the second labels", topics, True)
    for name, found in (("the first labels", mine), ("the second labels", theirs)):
        same_ids(records, found, ("the labels", name))
        for number, _, given in found.values():
            if not given <= added:
                where = f"{name} line {number}"
                raise InputError(f"{where}: a label that is not a new topic")
    for number, _, row in records.values():
        if added & set(row["labels"]):
            raise InputError(f"the labels line {number}: a new topic is there already")
    settled, decisions_sha256 = read_decisions(decisions, records)
    lines, changed = [], 0
    for record_id in sorted(records, key=lambda key: (records[key][1], key)):
        number, _, row = records[record_id]
        before = set(row["labels"])
        final, removed = standing_topics(
            number,
            before,
            mine[record_id][2],
            theirs[record_id][2],
            settled.get(record_id),
            added,
        )
        if final:
            after = (before - removed) | final
            code = "topic_missed" if weak[record_id] <= after else "wrong_and_missed"
            row = dict(
                row,
                labels=[topic for topic in topics if topic in after],
                decision="correct",
                reason_code=code,
            )
            changed += 1
        lines.append(json_line({field: row[field] for field in ROW_FIELDS}))
    data = "".join(lines).encode("utf-8")
    write_new_file(out, data)
    return {
        "rows": len(lines),
        "changed": changed,
        "inputs": {
            "labels_sha256": labels_sha256,
            "weak_labels_sha256": weak_sha256,
            "first_labels_sha256": first_sha256,
            "second_labels_sha256": second_sha256,
            "decisions_sha256": decisions_sha256,
            "taxonomy_sha256": taxonomy_sha256,
        },
        "joined_sha256": hashlib.sha256(data).hexdigest(),
    }


# --------------------------------------------------------------------- CLI


def write_report(path, text):
    """Write the report to a new file; refuse a path that exists."""
    try:
        with open(path, "xb") as handle:
            handle.write(text.encode("utf-8"))
    except OSError as err:
        raise InputError(f"cannot write the report: {type(err).__name__}") from None


def make_parser():
    """Return the command-line parser."""
    parser = argparse.ArgumentParser(
        prog="check_labels", description="Check and count reviewed labels."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check_parser = commands.add_parser("check", help="check one labels file")
    check_parser.add_argument("--selection", required=True, help="selection.csv")
    check_parser.add_argument("--labels", required=True, help="the reviewed labels")
    check_parser.add_argument("--weak", required=True, help="weak_labels.jsonl")
    check_parser.add_argument("--taxonomy", required=True, help="the v1 file")
    check_parser.add_argument("--join-header", required=True, help="join_header.json")
    check_parser.add_argument(
        "--stale-client",
        required=True,
        action="append",
        help="a client left out of each topic's second count; repeat for more",
    )
    check_parser.add_argument("--out", required=True, help="a new report file")
    check_parser.add_argument("--n", type=int, default=300, help="the row count")
    compare_parser = commands.add_parser("compare", help="compare two labels files")
    compare_parser.add_argument("--labels", required=True, help="the first file")
    compare_parser.add_argument("--second", required=True, help="the second file")
    compare_parser.add_argument("--taxonomy", required=True, help="the v1 file")
    compare_parser.add_argument("--out", required=True, help="a new comparison file")
    compare_parser.add_argument(
        "--split", help="split_300.csv: take only its second-review records"
    )
    publish_parser = commands.add_parser("publish", help="write the published labels")
    publish_parser.add_argument("--labels", required=True, help="the reviewed labels")
    publish_parser.add_argument("--split", required=True, help="split_300.csv")
    publish_parser.add_argument("--taxonomy", required=True, help="the v1 file")
    publish_parser.add_argument(
        "--model",
        required=True,
        action="append",
        help="a model that labelled every row; repeat for each model, in order",
    )
    publish_parser.add_argument(
        "--second-reviewer", required=True, help="who reviewed the second-review rows"
    )
    publish_parser.add_argument(
        "--person-review", help="lead_labels_100.jsonl, once a person has reviewed"
    )
    publish_parser.add_argument("--out", required=True, help="a new labels file")
    join_parser = commands.add_parser("add-topics", help="add a later pass's topics")
    join_parser.add_argument("--labels", required=True, help="the settled labels")
    join_parser.add_argument("--weak", required=True, help="weak_labels.jsonl")
    join_parser.add_argument("--first", required=True, help="one review of the pass")
    join_parser.add_argument("--second", required=True, help="the other review")
    join_parser.add_argument("--decisions", required=True, help="the working file")
    join_parser.add_argument("--taxonomy", required=True, help="the v1 file")
    join_parser.add_argument(
        "--new-topic",
        required=True,
        action="append",
        help="a topic that this pass adds; repeat for each",
    )
    join_parser.add_argument("--out", required=True, help="a new labels file")
    return parser


def run_command(args):
    """Run compare, publish or add-topics; return its exit code.

    0: the file was written. 1: a file system without hard links. 2: a refused
    input or out path. Nothing is written on 1 or 2.
    """
    try:
        if args.command == "compare":
            summary = compare(
                args.labels, args.second, args.taxonomy, args.out, args.split
            )
        elif args.command == "add-topics":
            summary = add_topics(
                args.labels,
                args.weak,
                args.first,
                args.second,
                args.decisions,
                args.taxonomy,
                args.new_topic,
                args.out,
            )
        else:
            summary = publish(
                args.labels,
                args.split,
                args.taxonomy,
                args.model,
                args.second_reviewer,
                args.out,
                args.person_review,
            )
    except NoHardLinkError as err:
        print(f"check_labels: {err}", file=sys.stderr)
        return 1
    except InputError as err:
        print(f"check_labels: {err}", file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


def main(argv=None):
    """Run the command; return its exit code."""
    args = make_parser().parse_args(argv)
    if args.command in ("compare", "publish", "add-topics"):
        return run_command(args)
    try:
        report, problems = check(
            args.selection,
            args.labels,
            args.weak,
            args.taxonomy,
            args.join_header,
            args.stale_client,
            args.n,
        )
        if problems:
            for problem in problems:
                print(f"check_labels: {problem}", file=sys.stderr)
            return 1
        text = json.dumps(report, indent=2, sort_keys=True) + "\n"
        write_report(args.out, text)
    except InputError as err:
        print(f"check_labels: {err}", file=sys.stderr)
        return 2
    print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
