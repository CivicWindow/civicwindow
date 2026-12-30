"""Write the pairs file: 12 records for each interest, found in three ways.

    python -m ml.evaluation.relevance.make_pairs --corpus CORPUS --top TOP --near NEAR
        --seed 31 --out PAIRS

CORPUS is the corpus.jsonl of ml/corpus/build_corpus.py. TOP lists the baseline model's
top results, NEAR the records searched for as near-matches. Both hold one JSON object a
line with interest_id and source_id, best first. The other records are drawn at random
from the whole corpus, by the seed.

The pairs stand in the order of their pair_id. Neither the id nor the order tells how a
pair was found. The file holds record titles, so an --out inside
the repository is refused.
"""

import argparse
import hashlib
import sys
from collections import Counter
from pathlib import Path

from ml.evaluation.relevance import interests, judgments, pair_loop, pairs, sheet
from ml.labelling import join_items

# How many records of each kind one interest gets: the guide's pairing plan.
PLAN = (("top", 5), ("near", 4), ("random", 3))
PICK_FIELDS = ("interest_id", "source_id")


def pair_id(row: dict) -> str:
    """Return an id that shows neither the record nor how the pair was found."""
    key = f"{row['interest_id']}|{row['source_id']}"
    return "p" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def read_picks(path: str | Path, corpus: dict[str, dict]) -> dict[str, list[str]]:
    """Return the source ids listed for each interest, in the file's order."""
    picks = {name: [] for name, _ in interests.as_pairs()}
    errors = []
    for number, row in enumerate(sheet.read_rows(path, PICK_FIELDS), start=1):
        name, source_id = row["interest_id"], row["source_id"]
        if name not in picks:
            errors.append(f"line {number}: unknown interest_id")
        elif not isinstance(source_id, str) or source_id not in corpus:
            errors.append(f"line {number}: unknown source_id")
        else:
            picks[name].append(source_id)
    if errors:
        raise ValueError(f"{Path(path).name}: " + "; ".join(errors))
    return picks


def random_order(corpus: dict[str, dict], name: str, seed: int) -> list[str]:
    """Return every source id, in an order set by the seed and the interest."""
    return sorted(corpus, key=lambda i: judgments.seeded_key(seed, "random", name, i))


def make_pairs(
    corpus: dict[str, dict], picks: dict[str, dict[str, list[str]]], seed: int
) -> tuple[list[dict], Counter]:
    """Return the pairs in the order of their ids, and the refused rows by reason.

    ``corpus`` maps each source id to its record. ``picks`` maps "top" and "near" to
    the source ids listed for each interest. An interest that does not reach the
    numbers of the plan is an error.
    """
    built, refused = [], Counter()
    for name, text in interests.as_pairs():
        listed = {way: ids[name] for way, ids in picks.items()}
        listed["random"] = random_order(corpus, name, seed)
        taken = set()
        for way, wanted in PLAN:
            records = [corpus[i] for i in listed[way] if i not in taken]
            rows, left_out = pair_loop.build_pairs(
                [(name, text)], records, pairs_per_interest=wanted, pair_id=pair_id
            )
            if len(rows) < wanted:
                raise ValueError(f"{name}: {len(rows)} of {wanted} {way} records")
            refused.update(left_out)
            taken.update(row["source_id"] for row in rows)
            built.extend(rows)
    return sorted(built, key=lambda row: row["pair_id"]), refused


def main(argv: list[str] | None = None) -> int:
    """Write the pairs file. Exit 0 when it is written, 1 with the error."""
    parser = argparse.ArgumentParser(description="Write the pairs that are judged.")
    parser.add_argument("--corpus", required=True)
    parser.add_argument("--top", required=True)
    parser.add_argument("--near", required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        sheet.refuse_repo_path(args.out)
        corpus, _ = join_items.read_rows(args.corpus, "corpus", pairs.RECORD_FIELDS)
        picks = {
            "top": read_picks(args.top, corpus),
            "near": read_picks(args.near, corpus),
        }
        rows, refused = make_pairs(corpus, picks, args.seed)
        count = pair_loop.write_pairs(rows, args.out)
    except (OSError, ValueError, join_items.JoinError) as error:
        print(error, file=sys.stderr)
        return 1
    print(f"interest format: {interests.STATUS}")
    for reason, number in sorted(refused.items()):
        print(f"left out, {reason}: {number}")
    print(f"OK: {count} pairs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
