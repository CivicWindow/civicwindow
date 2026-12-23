"""The command that writes the pairs, on made-up records only."""

import json
import re
from collections import Counter

import pytest

from ml.evaluation.relevance import interests, make_pairs, rank, sheet

GUID = "0123abcd-4567-89ef-0123-456789abcdef"
NAMES = [name for name, _ in interests.as_pairs()]


def record(number, **changes):
    """Return one made-up corpus row; ``changes`` replaces fields."""
    row = {
        "client": "madison",
        "id": f"madison-{number}",
        "title": f"Made-up title {number}",
        "MatterId": number,
        "MatterGuid": GUID,
    }
    return {**row, **changes}


def picks(numbers):
    """Return a list file's rows: the same records for every interest."""
    return [
        {"interest_id": name, "source_id": f"madison-{number}"}
        for name in NAMES
        for number in numbers
    ]


RECORDS = [record(number) for number in range(1, 31)]
TOP = picks(range(1, 8))
# Record 5 is one of the five top records, so the near ones are 6 to 9.
NEAR = picks(range(5, 15))
BAD_INPUTS = {
    "a short list": ({"near": picks(range(5, 9))}, "i01: 3 of 4 near records"),
    "an unknown interest": (
        {"top": [dict(TOP[0], interest_id="i99"), *TOP]},
        "top.jsonl: line 1: unknown interest_id",
    ),
    "an unknown record": (
        {"near": [dict(TOP[0], source_id="madison-99"), *NEAR]},
        "near.jsonl: line 1: unknown source_id",
    ),
    "a record id that is no text": (
        {"top": [dict(TOP[0], source_id=["madison-1"]), *TOP]},
        "top.jsonl: line 1: unknown source_id",
    ),
    "another field": (
        {"top": [dict(TOP[0], score=0.5), *TOP]},
        "line 1: the fields must be interest_id, source_id",
    ),
    "a record twice": (
        {"corpus": [*RECORDS, RECORDS[0]]},
        "corpus: duplicate id madison-1",
    ),
    "a bad guid": (
        {"corpus": [record(1, MatterGuid="x"), *RECORDS[1:]]},
        "MatterGuid is not a 36-character GUID",
    ),
}


@pytest.fixture
def run(tmp_path):
    """Return a function that writes the inputs and runs the command."""

    def put(name, rows):
        path = tmp_path / name
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), "utf-8")
        return str(path)

    def runner(*, corpus=RECORDS, top=TOP, near=NEAR, seed=1, name="pairs.jsonl"):
        out = tmp_path / name
        argv = ["--corpus", put("corpus.jsonl", corpus), "--top", put("top.jsonl", top)]
        argv += ["--near", put("near.jsonl", near), "--seed", str(seed)]
        return make_pairs.main([*argv, "--out", str(out)]), out

    return runner


# Fails on: a kind of record left out, a record used twice, or a file not to be judged.
def test_the_file_follows_the_plan(run, capsys):
    """Check 12 records for each interest, the listed ones among them."""
    code, out = run()
    assert code == 0
    rows = sheet.load_pairs(out)
    planned = {name: default for name, _, default in rank.PROPOSED}
    per_interest = planned["pairs_per_interest"]
    assert Counter(row["interest_id"] for row in rows) == dict.fromkeys(
        NAMES, per_interest
    )
    listed = {f"madison-{number}" for number in range(1, 10)}
    for name in NAMES:
        assert listed <= {r["source_id"] for r in rows if r["interest_id"] == name}
    printed = capsys.readouterr().out.splitlines()
    assert printed == ["interest format: provisional", "OK: 180 pairs"]


# Fails on: an id or an order that changes with the way a pair was found.
def test_neither_the_id_nor_the_order_tells_how_a_pair_was_found(run):
    """Check the same records found in other ways give the same bytes."""
    _, first = run()
    top, near = picks([9, 8, 7, 6, 1]), picks([2, 3, 4, 5])
    _, other = run(top=top, near=near, name="other.jsonl")
    assert other.read_bytes() == first.read_bytes()
    ids = [row["pair_id"] for row in sheet.load_pairs(first)]
    assert ids == sorted(ids)
    assert all(re.fullmatch("p[0-9a-f]{12}", name) for name in ids)


# Fails on: random records that depend on the corpus order, or not on the seed.
def test_the_seed_sets_the_random_records(run):
    """Check the seed alone changes the records that are drawn."""
    _, first = run()
    _, turned = run(corpus=RECORDS[::-1], name="turned.jsonl")
    _, other = run(seed=2, name="other.jsonl")
    assert turned.read_bytes() == first.read_bytes()
    assert other.read_bytes() != first.read_bytes()


# Fails on: a record without a title that is paired, or left out without a word.
def test_a_record_without_a_title_is_left_out_and_counted(run, capsys):
    """Check the next record of the list takes its place."""
    code, out = run(corpus=[record(1, title=None), *RECORDS[1:]])
    assert code == 0
    assert "madison-1" not in {row["source_id"] for row in sheet.load_pairs(out)}
    assert "left out, title is missing: " in capsys.readouterr().out


# Fails on: a file written from inputs that do not fit.
@pytest.mark.parametrize("case", sorted(BAD_INPUTS))
def test_bad_inputs_write_no_file(run, capsys, case):
    """Check each bad input exits 1, names its fault and writes nothing."""
    inputs, message = BAD_INPUTS[case]
    code, out = run(**inputs)
    assert code == 1
    assert message in capsys.readouterr().err
    assert not out.exists()


# Fails on: a second run that writes over the first.
def test_an_existing_file_is_left_as_it_was(run, tmp_path):
    """Check the command exits 1 and changes nothing when its output exists."""
    (tmp_path / "pairs.jsonl").write_bytes(b"first")
    code, out = run()
    assert code == 1
    assert out.read_bytes() == b"first"


# Fails on: the pairs file, which holds titles, written into the repository.
def test_an_out_inside_the_repository_is_refused(run, tmp_path, monkeypatch, capsys):
    """Check the refusal, with the test's own folder in place of the repository."""
    monkeypatch.setattr(sheet, "REPO_ROOT", tmp_path.resolve())
    code, out = run()
    assert code == 1
    assert "inside the repository" in capsys.readouterr().err
    assert not out.exists()
