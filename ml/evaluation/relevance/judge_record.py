"""Keep each judge's record, and leave a refused pair out for both judges.

    python -m ml.evaluation.relevance.judge_record write --pairs PAIRS
        --answers ANSWERS --judge-id judge_1 --model-id ID --prompt PROMPT
        --date 2026-12-24 --out RECORD
    python -m ml.evaluation.relevance.judge_record keep --first RECORD --second RECORD
        --out-ids IDS --out-first ANSWERS --out-second ANSWERS

``write`` puts the model, the prompt's sha256 and the date to every answer of one judge.
A judge that refuses a pair gives it the label "refused", and the record keeps that
value. ``keep`` writes the ids of the pairs that neither judge refused, and both judges'
answers for them. ``sheet join`` takes these files with --ids.
"""

import argparse
import datetime
import sys

from ml.evaluation.relevance import judgments, pair_loop, sheet

REFUSED = "refused"
RECORD_FIELDS = (
    *sheet.ANSWER_FIELDS,
    "judge_id",
    "model_id",
    "prompt_sha256",
    "date",
)


def make_record(pairs: list[dict], answers: list[dict], marks: dict) -> list[dict]:
    """Return one line for each pair, in the order of the answers."""
    answered = sheet.pick(pairs, [answer["pair_id"] for answer in answers])
    errors = []
    if len(answered) != len(pairs):
        errors.append(f"{len(pairs) - len(answered)} pairs have no answer")
    for number, answer in enumerate(answers, start=1):
        label, reason = answer["label"], answer["near_match_reason"]
        if label not in (*judgments.LABELS, REFUSED):
            errors.append(f"line {number}: unknown label")
        elif label == "near_match" and reason not in judgments.NEAR_MATCH_REASONS:
            errors.append(f"line {number}: a near_match needs a near_match_reason")
        elif label != "near_match" and reason is not None:
            errors.append(f"line {number}: only a near_match has a near_match_reason")
    if errors:
        raise ValueError("; ".join(errors))
    return [{**answer, **marks} for answer in answers]


def refused_ids(record: list[dict]) -> set[str]:
    """Return the ids of the pairs that the judge refused."""
    return {row["pair_id"] for row in record if row["label"] == REFUSED}


def keep(first: list[dict], second: list[dict]) -> tuple[list[str], list, list]:
    """Return the ids that neither judge refused, and both judges' answers for them."""
    ids = {row["pair_id"] for row in first}
    if ids != {row["pair_id"] for row in second}:
        raise ValueError("the two records do not have the same pairs")
    kept = ids - refused_ids(first) - refused_ids(second)
    answers = [
        [
            {name: row[name] for name in sheet.ANSWER_FIELDS}
            for row in record
            if row["pair_id"] in kept
        ]
        for record in (first, second)
    ]
    return sorted(kept), *answers


def write_record(args: argparse.Namespace) -> list[str]:
    """Write one judge's record and return the lines to print."""
    marks = {
        "judge_id": args.judge_id,
        "model_id": args.model_id,
        "prompt_sha256": sheet.hash_prompt(args.prompt),
        "date": datetime.date.fromisoformat(args.date).isoformat(),
    }
    answers = sheet.read_rows(args.answers, sheet.ANSWER_FIELDS)
    rows = make_record(sheet.load_pairs(args.pairs), answers, marks)
    count = pair_loop.write_pairs(rows, args.out)
    return [f"refused: {len(refused_ids(rows))}", f"OK: {count} pairs"]


def write_kept(args: argparse.Namespace) -> list[str]:
    """Write the ids and the answers that are kept, and return the lines to print."""
    first = sheet.read_rows(args.first, RECORD_FIELDS)
    second = sheet.read_rows(args.second, RECORD_FIELDS)
    ids, first_answers, second_answers = keep(first, second)
    pair_loop.refuse_existing(args.out_ids, args.out_first, args.out_second)
    with open(args.out_ids, "x", encoding="utf-8", newline="") as out:
        out.writelines(f"{pair_id}\n" for pair_id in ids)
    pair_loop.write_pairs(first_answers, args.out_first)
    pair_loop.write_pairs(second_answers, args.out_second)
    return [
        f"refused by the first judge: {len(refused_ids(first))}",
        f"refused by the second judge: {len(refused_ids(second))}",
        f"left out for both: {len(first) - len(ids)}",
        f"OK: {len(ids)} pairs",
    ]


def main(argv: list[str] | None = None) -> int:
    """Run one of the two steps. Exit 0 when it has written, 1 with the error."""
    parser = argparse.ArgumentParser(description="Keep the records of the judges.")
    steps = parser.add_subparsers(dest="step", required=True)
    write = steps.add_parser("write", help="write the record of one judge")
    for name in ("pairs", "answers", "judge-id", "model-id", "prompt", "date", "out"):
        write.add_argument(f"--{name}", required=True)
    left = steps.add_parser("keep", help="leave out the pairs that a judge refused")
    for name in ("first", "second", "out-ids", "out-first", "out-second"):
        left.add_argument(f"--{name}", required=True)
    args = parser.parse_args(argv)
    try:
        lines = write_record(args) if args.step == "write" else write_kept(args)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
