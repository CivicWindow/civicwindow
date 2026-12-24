"""The blind judging sheet. Synthetic data only."""

import hashlib
import json
from pathlib import Path

import pytest

from ml.evaluation.relevance import judgments, sheet

EXAMPLES = Path(__file__).resolve().parents[1] / "datasets" / "relevance" / "examples"
PRIMARY = judgments.load(EXAMPLES / "valid.jsonl")
# The line end shows that the file's bytes are hashed, not its text.
PROMPT = b"Give one label.\r\n"


def cut(rows, fields):
    """Return the rows with the named fields only."""
    return [{name: row[name] for name in fields} for row in rows]


def read(path):
    """Return the rows of a JSON-lines file."""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


PAIRS = cut(PRIMARY, sheet.PAIR_FIELDS)
ANSWERS = cut(PRIMARY, sheet.ANSWER_FIELDS)
FIRST, LAST = PAIRS[0]["pair_id"], PAIRS[-1]["pair_id"]
BAD_ANSWERS = {
    "missing": (ANSWERS[:-1], f"{LAST}: no answer"),
    "unknown": ([*ANSWERS, dict(ANSWERS[0], pair_id="p999")], "p999: unknown pair_id"),
    "repeated": ([*ANSWERS, ANSWERS[0]], f"{FIRST}: given twice"),
    "bad label": (
        [dict(ANSWERS[0], label="maybe", near_match_reason=None), *ANSWERS[1:]],
        "line 1: label is not one of",
    ),
    "no reason": (
        [dict(ANSWERS[0], label="near_match", near_match_reason=None), *ANSWERS[1:]],
        "line 1: a near_match needs a near_match_reason",
    ),
    "extra field": (
        [dict(ANSWERS[0], score=0.5), *ANSWERS[1:]],
        "line 1: the fields must be pair_id, label, near_match_reason",
    ),
    "id not text": (
        [dict(ANSWERS[0], pair_id=1), *ANSWERS[1:]],
        "line 1: pair_id must be a string",
    ),
}
BAD_INPUTS = {
    "a pair with a label": ({"pairs": PRIMARY}, "line 1: the fields must be pair_id"),
    "a pair twice": ({"pairs": [*PAIRS, PAIRS[0]]}, f"{FIRST}: duplicate pair_id"),
    "an unknown id": ({"ids": ["p999"]}, "p999: unknown pair_id"),
    "an id twice": ({"ids": [FIRST, FIRST]}, f"{FIRST}: given twice"),
    "an empty id list": ({"ids": []}, "the file has no pair_id"),
}


@pytest.fixture
def run(tmp_path):
    """Return a function that writes the inputs and runs one step."""

    def put(name, rows):
        path = tmp_path / name
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), "utf-8")
        return str(path)

    def runner(step, *, pairs=PAIRS, answers=ANSWERS, ids=None):
        out = tmp_path / "out.jsonl"
        argv = [step, "--pairs", put("pairs.jsonl", pairs), "--out", str(out)]
        if ids is not None:
            listed = tmp_path / "ids.txt"
            listed.write_text("".join(f"{name}\n" for name in ids), "utf-8")
            argv += ["--ids", str(listed)]
        if step == "make":
            argv += ["--seed", "1"]
        else:
            prompt = tmp_path / "prompt.txt"
            prompt.write_bytes(PROMPT)
            argv += ["--answers", put("answers.jsonl", answers)]
            argv += ["--judge-id", "synthetic-judge-x", "--prompt", str(prompt)]
        return sheet.main(argv), out

    return runner


# Fails on: a field that tells the judge more than the pair's text.
def test_the_sheet_holds_the_four_shown_fields_only(run):
    """Check the sheet has every pair once, with the four fields spelled out."""
    code, out = run("make")
    rows = read(out)
    assert code == 0
    assert len(rows) == len(PAIRS)
    fields = {"pair_id", "interest_text", "municipality", "record_text"}
    assert all(set(row) == fields for row in rows)
    texts = {row["pair_id"]: row["record_text"] for row in rows}
    assert texts == {pair["pair_id"]: pair["record_text"] for pair in PAIRS}


# Fails on: an order taken from the file, or one that the seed does not set.
def test_the_order_comes_from_the_seed():
    """Check the order depends on the seed and the ids, not on the file's order."""
    first = sheet.make_sheet(PAIRS, 1)
    assert sheet.make_sheet(PAIRS[::-1], 1) == first
    assert any(sheet.make_sheet(PAIRS, seed) != first for seed in range(2, 8))


# Fails on: a list that is not used, or used in one step only.
def test_an_id_list_cuts_both_steps(run):
    """Check a sheet and a join for two listed pairs hold these two only."""
    ids = [LAST, FIRST]
    code, out = run("make", ids=ids)
    assert code == 0
    assert {row["pair_id"] for row in read(out)} == set(ids)
    out.unlink()
    code, out = run("join", ids=ids, answers=[ANSWERS[-1], ANSWERS[0]])
    assert code == 0
    assert [row["pair_id"] for row in judgments.load(out)] == ids


# Fails on: a judgment file that the checker refuses, or another prompt hash.
def test_a_join_gives_a_file_the_checker_takes(run):
    """Check the joined file holds the pairs, the answers, the judge and the prompt."""
    code, out = run("join")
    assert code == 0
    digest = hashlib.sha256(PROMPT).hexdigest()
    marks = {"judge_id": "synthetic-judge-x", "prompt_sha256": digest}
    assert judgments.load(out) == [{**pair, **marks} for pair in PRIMARY]


# Fails on: a join that writes a file from answers that do not fit the pairs.
@pytest.mark.parametrize("case", sorted(BAD_ANSWERS))
def test_bad_answers_write_no_file(run, capsys, case):
    """Check each bad answer file exits 1, names its fault and writes nothing."""
    answers, message = BAD_ANSWERS[case]
    code, out = run("join", answers=answers)
    assert code == 1
    assert message in capsys.readouterr().err
    assert not out.exists()


# Fails on: a step that goes on with bad pairs or a bad id list.
@pytest.mark.parametrize("step", ["make", "join"])
@pytest.mark.parametrize("case", sorted(BAD_INPUTS))
def test_bad_pairs_or_ids_write_no_file(run, capsys, step, case):
    """Check each bad pairs file or id list exits 1 in both steps."""
    inputs, message = BAD_INPUTS[case]
    code, out = run(step, **inputs)
    assert code == 1
    assert message in capsys.readouterr().err
    assert not out.exists()


# Fails on: an empty path, as from an unset variable, taken as no list.
@pytest.mark.parametrize("step", ["make", "join"])
def test_an_empty_ids_path_is_refused(tmp_path, capsys, step):
    """Check that an empty --ids stops both steps before they take every pair."""
    out = tmp_path / "out.jsonl"
    argv = [step, "--pairs", "pairs.jsonl", "--ids", "", "--out", str(out)]
    with pytest.raises(SystemExit) as stopped:
        sheet.main(argv)
    assert stopped.value.code == 2
    assert "--ids: the path is empty" in capsys.readouterr().err
    assert not out.exists()


# Fails on: a second run that writes over the first.
@pytest.mark.parametrize("step", ["make", "join"])
def test_an_existing_file_is_left_as_it_was(run, tmp_path, step):
    """Check a step exits 1 and changes nothing when its output exists."""
    (tmp_path / "out.jsonl").write_bytes(b"first")
    code, out = run(step)
    assert code == 1
    assert out.read_bytes() == b"first"


# Fails on: the hash of an empty file in a judgment file.
def test_an_empty_prompt_is_refused(tmp_path):
    """Check an empty prompt file gives no hash."""
    path = tmp_path / "prompt.txt"
    path.write_bytes(b"\n")
    with pytest.raises(ValueError, match="the prompt is empty"):
        sheet.hash_prompt(path)


# Fails on: a file with record texts written into the repository.
@pytest.mark.parametrize("step", ["make", "join"])
def test_an_out_inside_the_repository_is_refused(
    run, tmp_path, monkeypatch, capsys, step
):
    """Check both steps, with the test's own folder in place of the repository."""
    assert (sheet.REPO_ROOT / "ml" / "evaluation" / "relevance").is_dir()
    monkeypatch.setattr(sheet, "REPO_ROOT", tmp_path.resolve())
    code, out = run(step)
    assert code == 1
    assert "inside the repository" in capsys.readouterr().err
    assert not out.exists()
