"""Tests for the lead's blind review: rest-sheet and lead-labels of join_items.py.

Synthetic fixtures only: every record, title and answer is made up. Each title
holds a marker, so a test can show that no message has one.
"""

from __future__ import annotations

import csv
import errno
import io
import json
import os
from pathlib import Path

import pytest

from ml.evaluation import checks
from ml.evaluation import inputs as evaluation_inputs
from ml.labelling import check_labels, held_out_split, join_items, lead_review

ML_DIR = Path(check_labels.__file__).resolve().parents[1]
TAXONOMY = ML_DIR / "taxonomy" / "civic-topics-v1.md"
TOPICS = check_labels.read_taxonomy(TAXONOMY)[0]
A, B = TOPICS[:2]
MARK = "zzmark"
# 300 records: every third one is held out, and 30 of those are in the first sheet.
PAIRS = sorted((f"synth_{c}", f"synth_{c}-{n}") for c in "abc" for n in range(100))
HELD = PAIRS[::3]
ASKED = HELD[::3][:30]
REST = [pair for pair in HELD if pair not in ASKED]
TIMES = ("2026-12-24T09:00:00Z", "2026-12-25T09:00:00Z")


def write_csv(path, columns, rows):
    """Write a CSV file as the split command does."""
    path.write_bytes(held_out_split.csv_bytes(columns, rows))


def write_jsonl(path, rows):
    """Write one JSON object a line."""
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def write_corpus(folder, untitled=()):
    """Write the corpus; the pairs in `untitled` have no title."""
    rows = []
    for pair in PAIRS:
        title = None if pair in untitled else f"{MARK} {pair[1]}"
        rows.append({"client": pair[0], "id": pair[1], "title": title})
    write_jsonl(folder / "corpus.jsonl", rows)


def write_labels(folder, other=None, name="labels"):
    """Write a labels file: topic A for each record but those in `other`."""
    labels = dict.fromkeys(PAIRS, [A]) | (other or {})
    rows = [{"client": c, "id": i, "labels": labels[(c, i)]} for c, i in PAIRS]
    write_jsonl(folder / f"{name}.jsonl", rows)


def fill(folder, name, pairs, other=None):
    """Write a filled sheet: topic A for each pair but those in `other`."""
    cells = dict.fromkeys(pairs, A) | (other or {})
    rows = [(n, *p, f"{MARK} x", cells[p]) for n, p in enumerate(pairs, start=1)]
    write_csv(folder / f"{name}.csv", held_out_split.SHEET_COLUMNS, rows)


def settle(folder, cells):
    """Write the settled answers."""
    rows = [(*pair, cell) for pair, cell in cells.items()]
    write_csv(folder / "settled.csv", lead_review.ANSWER_COLUMNS, rows)


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """Write inputs in which every answer equals the labels file."""
    monkeypatch.setattr(join_items, "LOCAL_ROOT", tmp_path / "handoff" / "local")
    rows = []
    for pair in PAIRS:
        side = "held_out" if pair in HELD else "train"
        rows.append((*pair, side, "yes" if pair in ASKED else "no"))
    write_csv(tmp_path / "split.csv", held_out_split.SPLIT_COLUMNS, rows)
    write_corpus(tmp_path)
    write_labels(tmp_path)
    write_labels(tmp_path, name="before")
    fill(tmp_path, "first", ASKED)
    fill(tmp_path, "second", REST)
    settle(tmp_path, {})
    return tmp_path


def run_sheet(folder):
    """Run rest-sheet; return the exit code and the path of the sheet."""
    out = folder / "handoff" / "local" / "sheet"
    argv = ["rest-sheet", "--corpus", str(folder / "corpus.jsonl")]
    argv += ["--split", str(folder / "split.csv"), "--out", str(out)]
    return join_items.main(argv), out / lead_review.SHEET_FILE


def run_labels(folder, times=TIMES):
    """Run lead-labels; return the exit code and the path of its file."""
    out = folder / "handoff" / "local" / "lead"
    argv = ["lead-labels", "--taxonomy", str(TAXONOMY), "--out", str(out)]
    argv += ["--labels", str(folder / "labels.jsonl")]
    argv += ["--labels-before", str(folder / "before.jsonl")]
    for name in ("split", "first", "second", "settled"):
        argv += [f"--{name}", str(folder / f"{name}.csv")]
    argv += ["--first-time", times[0], "--second-time", times[1]]
    return join_items.main(argv), out / lead_review.LEAD_FILE


def hashes_of(paths):
    """Return the sha256 of each file, under the same keys."""
    return {key: held_out_split.sha256(p.read_bytes()) for key, p in paths.items()}


def assert_refused(capsys, code, path, expected=2):
    """Check the code, no file, and one line without a title, an id or an answer."""
    shown = capsys.readouterr()
    assert (code, shown.out) == (expected, "")
    assert len(shown.err.strip().splitlines()) == 1
    assert MARK not in shown.err and "synth_" not in shown.err
    assert not any(topic in shown.err for topic in TOPICS)
    assert not path.parent.exists()
    return shown.err


def test_rest_sheet_asks_for_the_70_other_held_out_records(folder, capsys):
    """Check the rows, their order and numbers, the titles and the empty cells."""
    code, path = run_sheet(folder)
    assert code == 0
    data = path.read_bytes()
    rows = list(csv.reader(io.StringIO(data.decode("utf-8"), newline="")))
    assert rows[0] == ["number", "client", "id", "title", "labels"]
    wanted = [[str(n), *p, f"{MARK} {p[1]}", ""] for n, p in enumerate(REST, start=1)]
    assert len(wanted) == 70
    assert rows[1:] == wanted
    inputs = {
        "corpus_sha256": folder / "corpus.jsonl",
        "split_sha256": folder / "split.csv",
    }
    assert json.loads(capsys.readouterr().out) == {
        "inputs": hashes_of(inputs),
        "rows": 70,
        "sheet_sha256": held_out_split.sha256(data),
    }


def test_rest_sheet_takes_no_labels_file():
    """Check that the command has no option through which a label could come."""
    argv = ["rest-sheet", "--corpus", "c", "--split", "s", "--out", "o"]
    options = vars(join_items.make_parser().parse_args(argv))
    assert options == {"command": "rest-sheet", "corpus": "c", "split": "s", "out": "o"}


def test_rest_sheet_refuses_a_held_out_record_without_a_title(folder, capsys):
    """Check that the count of such records is given and nothing is written."""
    write_corpus(folder, untitled=REST[:1])
    message = assert_refused(capsys, *run_sheet(folder))
    assert "without a title in the corpus: 1" in message


def test_lead_labels_joins_the_answers_and_the_settled_labels(folder, capsys):
    """Check an equal, a changed, a withdrawn and a none answer, and the counts."""
    changed, withdrawn, none = ASKED[0], REST[0], REST[1]
    fill(folder, "first", ASKED, {changed: B})
    fill(folder, "second", REST, {withdrawn: f"{B}; {A}", none: "none"})
    write_labels(folder, {none: []}, name="before")
    write_labels(folder, {changed: [B], none: []})
    settle(folder, {changed: B, withdrawn: A})
    code, path = run_labels(folder)
    assert code == 0
    data = path.read_bytes()
    rows = [json.loads(line) for line in data.splitlines()]
    assert [(row["client"], row["id"]) for row in rows] == HELD
    found = {(row.pop("client"), row.pop("id")): row for row in rows}

    def wanted(blind, settled, differed, time):
        """Return the rest of a row."""
        row = {"blind_labels": blind, "settled_labels": settled}
        return row | {"differed": differed, "reviewed_at": time}

    assert found[ASKED[1]] == wanted([A], [A], False, TIMES[0])
    assert found[changed] == wanted([B], [B], True, TIMES[0])
    assert found[withdrawn] == wanted([A, B], [A], True, TIMES[1])
    assert found[none] == wanted([], [], False, TIMES[1])
    inputs = {
        "split_sha256": folder / "split.csv",
        "labels_sha256": folder / "labels.jsonl",
        "labels_before_sha256": folder / "before.jsonl",
        "taxonomy_sha256": TAXONOMY,
        "first_sheet_sha256": folder / "first.csv",
        "second_sheet_sha256": folder / "second.csv",
        "settled_sha256": folder / "settled.csv",
    }
    assert json.loads(capsys.readouterr().out) == {
        "inputs": hashes_of(inputs),
        "records": 100,
        "first_sheet": 30,
        "second_sheet": 70,
        "settled": 2,
        "lead_labels_sha256": held_out_split.sha256(data),
    }


def test_topics_of_reads_a_cell_as_a_person_types_it():
    """Check order, spaces, case and a last semicolon."""
    assert lead_review.topics_of(f" {B.upper()} ;{A};", TOPICS) == [A, B]
    assert lead_review.topics_of(" None ", TOPICS) == []
    assert lead_review.topics_of(";", TOPICS) is None


def columns_with_semicolons(folder):
    """Write the second sheet as some spreadsheet programs save it."""
    path = folder / "second.csv"
    path.write_bytes(path.read_bytes().replace(b",", b";"))


def too_long_a_cell(folder):
    """Write an answer that is longer than the csv module reads."""
    fill(folder, "second", REST, {REST[0]: "x" * (csv.field_size_limit() + 1)})


def no_second_sheet(folder):
    """Take the second sheet away."""
    (folder / "second.csv").unlink()


def changed_without_a_row(folder):
    """Change a label to the person's answer, and settle nothing."""
    fill(folder, "second", REST, {REST[0]: B})
    write_labels(folder, {REST[0]: [B]})


def an_earlier_record_missing(folder):
    """Take the last row out of the earlier labels."""
    path = folder / "before.jsonl"
    path.write_bytes(b"".join(path.read_bytes().splitlines(keepends=True)[:-1]))


def an_earlier_record_twice(folder):
    """Give the first row of the earlier labels twice."""
    path = folder / "before.jsonl"
    rows = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(b"".join(rows[:1] + rows))


def an_earlier_label_not_on_the_list(folder):
    """Give a record of the earlier labels a topic that the taxonomy doesn't have."""
    write_labels(folder, {REST[0]: [MARK]}, name="before")


def settled_but_not_on_file(folder):
    """Settle an answer that the labels file does not hold."""
    fill(folder, "second", REST, {REST[0]: B})
    settle(folder, {REST[0]: B})


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        (lambda f: fill(f, "second", REST, {REST[0]: " "}), "line 2: no answer yet"),
        (lambda f: fill(f, "second", REST, {REST[0]: MARK}), "not topic ids or none"),
        (lambda f: fill(f, "second", REST, {REST[0]: f"{A};{A}"}), "not topic ids"),
        (lambda f: fill(f, "second", REST, {REST[0]: f"none;{A}"}), "not topic ids"),
        (lambda f: fill(f, "second", REST[1:]), "1 missing, 0 not asked for"),
        (lambda f: fill(f, "first", [*ASKED[1:], REST[0]]), "1 missing, 1 not asked"),
        (lambda f: fill(f, "second", [*REST, REST[0]]), "line 72: a repeated record"),
        (columns_with_semicolons, "needs the columns client, id, labels"),
        (lambda f: fill(f, "second", REST, {REST[0]: B}), "are not settled: 1"),
        (settled_but_not_on_file, "are not in the labels file: 1"),
        (lambda f: settle(f, {PAIRS[1]: A}), "the settled answers: 1 not held out"),
        (too_long_a_cell, "the second sheet line 2: not valid CSV"),
        (no_second_sheet, "cannot read the second sheet: FileNotFoundError"),
        (lambda f: settle(f, {REST[0]: A}), "did not differ: 1 (the settled"),
        (changed_without_a_row, "are not settled: 1 (the second sheet line 2)"),
        (lambda f: write_labels(f, {REST[0]: [B]}), "are not settled: 1"),
        (an_earlier_record_missing, "the id is not in the earlier labels"),
        (an_earlier_record_twice, "a repeated id"),
        (an_earlier_label_not_on_the_list, "a label outside the taxonomy"),
    ],
    ids=[
        "empty-cell",
        "unknown-topic",
        "repeated-topic",
        "none-and-a-topic",
        "missing-record",
        "record-of-the-other-sheet",
        "repeated-record",
        "semicolons",
        "not-settled",
        "not-on-file",
        "not-held-out",
        "too-long-a-cell",
        "no-file",
        "settled-without-a-difference",
        "changed-without-a-row",
        "changed-on-file-only",
        "earlier-record-missing",
        "earlier-record-twice",
        "earlier-label-not-on-the-list",
    ],
)
def test_lead_labels_refuses(folder, capsys, change, fragment):
    """Check that each fault is refused, and that the message shows no id."""
    change(folder)
    assert fragment in assert_refused(capsys, *run_labels(folder))


def test_lead_labels_names_the_lines_of_unsettled_answers(folder, capsys):
    """Check the sheets and their lines, also for a sheet that a person has sorted."""
    changed = {REST[0]: B, REST[11]: "none", REST[3]: B}
    fill(folder, "first", ASKED, {ASKED[2]: B})
    fill(folder, "second", REST[::-1], changed)
    settle(folder, {REST[3]: A})
    message = assert_refused(capsys, *run_labels(folder))
    places = "(the first sheet line 4; the second sheet line 60, 71)"
    assert message.endswith(f": answers that differ and are not settled: 3 {places}\n")


@pytest.mark.parametrize("blank", ["first", "second"])
def test_a_blank_answer_comes_before_any_difference(folder, capsys, blank):
    """Check that the refusal names the blank answer only, not one that differs."""
    for name, pairs in (("first", ASKED), ("second", REST)):
        cell = {pairs[4]: ""} if name == blank else {pairs[8]: B}
        fill(folder, name, pairs, cell)
    message = assert_refused(capsys, *run_labels(folder))
    assert message == f"join_items: the {blank} sheet line 6: no answer yet\n"


def test_lead_labels_takes_a_third_answer_that_was_settled(folder):
    """Check a row settled neither for the blind answer nor for the earlier label."""
    third = TOPICS[2]
    fill(folder, "second", REST, {REST[0]: B})
    write_labels(folder, {REST[0]: [third]})
    settle(folder, {REST[0]: third})
    code, path = run_labels(folder)
    assert code == 0
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    row = rows[HELD.index(REST[0])]
    assert (row["client"], row["id"]) == REST[0]
    assert (row["blind_labels"], row["settled_labels"]) == ([B], [third])
    assert row["differed"] is True


@pytest.mark.parametrize("run", [run_sheet, run_labels], ids=["rest", "lead"])
def test_a_file_system_without_hard_links_exits_1(folder, capsys, monkeypatch, run):
    """Check exit 1 for both commands, with nothing left behind."""

    def no_link(source, target):
        """Fail as a file system without hard links does."""
        raise OSError(errno.EPERM, "no hard links here")

    monkeypatch.setattr(os, "link", no_link)
    message = assert_refused(capsys, *run(folder), expected=1)
    assert "cannot make hard links" in message


def widen(folder, name, header, cells):
    """Put more text behind the first two lines of a file."""
    path = folder / f"{name}.csv"
    first, second, rest = path.read_bytes().decode().split("\n", 2)
    path.write_bytes("\n".join([first + header, second + cells, rest]).encode())


@pytest.mark.parametrize("name", ["second", "settled"])
@pytest.mark.parametrize(
    "more",
    [
        ("", f",{B}"),
        (",", f",{B}"),
        (",,", f",{B},"),
        (",more", f",{B}"),
        (",labels", f",{B}"),
    ],
    ids=[
        "past-the-header",
        "blank-name",
        "repeated-blank-name",
        "new-name",
        "second-labels",
    ],
)
def test_lead_labels_refuses_text_beside_the_answer(folder, capsys, name, more):
    """Check that a second answer outside the sheet's columns stops the command."""
    settle(folder, {REST[0]: A})
    widen(folder, name, *more)
    message = assert_refused(capsys, *run_labels(folder))
    assert "line 2: text outside the columns of the sheet" in message


def test_lead_labels_takes_blank_cells_beside_the_answer(folder):
    """Check blank cells past the header and under two blank names."""
    for name in ("first", "second"):
        widen(folder, name, ",,", ", ,,")
    code, path = run_labels(folder)
    assert code == 0
    assert len(path.read_bytes().splitlines()) == 100


def add_line(folder, name, *lines):
    """Put whole lines under the first row of a filled sheet."""
    path = folder / f"{name}.csv"
    header, first, rest = path.read_bytes().decode().split("\n", 2)
    path.write_bytes("\n".join([header, first, *lines, rest]).encode())


def test_lead_labels_refuses_text_on_a_line_without_a_record(folder, capsys):
    """Check that an answer typed alone on a new line is not lost without a word."""
    add_line(folder, "second", B)
    message = assert_refused(capsys, *run_labels(folder))
    assert "the second sheet line 3: text on a line without a record" in message


def test_lead_labels_skips_an_empty_line_and_a_line_of_commas(folder):
    """Check that a line without any text is still no fault."""
    add_line(folder, "second", "", ",,,,")
    code, path = run_labels(folder)
    assert code == 0
    assert len(path.read_bytes().splitlines()) == 100


@pytest.mark.parametrize("time", ["2026-12-25", "2026-13-01T00:00:00Z", "today"])
def test_lead_labels_refuses_a_bad_time(folder, capsys, time):
    """Check that the time of a review must be a full UTC time."""
    message = assert_refused(capsys, *run_labels(folder, (TIMES[0], time)))
    assert "the second sheet: the time must look like" in message


def test_lead_labels_reads_a_sheet_that_a_spreadsheet_program_saved(folder, capsys):
    """Check a byte order mark, CRLF line ends and a broken character in a title."""
    path = folder / "second.csv"
    data = path.read_bytes().replace(b"\n", b"\r\n").replace(b"zzmark", b"\x96", 1)
    path.write_bytes(b"\xef\xbb\xbf" + data)
    code, _ = run_labels(folder)
    assert code == 0
    shown = json.loads(capsys.readouterr().out)["inputs"]["second_sheet_sha256"]
    assert shown == held_out_split.sha256(path.read_bytes())


def test_both_commands_write_only_under_handoff_local(folder, capsys, monkeypatch):
    """Check that an out folder elsewhere is refused by both commands."""
    monkeypatch.setattr(join_items, "LOCAL_ROOT", folder / "other")
    for run in (run_sheet, run_labels):
        message = assert_refused(capsys, *run(folder))
        assert "must be under handoff/local/" in message


def test_publish_takes_the_file_that_lead_labels_writes(folder):
    """Check that the settled label goes out, with the person's mark on the 100."""
    changed, new = ASKED[0], sorted(check_labels.NEW_TOPICS)[0]
    fill(folder, "first", ASKED, {changed: B})
    write_labels(folder, {changed: [B], PAIRS[1]: [new]})
    settle(folder, {changed: B})
    code, review = run_labels(folder)
    assert code == 0
    out, person = folder / "published.jsonl", check_labels.PERSON
    argv = ["publish", "--labels", str(folder / "labels.jsonl")]
    argv += ["--split", str(folder / "split.csv"), "--taxonomy", str(TAXONOMY)]
    argv += ["--model", "ai-review-1", "--model", "ai-review-2"]
    argv += ["--second-reviewer", check_labels.SECOND_REVIEWER]
    argv += ["--person-review", str(review), "--out", str(out)]
    assert check_labels.main(argv) == 0
    rows = [json.loads(line) for line in out.read_bytes().splitlines()]
    marked = [(r["client"], r["id"]) for r in rows if person in r["reviewed_by"]]
    assert marked == HELD
    assert next(r["labels"] for r in rows if r["id"] == changed[1]) == [B]


def test_the_harness_takes_the_file_that_lead_labels_writes(folder):
    """Check the harness's H-2 checks on three answers that differed and 97 equal."""
    changed, withdrawn, none = ASKED[0], REST[0], REST[1]
    fill(folder, "first", ASKED, {changed: B})
    fill(folder, "second", REST, {withdrawn: B, none: "none"})
    write_labels(folder, {changed: [B]})
    settle(folder, {changed: B, withdrawn: A, none: A})
    code, review = run_labels(folder)
    assert code == 0
    rows = evaluation_inputs.read_owner_rows(review.read_bytes())
    records = checks.h2_held_out_gate(HELD, rows, TOPICS)
    settled = evaluation_inputs.read_settled((folder / "settled.csv").read_bytes())
    checks.h2_settled_rows(records, settled)
    lines = (folder / "labels.jsonl").read_text(encoding="utf-8").splitlines()
    now = {
        (row["client"], row["id"]): frozenset(row["labels"])
        for row in map(json.loads, lines)
    }
    checks.h2_settled_in_labels(records, now)
    assert sum(row["differed"] for row in rows) == 3
