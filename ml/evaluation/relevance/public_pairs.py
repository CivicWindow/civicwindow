"""Write the public pairs file, and build the judgment files again from it.

    python -m ml.evaluation.relevance.public_pairs make --judgments PRIMARY
        [--second SECOND] [--review REVIEW] --out PUBLIC
    python -m ml.evaluation.relevance.public_pairs restore --public PUBLIC
        --corpus CORPUS --judge judge_1 --out JUDGMENTS

The public file has one line for each pair and judge. It holds ids, the source link,
the label and the mark of the judge, and no title. ``restore`` takes the titles from
the corpus and the interests from interests.py. Its file holds titles, so an --out
inside the repository is refused.
"""

import argparse
import json
import sys

from ml.evaluation.relevance import (
    interests,
    judgments,
    pair_loop,
    pairs,
    ranking,
    sheet,
)
from ml.labelling import join_items

PUBLIC_FIELDS = (
    "pair_id",
    "interest_id",
    "source_id",
    "source_link",
    "label",
    "near_match_reason",
    "judge_id",
    "prompt_sha256",
)
# The marks of the first judge, the second judge and the owner's review.
MARKS = ("judge_1", "judge_2", "owner")
MIN_PAIRS = 150
MIN_NEAR_MATCH = 30


def make_public(
    primary: list[dict], second: list[dict], review: list[dict]
) -> list[dict]:
    """Return the public lines, by judge and then by pair_id; refuse a bad set."""
    errors = judgments.overlap_errors(primary, review)
    if second:
        errors += judgments.second_errors(primary, second)
    rows = []
    for mark, judged in zip(MARKS, (primary, second, review), strict=True):
        if any(pair["judge_id"] != mark for pair in judged):
            errors.append(f"every judge_id of this file must be {mark}")
        for pair in sorted(judged, key=lambda pair: pair["pair_id"]):
            rows.append({name: pair[name] for name in PUBLIC_FIELDS})
    if not errors:
        labels = ranking.final_labels(primary, review)
        final = [{**pair, "label": labels[pair["pair_id"]]} for pair in primary]
        errors = judgments.count_errors(final, MIN_PAIRS, MIN_NEAR_MATCH)
    if errors:
        raise ValueError("; ".join(errors))
    return rows


def restore(public: list[dict], corpus: dict[str, dict], judge: str) -> list[dict]:
    """Return the judgment lines of one judge, with the titles from the corpus."""
    texts = dict(interests.as_pairs())
    rows, seen = [], set()
    for line in public:
        if line["judge_id"] != judge:
            continue
        name, source_id = line["interest_id"], line["source_id"]
        if name not in texts or source_id not in corpus:
            raise ValueError(f"{line['pair_id']}: unknown interest_id or source_id")
        row = pairs.pair_row(name, texts[name], corpus[source_id], seen)
        if row["source_link"] != line["source_link"]:
            raise ValueError(f"{line['pair_id']}: another source_link")
        rows.append({**row, **line})
    errors = judgments.parse("".join(json.dumps(row) + "\n" for row in rows))[1]
    if errors:
        raise ValueError("; ".join(errors))
    return [{name: row[name] for name in judgments.FIELDS} for row in rows]


def main(argv: list[str] | None = None) -> int:
    """Make the public file or restore one judge's file. Exit 1 with the error."""
    parser = argparse.ArgumentParser(description="Make or read the public pairs file.")
    steps = parser.add_subparsers(dest="step", required=True)
    make = steps.add_parser("make", help="write the public file")
    make.add_argument("--judgments", required=True)
    make.add_argument("--second", type=judgments.given_path)
    make.add_argument("--review", type=judgments.given_path)
    back = steps.add_parser("restore", help="write one judge's judgment file")
    back.add_argument("--public", required=True)
    back.add_argument("--corpus", required=True)
    back.add_argument("--judge", required=True, choices=MARKS)
    for step in (make, back):
        step.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        if args.step == "make":
            review = judgments.load(args.review) if args.review else []
            rows = make_public(
                judgments.load(args.judgments),
                judgments.load(args.second) if args.second else [],
                review,
            )
        else:
            sheet.refuse_repo_path(args.out)
            corpus, _ = join_items.read_rows(args.corpus, "corpus", pairs.RECORD_FIELDS)
            public = sheet.read_rows(args.public, PUBLIC_FIELDS)
            rows = restore(public, corpus, args.judge)
        count = pair_loop.write_pairs(rows, args.out)
    except (OSError, ValueError, join_items.JoinError) as error:
        print(error, file=sys.stderr)
        return 1
    print(f"OK: {count} lines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
