"""Join weak labels to the corpus into label_batch.py's items file.

weak_labels.jsonl holds no text, and label_batch.py's items reader needs
`id`, `text` and `source` (check_item_row, :271-289). This step joins the weak
labels to corpus.jsonl on `id` and writes that items file. label_batch.py
is not edited.

Command:
  join --weak weak_labels.jsonl --corpus corpus.jsonl --out DIR [--class-by-queue]

Each item is {"id", "text": the corpus title, "source": the client}, plus
"class": the queue reason when --class-by-queue is given (on every item, so the
reader's all-or-none class rule holds). Items are sorted by id, as load_items
sorts them.

A weak-label id that cannot become an item is a counted refusal, not a stop:
  missing_in_corpus  the id is not in corpus.jsonl
  null_title         the corpus record has no title, and `text` must be non-empty
The header also counts corpus ids with no weak label (missing_in_weak).

Stops (exit 2, nothing written): a duplicate id in either file; a client that
differs between the two files for one id; a bad line; an unknown queue_reason
under --class-by-queue; no item to write; an out folder that is not empty, that
cannot be read, or that is not under the project's handoff/local/ (the items hold
text; find_local_root says which folder that is); an output name that exists
before its write; a failed write. An out folder whose file system cannot make
hard links exits 1, also with nothing written.

Outputs:
  items.jsonl       the reader's items, with text; it stays under handoff/local/
  join_header.json  input and code sha256s, counts, refused ids; no text

A second command draws the held-out split of the 300 labelled records:
  split --corpus corpus.jsonl --out DIR
It reads only corpus.jsonl and writes split_300.csv, split_header.json and
second_review_sheet.csv into DIR. The sheet holds 30 titles, so DIR is under
handoff/local/ as for join. The draw is in held_out_split.py, which this file
loads only for this command. The exit codes are join's: 2 for a refused input
or a draw that cannot reach 100 held-out records, 1 for a file system without
hard links; nothing is written in either case.

Two more commands serve the lead's blind review of the 100 held-out records:
  rest-sheet --corpus corpus.jsonl --split split_300.csv --out DIR
  lead-labels --split split_300.csv --labels labels_300.jsonl
        --taxonomy civic-topics-v0.md --first FILE --first-time UTC
        --second FILE --second-time UTC --settled FILE --out DIR
rest-sheet writes the sheet of the 70 records that split's sheet does not ask for.
lead-labels writes one file with the answers to all 100 and the settled labels.
README_lead_review.md describes both, and lead_review.py holds their code. The
exit codes and the rule for DIR are those of split.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

OUTPUT_FILES = ("items.jsonl", "join_header.json")
REFUSAL_REASONS = ("missing_in_corpus", "null_title")
WEAK_FIELDS = ("id", "client", "labels", "queue_reason")
CORPUS_FIELDS = ("id", "client", "title")
# The reasons weak_labels.py writes (its QUEUE_REASONS), repeated here so that this
# file does not load weak_labels.py. A test pins the two equal.
QUEUE_REASONS = ("no_rule", "category_only", "keyword_only", "agree", "conflict")


class JoinError(Exception):
    """A refused input. The command exits with `exit_code`."""

    exit_code = 2


class NoHardLinkError(JoinError):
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


def find_local_root(repo):
    """Return the project's handoff/local/: in `repo`, or the nearest one above it.

    The clone may sit inside a project folder that holds handoff/local/, so the
    folders above `repo` are searched too. If none has one, the path in `repo` is
    returned. A handoff/local/ anywhere else is never the project's.
    """
    for folder in (repo, *repo.parents):
        root = folder / "handoff" / "local"
        if root.is_dir():
            return root
    return repo / "handoff" / "local"


# This file is ml/labelling/join_items.py, so the repo root is two folders up.
LOCAL_ROOT = find_local_root(Path(__file__).resolve().parents[2])


def sha256_file(path):
    """Return the sha256 of a file's bytes."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dumps(obj):
    """Return one JSON line: sorted keys, no spaces, ASCII only."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def is_id(value):
    """Return True for a non-empty string id with no line break."""
    return (
        isinstance(value, str)
        and bool(value)
        and not any(mark in value for mark in "\r\n")
    )


def read_rows(path, what, fields):
    """Return ({id: row}, sha256) from one read; refuse a bad line or duplicate id.

    The rows are parsed from the bytes that are hashed. A message names the file,
    the line and the id only, never a text value.
    """
    try:
        data = Path(path).read_bytes()
    except OSError as err:
        raise JoinError(f"cannot read the {what}: {type(err).__name__}") from None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise JoinError(f"the {what} file is not UTF-8") from None
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    rows = {}
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise JoinError(f"{what} line {number}: not valid JSON") from None
        if not isinstance(row, dict) or any(key not in row for key in fields):
            raise JoinError(f"{what} line {number}: needs {', '.join(fields)}")
        if not is_id(row["id"]) or not is_id(row["client"]):
            raise JoinError(f"{what} line {number}: bad id or client")
        if row["id"] in rows:
            raise JoinError(f"{what}: duplicate id {row['id']}")
        rows[row["id"]] = row
    return rows, hashlib.sha256(data).hexdigest()


def check_out(out):
    """Refuse an out folder that is not empty, not readable or not under LOCAL_ROOT."""
    out = Path(out)
    if not out.resolve().is_relative_to(LOCAL_ROOT.resolve()):
        raise JoinError("the out folder must be under handoff/local/")
    try:
        in_use = out.exists() and (not out.is_dir() or any(out.iterdir()))
    except OSError as err:
        raise JoinError(f"cannot read the out folder: {type(err).__name__}") from None
    if in_use:
        raise JoinError("the out folder must be empty or absent")
    return out


def join(weak, corpus, class_by_queue=False):
    """Return (items, refused) where refused is {reason: sorted ids}."""
    refused = {reason: [] for reason in REFUSAL_REASONS}
    items = []
    for record_id in sorted(weak):
        row = weak[record_id]
        if class_by_queue and row["queue_reason"] not in QUEUE_REASONS:
            raise JoinError(f"{record_id}: queue_reason is not a known reason")
        match = corpus.get(record_id)
        if match is None:
            refused["missing_in_corpus"].append(record_id)
            continue
        if match["client"] != row["client"]:
            raise JoinError(f"{record_id}: the client differs between the files")
        title = match["title"]
        if not isinstance(title, str) or not title.strip():
            refused["null_title"].append(record_id)
            continue
        item = {"id": record_id, "text": title, "source": row["client"]}
        if class_by_queue:
            item["class"] = row["queue_reason"]
        items.append(item)
    return items, refused


def build_header(weak_sha256, corpus_sha256, weak, corpus, items, refused):
    """Return the text-free header: hashes, counts and refused ids."""
    joined_ids = [item["id"] for item in items]
    return {
        "weak_labels_sha256": weak_sha256,
        "corpus_sha256": corpus_sha256,
        "code_sha256": sha256_file(__file__),
        "items_ids_sha256": hashlib.sha256(
            "".join(i + "\n" for i in joined_ids).encode("utf-8")
        ).hexdigest(),
        "counts": {
            "weak_labels": len(weak),
            "corpus": len(corpus),
            "joined": len(items),
            "refused": {reason: len(ids) for reason, ids in refused.items()},
            "missing_in_weak": len(set(corpus) - set(weak)),
        },
        "refused_ids": refused,
    }


def write_outputs(out, files):
    """Write the outputs through ml/labelling/_atomic_write.py: all or none.

    A final name that exists, or appears before its link, is refused, never
    overwritten. On any failure the files this call made are removed, and the
    folder too if this call created it. A file system without hard links exits 1.
    If the cleanup cannot remove a file (a scanner may hold it open), the leftover
    file (a ``.<name>.tmp`` or a final) makes the command refuse its next run into
    that folder (the out folder must be empty or absent), and makes a direct call
    to this function raise a JoinError that names FileExistsError but no path:
    delete it by hand.
    """
    data = {name: files[name].encode("utf-8") for name in OUTPUT_FILES}
    try:
        atomic_write.write_all(out, data)
    except atomic_write.LinkUnsupportedError as err:
        raise NoHardLinkError(f"cannot write the outputs: {err}") from None
    except OSError as err:
        raise JoinError(f"cannot write the outputs: {type(err).__name__}") from None


def run(weak_path, corpus_path, out, class_by_queue=False):
    """Join the two files and write the two outputs; return the header."""
    out = check_out(out)
    weak, weak_sha256 = read_rows(weak_path, "weak labels", WEAK_FIELDS)
    corpus, corpus_sha256 = read_rows(corpus_path, "corpus", CORPUS_FIELDS)
    items, refused = join(weak, corpus, class_by_queue)
    if not items:
        raise JoinError("no item to write: the items reader refuses an empty file")
    header = build_header(weak_sha256, corpus_sha256, weak, corpus, items, refused)
    files = {
        "items.jsonl": "".join(dumps(item) + "\n" for item in items),
        "join_header.json": json.dumps(header, indent=2, sort_keys=True) + "\n",
    }
    write_outputs(out, files)
    return header


def _load_module(stem):
    """Load ml/labelling/<stem>.py once, from its path, under one name."""
    name = f"ml.labelling.{stem}"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parents[1] / "labelling" / f"{stem}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def run_split(corpus_path, out):
    """Draw the held-out split of the corpus; write its three files; return counts."""
    split = _load_module("held_out_split")
    out = check_out(out)
    try:
        data = Path(corpus_path).read_bytes()
    except OSError as err:
        raise JoinError(f"cannot read the corpus: {type(err).__name__}") from None
    try:
        files, counts = split.draw_split(data)
        split.write_split(out, files)
    except split.SplitError as err:
        failure = NoHardLinkError if err.exit_code == 1 else JoinError
        raise failure(str(err)) from None
    return counts


def run_lead_review(args):
    """Run rest-sheet or lead-labels; write its one file; return the counts."""
    review = _load_module("lead_review")
    out = check_out(args.out)
    try:
        if args.command == "rest-sheet":
            files, counts = review.rest_sheet(args.corpus, args.split)
        else:
            files, counts = review.lead_labels(
                args.split,
                args.labels,
                args.taxonomy,
                (args.first, args.first_time),
                (args.second, args.second_time),
                args.settled,
            )
        review.held_out_split.write_split(out, files)
    except review.ERRORS as err:
        failure = NoHardLinkError if getattr(err, "exit_code", 2) == 1 else JoinError
        raise failure(str(err)) from None
    return counts


def make_parser():
    """Return the command-line parser."""
    parser = argparse.ArgumentParser(
        prog="join_items", description="Join weak labels to the corpus."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    join_parser = commands.add_parser("join", help="write label_batch.py items")
    join_parser.add_argument("--weak", required=True, help="weak_labels.jsonl")
    join_parser.add_argument("--corpus", required=True, help="corpus.jsonl")
    join_parser.add_argument("--out", required=True, help="under handoff/local/")
    join_parser.add_argument(
        "--class-by-queue",
        action="store_true",
        help="set each item's class to its queue reason",
    )
    split_parser = commands.add_parser(
        "split", help="draw the held-out split of the 300 labelled records"
    )
    split_parser.add_argument("--corpus", required=True, help="corpus.jsonl")
    split_parser.add_argument("--out", required=True, help="under handoff/local/")
    sheet_parser = commands.add_parser(
        "rest-sheet", help="write the sheet of the other held-out records"
    )
    sheet_parser.add_argument("--corpus", required=True, help="corpus.jsonl")
    sheet_parser.add_argument("--split", required=True, help="split_300.csv")
    sheet_parser.add_argument("--out", required=True, help="under handoff/local/")
    lead_parser = commands.add_parser(
        "lead-labels", help="write one file with the lead's answers"
    )
    lead_parser.add_argument("--split", required=True, help="split_300.csv")
    lead_parser.add_argument("--labels", required=True, help="labels_300.jsonl")
    lead_parser.add_argument("--taxonomy", required=True, help="civic-topics-v0.md")
    lead_parser.add_argument("--first", required=True, help="split's filled sheet")
    lead_parser.add_argument("--first-time", required=True, help="its time, in UTC")
    lead_parser.add_argument("--second", required=True, help="the other filled sheet")
    lead_parser.add_argument("--second-time", required=True, help="its time, in UTC")
    lead_parser.add_argument("--settled", required=True, help="the settled answers")
    lead_parser.add_argument("--out", required=True, help="under handoff/local/")
    return parser


def main(argv=None):
    """Run the command; return its exit code."""
    args = make_parser().parse_args(argv)
    try:
        if args.command == "split":
            counts = run_split(args.corpus, args.out)
        elif args.command in ("rest-sheet", "lead-labels"):
            counts = run_lead_review(args)
        else:
            header = run(args.weak, args.corpus, args.out, args.class_by_queue)
            counts = header["counts"]
    except JoinError as err:
        print(f"join_items: {err}", file=sys.stderr)
        return err.exit_code
    print(json.dumps(counts, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
