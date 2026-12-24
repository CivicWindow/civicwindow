"""The blind judging sheet: made from the pairs, then joined with a judge's answers.

Standard library only. A judge sees an interest description, a municipality and a
record text, in a seeded order. The sheet holds no link, label or score.

    python -m ml.evaluation.relevance.sheet make --pairs PAIRS --seed 1 --out SHEET
        [--ids FILE]
    python -m ml.evaluation.relevance.sheet join --pairs PAIRS --answers ANSWERS
        --judge-id NAME --prompt PROMPT --out JUDGMENTS [--ids FILE]

PAIRS is a file as pair_loop.write_pairs() writes it. An answer line holds pair_id,
label and near_match_reason. --ids names a file with one pair_id a line, for a review
batch; both steps get the same one. The sheet shows the pair_id, so a pair_id must
not tell how its pair was found.

Both steps refuse an --out inside the repository, because their files hold record texts.
"""

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from ml.evaluation.relevance import judgments, pair_loop

PAIR_FIELDS = ("pair_id", *judgments.SHOWN_FIELDS)
SHEET_FIELDS = ("pair_id", "interest_text", "municipality", "record_text")
ANSWER_FIELDS = ("pair_id", "label", "near_match_reason")
REPO_ROOT = Path(__file__).resolve().parents[3]
# Fills a pair up to a judgment line, so that judgments.parse() can check it.
STAND_IN = {
    "label": "irrelevant",
    "near_match_reason": None,
    "judge_id": "stand-in",
    "prompt_sha256": "0" * 64,
}


def refuse_repo_path(out: str | Path) -> None:
    """Refuse an output inside the repository: the file would hold record texts."""
    if Path(out).resolve().is_relative_to(REPO_ROOT):
        raise ValueError("--out is inside the repository, and the file holds titles")


def read_rows(path: str | Path, fields: tuple[str, ...]) -> list[dict]:
    """Return the rows of a JSON-lines file with exactly ``fields``, an id first."""
    lines = Path(path).read_text(encoding="utf-8").split("\n")
    if lines[-1] == "":
        lines.pop()
    rows, errors = [], []
    for number, line in enumerate(lines, start=1):
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            errors.append(f"line {number}: not valid JSON")
            continue
        if not isinstance(row, dict) or set(row) != set(fields):
            errors.append(f"line {number}: the fields must be {', '.join(fields)}")
        elif not isinstance(row[fields[0]], str):
            errors.append(f"line {number}: {fields[0]} must be a string")
        else:
            rows.append(row)
    if not lines:
        errors.append("the file has no line")
    if errors:
        raise ValueError(f"{Path(path).name}: " + "; ".join(errors))
    return rows


def read_ids(path: str | Path) -> list[str]:
    """Return the pair ids of a file with one id a line."""
    lines = Path(path).read_text(encoding="utf-8").split("\n")
    ids = [line for line in lines if line]
    if not ids:
        raise ValueError(f"{Path(path).name}: the file has no pair_id")
    return ids


def hash_prompt(path: str | Path) -> str:
    """Return the sha256 of the prompt file's bytes; refuse an empty file."""
    raw = Path(path).read_bytes()
    if not raw.strip():
        raise ValueError(f"{Path(path).name}: the prompt is empty")
    return hashlib.sha256(raw).hexdigest()


def _check(rows: list[dict]) -> None:
    errors = judgments.parse("".join(json.dumps(row) + "\n" for row in rows))[1]
    if errors:
        raise ValueError("; ".join(errors))


def load_pairs(path: str | Path) -> list[dict]:
    """Return the pairs of a pairs file, checked by the rules of a judgment file."""
    pairs = read_rows(path, PAIR_FIELDS)
    _check([{**pair, **STAND_IN} for pair in pairs])
    return pairs


def _id_errors(given: list[str], known: set[str]) -> list[str]:
    counts = Counter(given)
    errors = [f"{name}: given twice" for name, count in counts.items() if count > 1]
    errors.extend(f"{name}: unknown pair_id" for name in counts if name not in known)
    return errors


def pick(pairs: list[dict], ids: list[str] | None = None) -> list[dict]:
    """Return the pairs that ``ids`` names, or every pair when there is no list."""
    if ids is None:
        return pairs
    errors = _id_errors(ids, {pair["pair_id"] for pair in pairs})
    if errors:
        raise ValueError("; ".join(errors))
    wanted = set(ids)
    return [pair for pair in pairs if pair["pair_id"] in wanted]


def make_sheet(pairs: list[dict], seed: int) -> list[dict]:
    """Return the rows that a judge sees, in an order set by the seed and the ids."""
    ordered = sorted(
        pairs, key=lambda pair: judgments.seeded_key(seed, "sheet", pair["pair_id"])
    )
    return [{name: pair[name] for name in SHEET_FIELDS} for pair in ordered]


def join_answers(
    pairs: list[dict], answers: list[dict], judge_id: str, prompt_sha256: str
) -> list[dict]:
    """Return one judgment line for each answer, in the order of the answers.

    Every pair needs exactly one answer. ``judgments.parse`` checks the lines, so a
    line number in its message is the answer's line number too.
    """
    by_id = {pair["pair_id"]: pair for pair in pairs}
    given = [answer["pair_id"] for answer in answers]
    errors = _id_errors(given, set(by_id))
    errors.extend(f"{name}: no answer" for name in by_id if name not in given)
    if errors:
        raise ValueError("; ".join(errors))
    marks = {"judge_id": judge_id, "prompt_sha256": prompt_sha256}
    rows = [{**by_id[answer["pair_id"]], **answer, **marks} for answer in answers]
    _check(rows)
    return rows


def main(argv: list[str] | None = None) -> int:
    """Make a sheet or join its answers. Exit 0 when written, 1 with the errors."""
    parser = argparse.ArgumentParser(description="Make or join a blind judging sheet.")
    steps = parser.add_subparsers(dest="step", required=True)
    make = steps.add_parser("make", help="write the sheet that a judge sees")
    join = steps.add_parser("join", help="write the judgment file from the answers")
    for step in (make, join):
        step.add_argument("--pairs", required=True)
        step.add_argument(
            "--ids", type=judgments.given_path, help="a file with one pair_id a line"
        )
        step.add_argument("--out", required=True)
    make.add_argument("--seed", type=int, required=True)
    join.add_argument("--answers", required=True)
    join.add_argument("--judge-id", required=True)
    join.add_argument("--prompt", required=True)
    args = parser.parse_args(argv)
    try:
        refuse_repo_path(args.out)
        ids = read_ids(args.ids) if args.ids else None
        pairs = pick(load_pairs(args.pairs), ids)
        if args.step == "make":
            rows = make_sheet(pairs, args.seed)
        else:
            answers = read_rows(args.answers, ANSWER_FIELDS)
            prompt_sha256 = hash_prompt(args.prompt)
            rows = join_answers(pairs, answers, args.judge_id, prompt_sha256)
        count = pair_loop.write_pairs(rows, args.out)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    print(f"OK: {count} pairs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
