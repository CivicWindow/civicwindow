"""The owner's sheet: a random batch and every disagreement, with no label on it.

    python -m ml.evaluation.relevance.owner_sheet make --judgments PRIMARY
        --second SECOND --batch-size N --batch-seed S --out-ids IDS --out SHEET
    python -m ml.evaluation.relevance.owner_sheet read --sheet FILLED --out ANSWERS

``make`` draws N pairs by the seed, stratified by the first judge's label
(``ranking.owner_groups``), and adds every pair that the two judges labelled
differently. The sheet has each pair once, in a seeded order, and does not say how it
got there, because that would tell something about the judges' labels. It is a CSV file
with two empty columns, label and near_match_reason. An --out inside the repository is
refused, because the sheet holds record texts.

``read`` writes the answers of the filled sheet. ``sheet join`` takes them, with IDS for
--ids. Text beside the columns is refused, because it may be a part of an answer. A
message gives a line number and never a text of the sheet.
"""

import argparse
import csv
import io
import itertools
import sys
from pathlib import Path

from ml.evaluation.relevance import judgments, pair_loop, ranking, sheet

COLUMNS = ("number", *sheet.SHEET_FIELDS, "label", "near_match_reason")


def choose(
    primary: list[dict], second: list[dict], size: int, seed: int
) -> tuple[list[dict], list[str]]:
    """Return what the sheet shows, in a seeded order, and the lines to print."""
    errors = judgments.second_errors(primary, second)
    if errors:
        raise ValueError("; ".join(errors))
    batch, disputed = ranking.owner_groups(primary, second, size, seed)
    ids = sorted({*batch, *disputed})
    lines = [
        f"random batch: {len(batch)}",
        f"disagreements: {len(disputed)}",
        f"in both groups: {len(set(batch) & set(disputed))}",
        f"OK: {len(ids)} pairs",
    ]
    return sheet.make_sheet(sheet.pick(primary, ids), seed), lines


def write_sheet(shown: list[dict], ids_path: str, path: str) -> None:
    """Write the ids, sorted, and the sheet with two empty cells for each pair."""
    pair_loop.refuse_existing(ids_path, path)
    with open(ids_path, "x", encoding="utf-8", newline="") as out:
        out.writelines(f"{name}\n" for name in sorted(row["pair_id"] for row in shown))
    # The mark at the start tells a spreadsheet program that the file is UTF-8.
    with open(path, "x", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(COLUMNS)
        for number, row in enumerate(shown, start=1):
            writer.writerow([number, *row.values(), "", ""])


def _word(cell: str) -> str:
    """Return a typed cell in the form of the labels: "Near match " is near_match."""
    return "_".join(cell.lower().split())


def read_answers(path: str | Path) -> list[dict]:
    """Return the answers of the filled sheet, one for each line with text."""
    text = Path(path).read_bytes().decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text, newline=""))
    width = len(COLUMNS)
    answers, errors = [], []
    try:
        if tuple(next(reader, ()))[:width] != COLUMNS:
            raise ValueError(f"the first columns must be {', '.join(COLUMNS)}")
        for cells in reader:
            if not any(cell.strip() for cell in cells):
                continue
            where = f"line {reader.line_num}"
            if any(cell.strip() for cell in cells[width:]):
                errors.append(f"{where}: text outside the columns of the sheet")
            row = dict(itertools.zip_longest(COLUMNS, cells[:width], fillvalue=""))
            pair_id = row["pair_id"].strip()
            label = _word(row["label"])
            reason = _word(row["near_match_reason"]) or None
            wanted = judgments.NEAR_MATCH_REASONS if label == "near_match" else (None,)
            if label not in judgments.LABELS or reason not in wanted:
                errors.append(f"{where}: the label or its reason is missing or unknown")
            answers.append(
                {"pair_id": pair_id, "label": label, "near_match_reason": reason}
            )
    except csv.Error:
        errors.append(f"line {reader.line_num}: not valid CSV")
    if errors:
        raise ValueError("; ".join(errors))
    return answers


def main(argv: list[str] | None = None) -> int:
    """Make the sheet or read the filled one. Exit 0 when written, 1 with the error."""
    parser = argparse.ArgumentParser(description="Make or read the owner's sheet.")
    steps = parser.add_subparsers(dest="step", required=True)
    make = steps.add_parser("make", help="write the sheet and the list of its ids")
    for name in ("judgments", "second", "out-ids", "out"):
        make.add_argument(f"--{name}", required=True)
    for name in ("batch-size", "batch-seed"):
        make.add_argument(f"--{name}", type=int, required=True)
    read = steps.add_parser("read", help="write the answers of the filled sheet")
    for name in ("sheet", "out"):
        read.add_argument(f"--{name}", required=True)
    args = parser.parse_args(argv)
    try:
        if args.step == "make":
            sheet.refuse_repo_path(args.out)
            shown, lines = choose(
                judgments.load(args.judgments),
                judgments.load(args.second),
                args.batch_size,
                args.batch_seed,
            )
            write_sheet(shown, args.out_ids, args.out)
        else:
            count = pair_loop.write_pairs(read_answers(args.sheet), args.out)
            lines = [f"OK: {count} answers"]
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
