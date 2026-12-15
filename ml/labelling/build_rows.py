# Enforcement: ml/tests/test_build_rows.py tests this file (B-1 to B-24); Ruff
# checks it in the python-checks job of CI.
"""Build L116 training rows from the reviewed labels and the corpus.

The labels file holds reviewed label ids and a decision per item, and no text.
The corpus holds each item's title, which is the item text. This step joins the
two on ``id`` and writes the ``{"id", "text", "labels"}`` rows that
ml/training/data.py ``load_rows`` reads and ``multi_hot`` accepts.

Command (from ml/, with --out under handoff/local/)::

    python labelling/build_rows.py --labels LABELS.jsonl --header HEADER.json
        --corpus CORPUS.jsonl --out handoff/local/<name>.jsonl

Stops (exit 2, nothing written):
  - a labels header whose taxonomy sha256 is not that of taxonomy v0;
  - an id repeated in the labels file or in the corpus;
  - a label id outside the nine taxonomy v0 ids, in any row: the file is not a
    v0 labelling;
  - a bad line: not UTF-8 or not JSON, not an object, no string id, a decision
    outside confirm/correct/none_fits, a label list of a wrong type, or a
    confirm/correct row with no label;
  - a corpus row with no title key, or whose title is neither a string nor null;
  - an untitled corpus row (its title is null, empty or only spaces) whose id has
    a labels row, whatever the decision;
  - no row kept;
  - an --out that exists, or is not under handoff/local/.
Every stop is found before the output is opened, so a stop leaves no file.

Skipped and counted as ``untitled_corpus_rows``: an untitled corpus row whose id
has no labels row. It is not a drop, because the drops count label rows.

Dropped and counted (each label row counts once, in this order):
  none_fits          the decision is none_fits
  missing_in_corpus  the id is not in the corpus
  repeated_label     a label id appears twice in the row

The label ids are ``data.LABEL_IDS``: the nine ids of taxonomy v0. Rows keep the
labels file's order, and each row keeps its labels' order.

Output: one JSON line per kept row (sorted keys, ASCII). It holds text, so it
stays under handoff/local/. It is opened as a new file (mode ``xb``) only after
every check has passed; there is no temporary file.

Printed: one JSON line of counts and the output's sha256. No id, title, text or
path is printed, on success or on a stop.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path
from types import ModuleType
from typing import Any

ML_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = ML_DIR / "training" / "data.py"

# The labels file's key names for the reviewed label ids and the decision.
LABELS_KEY = "labels"
DECISION_KEY = "decision"
# README_reviewed_labels.md gives the key names of the labels file and its header.
HEADER_TAXONOMY_KEY = "taxonomy_sha256"
# The sha256 of ml/taxonomy/civic-topics-v0.md, taxonomy v0.
TAXONOMY_V0_SHA256 = "99e278cb064aec7b5c26b81ea85d1d823c22fe52e90745c08bce44b8732c7d17"

ID_KEY = "id"
TITLE_KEY = "title"
DECISIONS = ("confirm", "correct", "none_fits")
DROP_REASONS = (
    "none_fits",
    "missing_in_corpus",
    "repeated_label",
)


def _load_data() -> ModuleType:
    """Import ml/training/data.py by its path (as the training tests do)."""
    spec = importlib.util.spec_from_file_location("training_data", DATA_FILE)
    if spec is None or spec.loader is None:
        raise ImportError("cannot load ml/training/data.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


data = _load_data()
LABEL_IDS: tuple[str, ...] = data.LABEL_IDS


class BuildError(Exception):
    """A stop: exit 2, nothing written. The message holds no id and no text."""

    exit_code = 2


def _is_id(value: object) -> bool:
    """Return True for a non-empty string with no line break."""
    return (
        isinstance(value, str)
        and bool(value.strip())
        and not any(mark in value for mark in "\r\n")
    )


def read_jsonl(path: Path, what: str) -> list[tuple[int, dict[str, Any]]]:
    """Return ``[(line number, row)]``; stop on a bad line.

    Lines are split on line feeds only, so a separator character inside a JSON
    string never splits a row. A message names the file kind and the line
    number, never a value.
    """
    try:
        raw = Path(path).read_bytes()
    except OSError as err:
        raise BuildError(f"cannot read the {what} file: {type(err).__name__}") from None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise BuildError(f"the {what} file is not UTF-8") from None
    rows: list[tuple[int, dict[str, Any]]] = []
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise BuildError(f"{what} line {number}: not valid JSON") from None
        if not isinstance(row, dict):
            raise BuildError(f"{what} line {number}: a row must be an object")
        if not _is_id(row.get(ID_KEY)):
            raise BuildError(f"{what} line {number}: no string id")
        rows.append((number, row))
    return rows


def check_unique(rows: list[tuple[int, dict[str, Any]]], what: str) -> None:
    """Stop when any id appears more than once. The ids are not named."""
    counts = Counter(row[ID_KEY] for _, row in rows)
    repeated = sum(1 for count in counts.values() if count > 1)
    if repeated:
        raise BuildError(f"stop: {repeated} id(s) repeated in the {what} file")


def check_label_row(number: int, row: dict[str, Any]) -> None:
    """Stop on a decision, a label list or a label id that is not v0."""
    decision = row.get(DECISION_KEY)
    if not isinstance(decision, str) or decision not in DECISIONS:
        raise BuildError(
            f"labels line {number}: {DECISION_KEY} must be one of "
            f"{', '.join(DECISIONS)}"
        )
    labels = row.get(LABELS_KEY)
    if decision == "none_fits" and labels is None:
        return
    if not isinstance(labels, list) or not all(isinstance(x, str) for x in labels):
        raise BuildError(f"labels line {number}: {LABELS_KEY} must be a list of str")
    if decision != "none_fits" and not labels:
        raise BuildError(f"labels line {number}: a {decision} row has no label")
    if any(label not in LABEL_IDS for label in labels):
        raise BuildError(f"labels line {number}: a label id is not a v0 id")


def check_corpus(
    corpus_rows: list[tuple[int, dict[str, Any]]], label_ids: set[str]
) -> int:
    """Return the number of untitled corpus rows that have no labels row.

    ``label_ids`` holds the id of every labels row. An untitled row has a title
    that is null, empty or only spaces. Stop on an untitled row that has a labels
    row, and on any row with no title key or a title of a wrong type.
    """
    untitled = 0
    for number, row in corpus_rows:
        if TITLE_KEY not in row:
            raise BuildError(f"corpus line {number}: no title key")
        title = row[TITLE_KEY]
        if title is not None and not isinstance(title, str):
            raise BuildError(f"corpus line {number}: the title must be a str or null")
        if title is not None and title.strip():
            continue
        if row[ID_KEY] in label_ids:
            raise BuildError(f"corpus line {number}: no title, but it has a labels row")
        untitled += 1
    return untitled


def check_labels(label_rows: list[tuple[int, dict[str, Any]]]) -> None:
    """Run every per-row stop over the whole labels file before any row is kept."""
    for number, row in label_rows:
        check_label_row(number, row)


def build(
    label_rows: list[tuple[int, dict[str, Any]]],
    corpus_rows: list[tuple[int, dict[str, Any]]],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Return ``(kept rows, dropped counts by reason)``; stop on a bad row first."""
    check_labels(label_rows)
    corpus = {row[ID_KEY]: row for _, row in corpus_rows}
    dropped = dict.fromkeys(DROP_REASONS, 0)
    kept: list[dict[str, Any]] = []
    for _, row in label_rows:
        if row[DECISION_KEY] == "none_fits":
            dropped["none_fits"] += 1
            continue
        match = corpus.get(row[ID_KEY])
        if match is None:
            dropped["missing_in_corpus"] += 1
            continue
        labels = list(row[LABELS_KEY])
        if len(set(labels)) != len(labels):
            dropped["repeated_label"] += 1
            continue
        kept.append({"id": row[ID_KEY], "text": match[TITLE_KEY], "labels": labels})
    return kept, dropped


def check_out(out: Path) -> Path:
    """Refuse an --out that exists, has no folder, or is not under handoff/local/."""
    out = Path(out)
    parts = [part.casefold() for part in out.resolve().parent.parts]
    inside = any(
        parts[i : i + 2] == ["handoff", "local"] for i in range(len(parts) - 1)
    )
    if not inside:
        raise BuildError("--out must be a file under handoff/local/")
    if out.exists() or out.is_symlink():
        raise BuildError("--out exists; a run never overwrites a file")
    if not out.parent.is_dir():
        raise BuildError("the folder of --out does not exist")
    return out


def to_jsonl(rows: list[dict[str, Any]]) -> bytes:
    """Encode rows as JSON Lines: sorted keys, no spaces, ASCII only."""
    lines = (
        json.dumps(row, sort_keys=True, ensure_ascii=True, separators=(",", ":")) + "\n"
        for row in rows
    )
    return "".join(lines).encode("ascii")


def check_header(path: Path) -> None:
    """Stop unless the labels header names the taxonomy v0 sha256."""
    try:
        header = json.loads(Path(path).read_bytes().decode("utf-8"))
    except OSError as err:
        raise BuildError(f"cannot read the header file: {type(err).__name__}") from None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BuildError("the header file is not UTF-8 JSON") from None
    if not isinstance(header, dict) or HEADER_TAXONOMY_KEY not in header:
        raise BuildError(f"the header file has no {HEADER_TAXONOMY_KEY}")
    if header[HEADER_TAXONOMY_KEY] != TAXONOMY_V0_SHA256:
        raise BuildError("stop: taxonomy mismatch")


def write_rows(rows: list[dict[str, Any]], out: Path) -> str:
    """Open ``out`` as a new file, write the rows, return their sha256.

    Mode ``xb`` refuses a file that exists, so a run never overwrites one.
    """
    payload = to_jsonl(rows)
    try:
        with open(out, "xb") as file:
            file.write(payload)
    except FileExistsError:
        raise BuildError("--out exists; a run never overwrites a file") from None
    return hashlib.sha256(payload).hexdigest()


def run(
    labels_path: Path, header_path: Path, corpus_path: Path, out: Path
) -> dict[str, Any]:
    """Run every check, then open and write the output; return the counts."""
    check_header(header_path)
    out = check_out(out)
    label_rows = read_jsonl(labels_path, "labels")
    corpus_rows = read_jsonl(corpus_path, "corpus")
    check_unique(label_rows, "labels")
    check_unique(corpus_rows, "corpus")
    untitled = check_corpus(corpus_rows, {row[ID_KEY] for _, row in label_rows})
    kept, dropped = build(label_rows, corpus_rows)
    if not kept:
        raise BuildError("stop: no row kept; load_rows refuses an empty file")
    sha = write_rows(kept, out)
    return {
        "label_rows": len(label_rows),
        "kept": len(kept),
        "dropped": dropped,
        "untitled_corpus_rows": untitled,
        "out_sha256": sha,
    }


def make_parser() -> argparse.ArgumentParser:
    """Return the command-line parser."""
    parser = argparse.ArgumentParser(
        prog="build_rows", description="Build L116 training rows."
    )
    parser.add_argument("--labels", type=Path, required=True, help="labels JSONL")
    parser.add_argument("--header", type=Path, required=True, help="labels header")
    parser.add_argument("--corpus", type=Path, required=True, help="corpus JSONL")
    parser.add_argument(
        "--out", type=Path, required=True, help="a new file under handoff/local/"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the command; print counts only; return the exit code."""
    args = make_parser().parse_args(argv)
    try:
        counts = run(args.labels, args.header, args.corpus, args.out)
    except BuildError as err:
        print(f"build_rows: {err}", file=sys.stderr)
        return err.exit_code
    print(json.dumps(counts, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
