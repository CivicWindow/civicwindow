"""Tests of the public pairs file and the judge's record, on made-up records only."""

import json

import pytest

from ml.evaluation.relevance import (
    interests,
    judge_record,
    make_pairs,
    pair_loop,
    public_pairs,
    sheet,
)

CORPUS = {
    f"seattle-{n}": {
        "client": "seattle",
        "id": f"seattle-{n}",
        "title": f"Madeupword plan {n}",
        "MatterId": n,
        "MatterGuid": f"00000000-0000-0000-0000-{n:012d}",
    }
    for n in range(1, 11)
}
# 15 interests with 10 records each: 150 pairs, the smallest set that is allowed.
PAIRS, _ = pair_loop.build_pairs(
    interests.as_pairs(),
    CORPUS.values(),
    pairs_per_interest=10,
    pair_id=make_pairs.pair_id,
)


def judged(judge_id, near=30):
    """Return a judgment line for each pair; the first ``near`` are near-matches."""
    lines = []
    for number, pair in enumerate(PAIRS):
        is_near = number < near
        lines.append(
            {
                **pair,
                "label": "near_match" if is_near else "irrelevant",
                "near_match_reason": "wrong_place" if is_near else None,
                "judge_id": judge_id,
                "prompt_sha256": "a" * 64,
            }
        )
    return lines


def write(path, rows):
    """Write the rows as JSON lines and return the path as text."""
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), "utf-8")
    return str(path)


@pytest.fixture
def public(tmp_path):
    """Return the path of a public file that the command has written."""
    first = write(tmp_path / "first.jsonl", judged("judge_1"))
    second = write(tmp_path / "second.jsonl", judged("judge_2"))
    out = tmp_path / "public.jsonl"
    argv = ["make", "--judgments", first, "--second", second, "--out", str(out)]
    assert public_pairs.main(argv) == 0
    return out


# Fails on: a title or an interest text in the public file, or a judge left out.
def test_the_public_file_holds_no_text(public):
    """Check the fields, the number of lines, and that no text is in the file."""
    text = public.read_text("utf-8")
    rows = [json.loads(line) for line in text.splitlines()]
    assert len(rows) == 300
    assert all(tuple(row) == public_pairs.PUBLIC_FIELDS for row in rows)
    assert "Madeupword" not in text
    assert interests.INTERESTS[0]["text"] not in text


# Fails on: a restored file that differs from what the judge was shown or answered.
def test_restore_gives_the_judgments_back(public, tmp_path):
    """Check that the restored lines equal the first ones, for the second judge."""
    corpus = write(tmp_path / "corpus.jsonl", CORPUS.values())
    out = tmp_path / "restored.jsonl"
    argv = ["restore", "--public", str(public), "--corpus", corpus]
    argv += ["--judge", "judge_2", "--out", str(out)]
    assert public_pairs.main(argv) == 0
    rows = [json.loads(line) for line in out.read_text("utf-8").splitlines()]
    expected = sorted(judged("judge_2"), key=lambda row: row["pair_id"])
    assert rows == expected


# Fails on: a file that carries another judge's mark, or too few near-matches.
@pytest.mark.parametrize(
    ("mark", "near", "message"),
    [("judge_3", 30, "must be judge_1"), ("judge_1", 29, "29 near-match pairs")],
)
def test_make_refuses_a_bad_set(mark, near, message):
    """Check the mark of the first judge and the number of near-matches."""
    with pytest.raises(ValueError, match=message):
        public_pairs.make_public(judged(mark, near), judged("judge_2"), [])


# Fails on: a public file that needs a second judge.
def test_make_needs_no_second_file(tmp_path):
    """Check the public file of one judge and of the owner's review."""
    first = write(tmp_path / "first.jsonl", judged("judge_1"))
    owner = write(tmp_path / "owner.jsonl", judged("owner")[:2])
    out = tmp_path / "public.jsonl"
    argv = ["make", "--judgments", first, "--review", owner, "--out", str(out)]
    assert public_pairs.main(argv) == 0
    rows = [json.loads(line) for line in out.read_text("utf-8").splitlines()]
    assert [row["judge_id"] for row in rows] == ["judge_1"] * 150 + ["owner"] * 2


# Fails on: an empty path, as from an unset variable, taken as no second judge.
def test_make_refuses_an_empty_second_path(tmp_path, capsys):
    """Check that an empty --second writes no public file."""
    first = write(tmp_path / "first.jsonl", judged("judge_1"))
    out = tmp_path / "public.jsonl"
    argv = ["make", "--judgments", first, "--second", "", "--out", str(out)]
    with pytest.raises(SystemExit) as stopped:
        public_pairs.main(argv)
    assert stopped.value.code == 2
    assert "--second: the path is empty" in capsys.readouterr().err
    assert not out.exists()


# Fails on: an empty path, as from an unset variable, taken as no review.
def test_make_refuses_an_empty_review_path(tmp_path, capsys):
    """Check that an empty --review writes no public file."""
    first = write(tmp_path / "first.jsonl", judged("judge_1"))
    out = tmp_path / "public.jsonl"
    argv = ["make", "--judgments", first, "--review", "", "--out", str(out)]
    with pytest.raises(SystemExit) as stopped:
        public_pairs.main(argv)
    assert stopped.value.code == 2
    assert "--review: the path is empty" in capsys.readouterr().err
    assert not out.exists()


# Fails on: a second judge's file taken without its checks.
def test_make_checks_a_second_file_that_is_given():
    """Check a second file that lacks one pair."""
    with pytest.raises(ValueError, match="not in the second file"):
        public_pairs.make_public(judged("judge_1"), judged("judge_2")[1:], [])


# Fails on: a pair restored with another link, or with a record that isn't there.
@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"source_link": "https://example.org/other"}, "another source_link"),
        ({"source_id": "seattle-99"}, "unknown interest_id or source_id"),
    ],
)
def test_restore_refuses_a_line_that_does_not_fit(change, message):
    """Check that the corpus and the public line have to agree."""
    line = {name: judged("judge_1")[0][name] for name in public_pairs.PUBLIC_FIELDS}
    with pytest.raises(ValueError, match=message):
        public_pairs.restore([{**line, **change}], CORPUS, "judge_1")


# Fails on: a file with titles written into the repository.
def test_restore_refuses_the_repository(public, tmp_path, monkeypatch, capsys):
    """Check the refusal, with the test's own folder in place of the repository."""
    monkeypatch.setattr(sheet, "REPO_ROOT", tmp_path.resolve())
    corpus = write(tmp_path / "corpus.jsonl", CORPUS.values())
    out = tmp_path / "restored.jsonl"
    argv = ["restore", "--public", str(public), "--corpus", corpus]
    argv += ["--judge", "judge_1", "--out", str(out)]
    assert public_pairs.main(argv) == 1
    assert "inside the repository" in capsys.readouterr().err
    assert not out.exists()


def answers():
    """Return one answer for each pair, all with the same label."""
    return [
        {"pair_id": p["pair_id"], "label": "irrelevant", "near_match_reason": None}
        for p in PAIRS
    ]


def write_record(tmp_path, judge_id, refused):
    """Run the first step for a judge that refuses one pair; return the path."""
    given = answers()
    given[refused]["label"] = "refused"
    prompt = tmp_path / "prompt.txt"
    prompt.write_bytes(b"made up")
    out = tmp_path / f"record_{judge_id}.jsonl"
    argv = ["write", "--pairs", write(tmp_path / "pairs.jsonl", PAIRS)]
    argv += ["--answers", write(tmp_path / f"answers_{judge_id}.jsonl", given)]
    argv += ["--judge-id", judge_id, "--model-id", "some-model"]
    argv += ["--prompt", str(prompt), "--date", "2026-12-24", "--out", str(out)]
    assert judge_record.main(argv) == 0
    return out


# Fails on: a refusal dropped or turned into a label, or a field left out.
def test_the_record_keeps_a_refusal(tmp_path, capsys):
    """Check one judge's record from the command."""
    out = write_record(tmp_path, "judge_1", refused=0)
    assert "refused: 1" in capsys.readouterr().out
    rows = [json.loads(line) for line in out.read_text("utf-8").splitlines()]
    assert len(rows) == 150
    assert rows[0] == {
        "pair_id": PAIRS[0]["pair_id"],
        "label": "refused",
        "near_match_reason": None,
        "judge_id": "judge_1",
        "model_id": "some-model",
        "prompt_sha256": sheet.hash_prompt(tmp_path / "prompt.txt"),
        "date": "2026-12-24",
    }


# Fails on: a refused pair that stays with one judge, or files that join cannot take.
def test_a_refused_pair_is_left_out_for_both(tmp_path, capsys):
    """Check that sheet join takes what the second step has written."""
    records = [
        str(write_record(tmp_path, "judge_1", refused=0)),
        str(write_record(tmp_path, "judge_2", refused=1)),
    ]
    ids = str(tmp_path / "ids.txt")
    kept = [str(tmp_path / "kept_1.jsonl"), str(tmp_path / "kept_2.jsonl")]
    argv = ["keep", "--first", records[0], "--second", records[1], "--out-ids", ids]
    argv += ["--out-first", kept[0], "--out-second", kept[1]]
    assert judge_record.main(argv) == 0
    assert "left out for both: 2" in capsys.readouterr().out
    for number, path in enumerate(kept, start=1):
        out = tmp_path / f"judged_{number}.jsonl"
        argv = ["join", "--pairs", str(tmp_path / "pairs.jsonl"), "--ids", ids]
        argv += ["--answers", path, "--judge-id", f"judge_{number}"]
        argv += ["--prompt", str(tmp_path / "prompt.txt"), "--out", str(out)]
        assert sheet.main(argv) == 0
        rows = [json.loads(line) for line in out.read_text("utf-8").splitlines()]
        assert [row["pair_id"] for row in rows] == [p["pair_id"] for p in PAIRS[2:]]


# Fails on: the ids or the first answers written before the last file is found there.
def test_keep_writes_nothing_beside_an_old_output(tmp_path, capsys):
    """Check that a last output that exists stops the step before the first one."""
    record = str(write_record(tmp_path, "judge_1", refused=0))
    old = tmp_path / "kept_2.jsonl"
    old.write_bytes(b"made up")
    argv = ["keep", "--first", record, "--second", record]
    argv += ["--out-ids", str(tmp_path / "ids.txt")]
    argv += ["--out-first", str(tmp_path / "kept_1.jsonl"), "--out-second", str(old)]
    assert judge_record.main(argv) == 1
    assert not (tmp_path / "ids.txt").exists()
    assert not (tmp_path / "kept_1.jsonl").exists()
    assert old.read_bytes() == b"made up"
    assert "kept_2.jsonl exists already" in capsys.readouterr().err


# Fails on: a step that needs a second judge.
def test_keep_needs_no_second_record(tmp_path, capsys):
    """Check the ids and the answers of one judge who refused one pair."""
    record = str(write_record(tmp_path, "judge_1", refused=0))
    ids, kept = tmp_path / "ids.txt", tmp_path / "kept_1.jsonl"
    capsys.readouterr()
    argv = ["keep", "--first", record, "--out-ids", str(ids), "--out-first", str(kept)]
    assert judge_record.main(argv) == 0
    assert capsys.readouterr().out.splitlines() == [
        "refused by the first judge: 1",
        "left out: 1",
        "OK: 149 pairs",
    ]
    wanted = sorted(p["pair_id"] for p in PAIRS[1:])
    assert ids.read_text("utf-8").split() == wanted
    rows = [json.loads(line) for line in kept.read_text("utf-8").splitlines()]
    assert sorted(row["pair_id"] for row in rows) == wanted


# Fails on: one of the two options taken without the other.
@pytest.mark.parametrize("alone", ["--second", "--out-second"])
def test_keep_takes_the_second_record_and_its_output_together(tmp_path, alone):
    """Check each of the two options by itself."""
    record = str(write_record(tmp_path, "judge_1", refused=0))
    argv = ["keep", "--first", record, "--out-ids", str(tmp_path / "ids.txt")]
    argv += ["--out-first", str(tmp_path / "kept_1.jsonl"), alone, record]
    with pytest.raises(SystemExit) as stopped:
        judge_record.main(argv)
    assert stopped.value.code == 2
    assert not (tmp_path / "ids.txt").exists()


# Fails on: two empty paths, as from unset variables, taken as no second judge.
def test_keep_refuses_an_empty_second_path(tmp_path, capsys):
    """Check that an empty --second writes nothing."""
    record = str(write_record(tmp_path, "judge_1", refused=0))
    argv = ["keep", "--first", record, "--out-ids", str(tmp_path / "ids.txt")]
    argv += ["--out-first", str(tmp_path / "kept_1.jsonl")]
    argv += ["--second", "", "--out-second", ""]
    with pytest.raises(SystemExit) as stopped:
        judge_record.main(argv)
    assert stopped.value.code == 2
    assert "--second: the path is empty" in capsys.readouterr().err
    assert not (tmp_path / "ids.txt").exists()
    assert not (tmp_path / "kept_1.jsonl").exists()


# Fails on: records of two different sets put together, or an empty one taken as none.
def test_keep_needs_the_same_pairs():
    """Check a record that lacks one pair, and a record with no line."""
    for second in (answers()[1:], []):
        with pytest.raises(ValueError, match="do not have the same pairs"):
            judge_record.keep(answers(), second)


# Fails on: an answer that is missing, given twice, or not in the form.
@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda given: given[1:], "1 pairs have no answer"),
        (lambda given: [*given, given[0]], "given twice"),
        (lambda given: [{**given[0], "label": "maybe"}, *given[1:]], "unknown label"),
        (
            lambda given: [{**given[0], "label": "near_match"}, *given[1:]],
            "needs a near_match_reason",
        ),
    ],
)
def test_the_record_refuses_bad_answers(change, message):
    """Check that each kind of bad answer stops the record."""
    with pytest.raises(ValueError, match=message):
        judge_record.make_record(PAIRS, change(answers()), {})
