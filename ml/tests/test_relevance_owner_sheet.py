"""Tests of the owner's sheet, on made-up pairs only."""

import csv
import io

import pytest

from ml.evaluation.relevance import judgments, owner_sheet, pair_loop, sheet

MARK = "Madeupword"


def judged(number, judge_id, label="relevant"):
    """Return one made-up judgment line."""
    return {
        "pair_id": f"p{number:02d}",
        "interest_id": "i",
        "interest_text": "made-up interest",
        "municipality": "seattle",
        "source_id": f"seattle-{number}",
        "source_link": f"https://example.invalid/{number}",
        "record_text": f"{MARK} plan {number}",
        "label": label,
        "near_match_reason": "wrong_place" if label == "near_match" else None,
        "judge_id": judge_id,
        "prompt_sha256": "a" * 64,
    }


FIRST = [judged(n, "judge_1") for n in range(20)]
BATCH = judgments.draw_ids(FIRST, 6, 51)
# The two judges differ on one pair of the batch and on one outside it.
INSIDE = BATCH[0]
OUTSIDE = next(p["pair_id"] for p in FIRST if p["pair_id"] not in BATCH)
DISPUTED = (INSIDE, OUTSIDE)
SECOND = [
    judged(n, "judge_2", "near_match" if p["pair_id"] in DISPUTED else "relevant")
    for n, p in enumerate(FIRST)
]


@pytest.fixture
def folder(tmp_path):
    """Write the files of the two judges."""
    pair_loop.write_pairs(FIRST, tmp_path / "first.jsonl")
    pair_loop.write_pairs(SECOND, tmp_path / "second.jsonl")
    return tmp_path


def make(folder):
    """Run the first step; return its exit code."""
    argv = ["make", "--batch-size", "6", "--batch-seed", "51"]
    argv += ["--judgments", str(folder / "first.jsonl")]
    argv += ["--second", str(folder / "second.jsonl")]
    argv += ["--out-ids", str(folder / "ids.txt"), "--out", str(folder / "sheet.csv")]
    return owner_sheet.main(argv)


def read_csv(path):
    """Return the lines of a CSV file."""
    text = path.read_bytes().decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text, newline="")))


def fill(folder, typed):
    """Fill the sheet, relevant but for the pairs in ``typed``; return its path."""
    header, *rows = read_csv(folder / "sheet.csv")
    path = folder / "filled.csv"
    with path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out)
        writer.writerow([*header, "", ""])
        for row in rows:
            writer.writerow([*row[:5], *typed.get(row[1], ("Relevant ", "", "", " "))])
    return str(path)


# Fails on: a group left out, a pair shown twice, or a sheet that tells them apart.
def test_the_sheet_mixes_both_groups_and_shows_no_label(folder, capsys):
    """Check the columns, the ids, the seeded order, the empty cells and the counts."""
    assert make(folder) == 0
    wanted = sorted([*BATCH, OUTSIDE])
    assert (folder / "ids.txt").read_text("utf-8").split() == wanted
    header, *rows = read_csv(folder / "sheet.csv")
    fields = ["pair_id", "interest_text", "municipality", "record_text"]
    assert header == ["number", *fields, "label", "near_match_reason"]
    order = [row["pair_id"] for row in sheet.make_sheet(FIRST, 51)]
    assert [row[1] for row in rows] == [name for name in order if name in wanted]
    assert all(row[5:] == ["", ""] for row in rows)
    assert capsys.readouterr().out.splitlines() == [
        "random batch: 6",
        "disagreements: 2",
        "in both groups: 1",
        "OK: 7 pairs",
    ]


# Fails on: the spelling of a person, a short line or blank extra cells refused.
def test_a_filled_sheet_becomes_a_judgment_file(folder):
    """Check the way from the sheet to the file that the ranking reads."""
    make(folder)
    typed = {OUTSIDE: ("Near match", "Wrong place"), INSIDE: ("irrelevant",)}
    answers = str(folder / "answers.jsonl")
    argv = ["read", "--sheet", fill(folder, typed), "--out", answers]
    assert owner_sheet.main(argv) == 0
    pairs = [{name: row[name] for name in sheet.PAIR_FIELDS} for row in FIRST]
    pair_loop.write_pairs(pairs, folder / "pairs.jsonl")
    (folder / "prompt.txt").write_bytes(b"made up")
    argv = ["join", "--pairs", str(folder / "pairs.jsonl"), "--answers", answers]
    argv += ["--ids", str(folder / "ids.txt"), "--judge-id", "owner"]
    argv += ["--prompt", str(folder / "prompt.txt")]
    assert sheet.main([*argv, "--out", str(folder / "owner.jsonl")]) == 0
    rows = judgments.load(folder / "owner.jsonl")
    labels = {row["pair_id"]: row["label"] for row in rows}
    assert labels.pop(OUTSIDE) == "near_match"
    assert labels.pop(INSIDE) == "irrelevant"
    assert list(labels.values()) == ["relevant"] * 5


# Fails on: an answer dropped or guessed, or a text of the sheet in the message.
@pytest.mark.parametrize(
    ("cells", "message"),
    [
        (("relevant", "", MARK), "text outside the columns of the sheet"),
        (("", ""), "the label or its reason is missing or unknown"),
        ((MARK, ""), "the label or its reason is missing or unknown"),
        (("near_match", ""), "the label or its reason is missing or unknown"),
        (("relevant", "wrong_place"), "the label or its reason is missing or unknown"),
    ],
    ids=["text-beside", "no-label", "unknown-label", "no-reason", "reason-too-many"],
)
def test_a_bad_answer_is_refused_by_its_line(folder, capsys, cells, message):
    """Check one bad answer in the first pair of the sheet."""
    make(folder)
    first = read_csv(folder / "sheet.csv")[1][1]
    out = folder / "answers.jsonl"
    argv = ["read", "--sheet", fill(folder, {first: cells}), "--out", str(out)]
    assert owner_sheet.main(argv) == 1
    error = capsys.readouterr().err
    assert f"line 2: {message}" in error
    assert MARK.lower() not in error.lower()
    assert not out.exists()


# Fails on: another file read as the sheet.
def test_a_file_with_other_columns_is_refused(folder, capsys):
    """Check the list of ids in place of the sheet."""
    make(folder)
    argv = ["read", "--sheet", str(folder / "ids.txt")]
    assert owner_sheet.main([*argv, "--out", str(folder / "answers.jsonl")]) == 1
    assert "the first columns must be number, pair_id" in capsys.readouterr().err


# Fails on: the sheet, which holds titles, written into the repository.
def test_the_sheet_is_refused_inside_the_repository(folder, monkeypatch, capsys):
    """Check the refusal, with the test's own folder in place of the repository."""
    monkeypatch.setattr(sheet, "REPO_ROOT", folder.resolve())
    assert make(folder) == 1
    assert "inside the repository" in capsys.readouterr().err
    assert not (folder / "sheet.csv").exists()
    assert not (folder / "ids.txt").exists()


# Fails on: the list of ids written before the sheet is found to be there already.
def test_no_list_of_ids_is_written_beside_an_old_sheet(folder, capsys):
    """Check that a sheet that exists stops the command before the first output."""
    (folder / "sheet.csv").write_bytes(b"made up")
    assert make(folder) == 1
    assert not (folder / "ids.txt").exists()
    assert (folder / "sheet.csv").read_bytes() == b"made up"
    assert "sheet.csv exists already" in capsys.readouterr().err
