"""Choose a reproducible sample of records from a corpus manifest.

The selection reads only the ``id`` and ``client`` columns of the manifest, never a
title or any record text. It runs in four steps:

(a) group the rows by client, and sort each client's ids ascending as strings;
(b) give each client a quota by integer largest remainder, with no floating point:
    ``quota = (n * count) // total`` and ``rem = (n * count) % total``; the seats
    left over go one each to the clients ranked by (-rem, client name);
(c) shuffle each client's sorted ids with its own ``random.Random(seed)``, created
    fresh for that client, clients taken in name order;
(d) take the first ``quota`` ids of each shuffled list, and return the pairs sorted
    by (client, id).

Every sort and tie by client name or id is Python code-point order (``str``
comparison: upper case before lower case, no locale). An id that appears twice is
refused before any quota is computed.

With ``--exclude-header``, the records that the join refused for having no title
are left out before step (a), so the quotas count only the rows that remain. Their
ids come from ``refused_ids`` in ``join_header.json``, which holds no text.

``random.Random(seed).shuffle`` is fixed only within one Python version, so the
header the command writes records ``sys.version``. The command makes no network
call.
"""

import argparse
import csv
import hashlib
import importlib.util
import io
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

RULE = (
    "ids sorted ascending per client; integer largest remainder "
    "(quota=(n*c)//total, rem=(n*c)%total), ties by client name; "
    "random.Random(seed) per client"
)


class DuplicateIdError(ValueError):
    """An id appears more than once in the manifest. The command exits 2."""


def quotas(counts, n):
    """Return each client's quota, by integer largest remainder.

    ``counts`` maps each client to its number of rows. The quotas sum to exactly
    ``n``. Raise ``ValueError`` if ``n`` is negative or greater than the total.
    """
    total = sum(counts.values())
    if n < 0:
        raise ValueError(f"n={n} is negative")
    if n > total:
        raise ValueError(f"n={n} is greater than the total of {total} rows")
    if total == 0:
        return {client: 0 for client in counts}
    result = {client: (n * count) // total for client, count in counts.items()}
    remainders = {client: (n * count) % total for client, count in counts.items()}
    left = n - sum(result.values())
    ranked = sorted(counts, key=lambda client: (-remainders[client], client))
    for client in ranked[:left]:
        result[client] += 1
    return result


def select_sample(manifest_rows, n=300, seed=115):
    """Return ``n`` (client, id) pairs chosen reproducibly from the manifest rows.

    Each row is a mapping; only its ``id`` and ``client`` keys are read. The result
    is sorted by (client, id). Raise ``DuplicateIdError``, naming the id only, if an
    id appears twice.
    """
    by_client = defaultdict(list)
    seen = set()
    for row in manifest_rows:
        record_id = str(row["id"])
        if record_id in seen:
            raise DuplicateIdError(f"duplicate id {record_id}")
        seen.add(record_id)
        by_client[str(row["client"])].append(record_id)
    for ids in by_client.values():
        ids.sort()
    quota = quotas({client: len(ids) for client, ids in by_client.items()}, n)
    picked = []
    for client in sorted(by_client):
        ids = list(by_client[client])
        random.Random(seed).shuffle(ids)
        picked.extend((client, record_id) for record_id in ids[: quota[client]])
    return sorted(picked)


def read_manifest(path):
    """Return (rows, sha256): the (id, client) rows and the hash of their bytes.

    The file is read once; the rows are parsed from the bytes that are hashed.
    ``utf-8-sig`` reads a file with or without a UTF-8 byte-order mark. A missing or
    blank id or client, or a line the csv module refuses, raises ValueError naming
    the line number only.
    """
    with open(path, "rb") as handle:
        data = handle.read()
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    rows = []
    try:
        missing = {"id", "client"} - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path}: no column {', '.join(sorted(missing))}")
        for row in reader:
            pair = {"id": row["id"], "client": row["client"]}
            if any(value is None or not value.strip() for value in pair.values()):
                raise ValueError(f"manifest line {reader.line_num}: no id or client")
            rows.append(pair)
    except csv.Error:
        # The inner reader counts the line it is reading; DictReader's copy lags.
        line = reader.reader.line_num
        raise ValueError(f"manifest line {line}: not valid CSV") from None
    return rows, hashlib.sha256(data).hexdigest()


def read_exclude_header(path):
    """Return (ids, sha256): the untitled ids in a join header, and its hash.

    Only ``refused_ids`` is used. The file is read once; the ids are parsed from the
    bytes that are hashed. Raise ``ValueError`` if the file cannot be read or is not
    a join header, if an id is listed twice, or if ``missing_in_corpus`` is not
    empty. A message gives a count, never an id.
    """
    try:
        data = Path(path).read_bytes()
    except OSError as error:
        reason = type(error).__name__
        raise ValueError(f"cannot read the join header ({reason})") from None
    try:
        header = json.loads(data.decode("utf-8"))
    except ValueError:
        raise ValueError("the join header is not valid JSON") from None
    refused = header.get("refused_ids") if isinstance(header, dict) else None
    if not isinstance(refused, dict):
        raise ValueError("the join header has no refused_ids")
    for reason in ("missing_in_corpus", "null_title"):
        ids = refused.get(reason)
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise ValueError(f"the join header has no list of {reason} ids")
    missing = len(refused["missing_in_corpus"])
    if missing:
        raise ValueError(f"the join header lists {missing} missing_in_corpus ids")
    untitled = refused["null_title"]
    if len(set(untitled)) != len(untitled):
        raise ValueError("the join header lists a null_title id twice")
    return untitled, hashlib.sha256(data).hexdigest()


def leave_out(manifest_rows, ids):
    """Return the manifest rows whose id is not in ``ids``.

    Raise ``ValueError``, giving a count and no id, if any of ``ids`` is not in the
    manifest. Raise ``DuplicateIdError`` if one is there twice: once its rows were
    removed, ``select_sample`` could no longer see the repeat.
    """
    found = Counter(str(row["id"]) for row in manifest_rows)
    unknown = sum(1 for record_id in ids if record_id not in found)
    if unknown:
        raise ValueError(f"{unknown} null_title ids are not in the manifest")
    for record_id in ids:
        if found[record_id] > 1:
            raise DuplicateIdError(f"duplicate id {record_id}")
    excluded = set(ids)
    return [row for row in manifest_rows if str(row["id"]) not in excluded]


def sha256_of(path):
    """Return the sha256 of a file's bytes, as hex."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _load_atomic_write():
    """Load ml/labelling/_atomic_write.py once, from its path, under one name."""
    name = "civicwindow_ml_labelling_atomic_write"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parents[1] / "labelling" / "_atomic_write.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


atomic_write = _load_atomic_write()


def write_selection(pairs, out_dir, manifest_sha256, n, seed, extra=None):
    """Write ``selection.csv`` and ``selection_header.json`` into ``out_dir``.

    ``extra`` holds further header fields; without it the header is as before. Both
    files are written through ml/labelling/_atomic_write.py: all or none. An earlier
    selection in ``out_dir`` is refused, never replaced. On any failure the files
    this call made are removed, and the folder too if this call created it; then the
    error is raised again.
    If the cleanup cannot remove a file (a scanner may hold it open), a leftover
    file (a ``.<name>.tmp`` or a final) makes the next run fail with a
    FileExistsError, and the one-line message names no path: delete it by hand.
    """
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["client", "id"])
    writer.writerows(pairs)
    data = buffer.getvalue().encode("utf-8")
    header = {
        "n": n,
        "seed": seed,
        "rule": RULE,
        "python_version": sys.version,
        "manifest_sha256": manifest_sha256,
        "selection_sha256": hashlib.sha256(data).hexdigest(),
        **(extra or {}),
    }
    text = json.dumps(header, indent=2, sort_keys=True) + "\n"
    atomic_write.write_all(
        out_dir,
        {"selection.csv": data, "selection_header.json": text.encode("utf-8")},
    )
    return header


def main(argv=None):
    """Run ``select --manifest <csv> --n <n> --seed <seed> --out <dir>``.

    ``--exclude-header <join_header.json>`` leaves out the records that the join
    found to have no title, and adds ``join_header_sha256`` and ``left_out`` (how
    many) to the selection header.

    Return 0 on success; 2 with a one-line message on standard error for a duplicate
    id; or 1 with a one-line message for any other refused input, including a
    manifest that cannot be read. Nothing is written unless the return is 0.
    """
    parser = argparse.ArgumentParser(prog="select_sample")
    commands = parser.add_subparsers(dest="command", required=True)
    select = commands.add_parser("select", help="choose the sample")
    select.add_argument("--manifest", required=True)
    select.add_argument("--n", type=int, default=300)
    select.add_argument("--seed", type=int, default=115)
    select.add_argument("--out", required=True)
    select.add_argument(
        "--exclude-header", help="join_header.json; leave out its null_title ids"
    )
    args = parser.parse_args(argv)
    extra = None
    try:
        rows, manifest_sha256 = read_manifest(args.manifest)
        if args.exclude_header is not None:
            ids, join_sha256 = read_exclude_header(args.exclude_header)
            rows = leave_out(rows, ids)
            extra = {"join_header_sha256": join_sha256, "left_out": len(ids)}
        pairs = select_sample(rows, args.n, args.seed)
    except DuplicateIdError as error:
        print(f"select_sample: {error}", file=sys.stderr)
        return 2
    except OSError as error:
        reason = type(error).__name__
        print(f"select_sample: cannot read the manifest ({reason})", file=sys.stderr)
        return 1
    except ValueError as error:
        print(f"select_sample: {error}", file=sys.stderr)
        return 1
    try:
        write_selection(pairs, args.out, manifest_sha256, args.n, args.seed, extra)
    except atomic_write.LinkUnsupportedError as error:
        print(f"select_sample: cannot write the selection ({error})", file=sys.stderr)
        return 1
    except OSError as error:
        reason = type(error).__name__
        print(f"select_sample: cannot write the selection ({reason})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
