"""Keep only the joined items whose id is in the sample selection.

join_items.py writes an item for each weak-labelled id that has a title.
select_sample.py chose the sample. This step keeps the items whose id is in
selection.csv, so the labelling step reads the sample and nothing more.
join_items.py and select_sample.py are not edited.

Command:
  filter --selection selection.csv --items items.jsonl --out DIR

Only the ``client`` and ``id`` columns of the selection are read. Each kept
items line is written byte for byte, in its input order (join_items sorts by
id); only its ``id`` and ``source`` keys are used, never ``text``. Each input is
read once, and its sha256 is taken from those same bytes.

A selected id with no item (join_items refused it, for example as null_title)
is a counted refusal, ``not_in_items``, not a stop. Items whose id was not
selected are counted as ``not_selected``.

The out folder is checked by join_items.check_out, so both steps accept the same
folders: an empty or absent one under the project's handoff/local/, because the
items hold text.

Exit codes, as in select_sample.py: 0 done; 2 with one line for a duplicate id
in either file, or a selected client that differs from the item's source; 1
with one line for any other refused input or out folder, including a file that
cannot be read, and for a failed write. A message names a file, a line number or
an id, never a text value or a path.

Outputs:
  items.jsonl         the kept items, with text; it stays under handoff/local/
  filter_header.json  input and code sha256s, counts, not_in_items ids; no text
Both are written through ml/labelling/_atomic_write.py: all or none, and an
output that exists is refused, never replaced. The step makes no network call.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import io
import json
import sys
from pathlib import Path


def _load_join_items():
    """Load join_items.py once, from its path, under its package name."""
    name = "ml.labelling.join_items"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().with_name("join_items.py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


join_items = _load_join_items()
atomic_write = join_items.atomic_write


class ConflictError(ValueError):
    """An id is listed twice, or a selected client differs from its item. Exit 2."""


def read_input(path, what):
    """Return a file's bytes; refuse an unreadable file with the error type only."""
    try:
        return Path(path).read_bytes()
    except OSError as error:
        raise ValueError(f"cannot read {what} ({type(error).__name__})") from None


def read_selection(data):
    """Return {id: client} from selection.csv bytes, reading only those columns.

    ``utf-8-sig`` reads a file with or without a byte-order mark, as
    select_sample reads its manifest.
    """
    try:
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
        missing = {"id", "client"} - set(reader.fieldnames or [])
        rows = list(reader)
    except UnicodeDecodeError:
        raise ValueError("the selection is not UTF-8") from None
    except csv.Error:
        raise ValueError("the selection is not a valid CSV file") from None
    if missing:
        raise ValueError(f"the selection has no column {', '.join(sorted(missing))}")
    selected = {}
    for number, row in enumerate(rows, start=2):
        record_id, client = row["id"], row["client"]
        if not join_items.is_id(record_id) or not join_items.is_id(client):
            raise ValueError(f"selection line {number}: bad id or client")
        if record_id in selected:
            raise ConflictError(f"selection: duplicate id {record_id}")
        selected[record_id] = client
    if not selected:
        raise ValueError("the selection has no id")
    return selected


def read_items(data):
    """Return [(id, source, line)] from items.jsonl bytes, using only id and source."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("the items file is not UTF-8") from None
    items, seen = [], set()
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise ValueError(f"items line {number}: not valid JSON") from None
        if not isinstance(row, dict):
            raise ValueError(f"items line {number}: not a JSON object")
        missing = [key for key in ("id", "source") if key not in row]
        if missing:
            raise ValueError(f"items line {number}: no key {', '.join(missing)}")
        if not join_items.is_id(row["id"]) or not join_items.is_id(row["source"]):
            raise ValueError(f"items line {number}: bad id or source")
        if row["id"] in seen:
            raise ConflictError(f"items: duplicate id {row['id']}")
        seen.add(row["id"])
        items.append((row["id"], row["source"], line))
    if not items:
        raise ValueError("the items file has no item")
    return items


def keep_selected(selected, items):
    """Return (kept lines, kept ids, sorted not_in_items ids, not_selected count)."""
    kept, kept_ids, not_selected = [], [], 0
    for record_id, source, line in items:
        client = selected.get(record_id)
        if client is None:
            not_selected += 1
            continue
        if client != source:
            raise ConflictError(f"{record_id}: the client differs between the files")
        kept.append(line)
        kept_ids.append(record_id)
    not_in_items = sorted(set(selected) - {record_id for record_id, _, _ in items})
    if not kept:
        raise ValueError("no selected id has an item")
    return kept, kept_ids, not_in_items, not_selected


def sha256_bytes(data):
    """Return the sha256 of ``data``, as hex."""
    return hashlib.sha256(data).hexdigest()


def build_header(selection_bytes, items_bytes, counts, kept_ids, not_in_items):
    """Return the text-free header: hashes, counts and the not_in_items ids."""
    ids_text = "".join(record_id + "\n" for record_id in kept_ids)
    return {
        "selection_sha256": sha256_bytes(selection_bytes),
        "items_sha256": sha256_bytes(items_bytes),
        "code_sha256": sha256_bytes(Path(__file__).read_bytes()),
        "kept_ids_sha256": sha256_bytes(ids_text.encode("utf-8")),
        "counts": counts,
        "not_in_items_ids": not_in_items,
    }


def main(argv=None):
    """Run ``filter --selection <csv> --items <jsonl> --out <dir>``.

    Return 0 on success; 2 with a one-line message on standard error for a
    duplicate id or a client conflict; or 1 with a one-line message for any
    other refused input or out folder, and for a failed write.
    """
    parser = argparse.ArgumentParser(
        prog="filter_items", description="Keep the joined items in the selection."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("filter", help="keep the selected items")
    command.add_argument("--selection", required=True, help="selection.csv")
    command.add_argument("--items", required=True, help="items.jsonl from the join")
    command.add_argument("--out", required=True, help="under handoff/local/")
    args = parser.parse_args(argv)
    try:
        out = join_items.check_out(args.out)
        selection_bytes = read_input(args.selection, "the selection")
        items_bytes = read_input(args.items, "the items")
        selected = read_selection(selection_bytes)
        items = read_items(items_bytes)
        kept, kept_ids, not_in_items, not_selected = keep_selected(selected, items)
    except ConflictError as error:
        print(f"filter_items: {error}", file=sys.stderr)
        return 2
    except (ValueError, join_items.JoinError) as error:
        print(f"filter_items: {error}", file=sys.stderr)
        return 1
    counts = {
        "selection": len(selected),
        "items": len(items),
        "kept": len(kept),
        "not_in_items": len(not_in_items),
        "not_selected": not_selected,
    }
    try:
        header = build_header(
            selection_bytes, items_bytes, counts, kept_ids, not_in_items
        )
        header_text = json.dumps(header, indent=2, sort_keys=True) + "\n"
        files = {
            "items.jsonl": "".join(line + "\n" for line in kept).encode("utf-8"),
            "filter_header.json": header_text.encode("utf-8"),
        }
        atomic_write.write_all(out, files)
    except atomic_write.LinkUnsupportedError as error:
        print(f"filter_items: cannot write the outputs ({error})", file=sys.stderr)
        return 1
    except OSError as error:
        reason = type(error).__name__
        print(f"filter_items: cannot write the outputs ({reason})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
