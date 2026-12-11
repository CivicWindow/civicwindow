"""Choose a reproducible sample of records from a corpus manifest (T-030, L115b).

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

``random.Random(seed).shuffle`` is fixed only within one Python version, so the
header the command writes records ``sys.version``. The command makes no network
call.
"""

import argparse
import csv
import hashlib
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

RULE = (
    "ids sorted ascending per client; integer largest remainder "
    "(quota=(n*c)//total, rem=(n*c)%total), ties by client name; "
    "random.Random(seed) per client"
)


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
    is sorted by (client, id).
    """
    by_client = defaultdict(list)
    for row in manifest_rows:
        by_client[str(row["client"])].append(str(row["id"]))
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
    """Return the manifest's rows as (id, client) mappings, reading no other column."""
    with open(path, encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = {"id", "client"} - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path}: no column {', '.join(sorted(missing))}")
        return [{"id": row["id"], "client": row["client"]} for row in reader]


def sha256_of(path):
    """Return the sha256 of a file's bytes, as hex."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_selection(pairs, out_dir, manifest_path, n, seed):
    """Write ``selection.csv`` and ``selection_header.json`` into ``out_dir``."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    selection = out_dir / "selection.csv"
    with open(selection, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["client", "id"])
        writer.writerows(pairs)
    header = {
        "n": n,
        "seed": seed,
        "rule": RULE,
        "python_version": sys.version,
        "manifest_sha256": sha256_of(manifest_path),
        "selection_sha256": sha256_of(selection),
    }
    text = json.dumps(header, indent=2, sort_keys=True) + "\n"
    (out_dir / "selection_header.json").write_text(text, encoding="utf-8")
    return header


def main(argv=None):
    """Run ``select --manifest <csv> --n <n> --seed <seed> --out <dir>``.

    Return 0 on success, or 1 with a message on standard error.
    """
    parser = argparse.ArgumentParser(prog="select_sample")
    commands = parser.add_subparsers(dest="command", required=True)
    select = commands.add_parser("select", help="choose the sample")
    select.add_argument("--manifest", required=True)
    select.add_argument("--n", type=int, default=300)
    select.add_argument("--seed", type=int, default=115)
    select.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        pairs = select_sample(read_manifest(args.manifest), args.n, args.seed)
    except ValueError as error:
        print(f"select_sample: {error}", file=sys.stderr)
        return 1
    write_selection(pairs, args.out, args.manifest, args.n, args.seed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
