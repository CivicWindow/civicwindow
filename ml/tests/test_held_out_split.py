"""Tests for the held-out split: join_items.py split and held_out_split.py.

Synthetic fixtures only: every record is made up. Each title from corpus_rows
holds a marker, so a test can show that no title reaches a message or a file but
the second-review sheet. No test connects a socket.
"""

from __future__ import annotations

import ast
import csv
import errno
import hashlib
import io
import json
import os
import random
import re
import socket
import unicodedata
from collections import Counter
from pathlib import Path

import pytest

from ml.corpus import select_sample
from ml.labelling import held_out_split, join_items
from ml.tests import test_check_labels_compare_publish as publishing

CLIENTS = {"synth_a": 300, "synth_b": 200, "synth_c": 100}
GROUPS_PER_CLIENT = 5
GROUP_SIZE = 4
MARK = "zzmark"
NETWORK_MODULES = {"socket", "http", "urllib", "requests", "httpx"}
ID_IN_TEXT = re.compile(r"synth_[abc]-")


class NetworkBlockedError(AssertionError):
    """A test tried to open a network connection."""


def _refuse(*args, **kwargs):
    """Raise NetworkBlockedError instead of connecting."""
    raise NetworkBlockedError("a test must not connect a socket")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Refuse every socket connection during a test."""
    monkeypatch.setattr(socket.socket, "connect", _refuse)


@pytest.fixture(autouse=True)
def local_root(tmp_path, monkeypatch):
    """Point join_items.LOCAL_ROOT at this test's handoff/local/."""
    root = tmp_path / "handoff" / "local"
    monkeypatch.setattr(join_items, "LOCAL_ROOT", root, raising=False)
    return root


def word(number):
    """Return a word of letters only that differs for each number (base 26)."""
    letters = []
    number += 1
    while number:
        number, rest = divmod(number - 1, 26)
        letters.append(chr(ord("a") + rest))
    return "".join(reversed(letters))


def group_titles(client, group):
    """Return four titles that differ only in digits, case and punctuation."""
    base = f"{client} {MARK} notice {word(group)}"
    return [
        f"{base} 12",
        f"{base} 7".upper(),
        f"{client}: {MARK}, notice {word(group)} (2026)",
        f"{base} #31",
    ]


def corpus_rows():
    """Return the made-up corpus: 600 titled records and 3 without a title."""
    rows = []
    for client, count in CLIENTS.items():
        for index in range(count):
            group, place = divmod(index, GROUP_SIZE)
            if group < GROUPS_PER_CLIENT:
                title = group_titles(client, group)[place]
            else:
                title = f"{client} {MARK} matter {word(index)}"
            rows.append({"id": f"{client}-{index}", "client": client, "title": title})
    rows.append({"id": "synth_a-none", "client": "synth_a", "title": None})
    rows.append({"id": "synth_b-blank", "client": "synth_b", "title": "   "})
    rows.append({"id": "synth_c-number", "client": "synth_c", "title": 7})
    return rows


def has_title(row):
    """Return True if the row's title is a string that is not blank."""
    return isinstance(row["title"], str) and bool(row["title"].strip())


def title_map(rows):
    """Return {(client, id): title} for the rows that have a title."""
    return {(row["client"], row["id"]): row["title"] for row in rows if has_title(row)}


def corpus_bytes(rows):
    """Return the bytes of a corpus.jsonl that holds `rows`."""
    text = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    return text.encode("utf-8")


def local_out(tmp_path, name="out"):
    """Return an out folder under handoff/local/ in `tmp_path`."""
    return tmp_path / "handoff" / "local" / name


def run_split(tmp_path, data, name="out", corpus_name="corpus.jsonl"):
    """Write the corpus bytes, run split, and return (exit code, out folder)."""
    corpus = tmp_path / corpus_name
    corpus.write_bytes(data)
    out = local_out(tmp_path, name)
    code = join_items.main(["split", "--corpus", str(corpus), "--out", str(out)])
    return code, out


def read_csv(path):
    """Return the rows of a CSV file as dicts."""
    text = Path(path).read_bytes().decode("utf-8")
    return list(csv.DictReader(io.StringIO(text, newline="")))


def simple(title):
    """Return the simplified title, written out again from the rule."""
    text = unicodedata.normalize("NFKC", title).lower()
    text = re.sub(r"\d+", "0", text)
    text = "".join(char if char.isalnum() else " " for char in text)
    return " ".join(text.split())


def one_group_rows():
    """Return the corpus with every title of synth_c equal after simplifying."""
    rows = corpus_rows()
    count = 0
    for row in rows:
        if row["client"] == "synth_c" and has_title(row):
            row["title"] = f"synth_c {MARK} same {count}"
            count += 1
    return rows


# --------------------------------------------------------------- the draw


def test_split_holds_out_100_and_the_client_shares_follow_the_rule(tmp_path, capsys):
    """Check that 100 records are held out and each client's share is its quota."""
    code, out = run_split(tmp_path, corpus_bytes(corpus_rows()))
    assert code == 0
    rows = read_csv(out / "split_300.csv")
    pairs = [(row["client"], row["id"]) for row in rows]
    assert len(rows) == 300
    assert pairs == sorted(pairs)
    selected = Counter(row["client"] for row in rows)
    assert dict(selected) == {"synth_a": 150, "synth_b": 100, "synth_c": 50}
    shares = select_sample.quotas(dict(selected), 100)
    held = [row for row in rows if row["split"] == "held_out"]
    assert len(held) == 100
    assert dict(Counter(row["client"] for row in held)) == shares
    assert {row["split"] for row in rows} == {"held_out", "train"}
    counts = json.loads(capsys.readouterr().out)
    assert counts["selected"] == 300
    assert counts["held_out"] == 100
    assert counts["held_out_by_client"] == shares


def test_titles_that_differ_only_in_digits_case_or_punctuation_share_a_side(tmp_path):
    """Check that records with one simplified title all land on one side."""
    rows = corpus_rows()
    titles = title_map(rows)
    code, out = run_split(tmp_path, corpus_bytes(rows))
    assert code == 0
    sides = {}
    for row in read_csv(out / "split_300.csv"):
        key = simple(titles[(row["client"], row["id"])])
        sides.setdefault(key, []).append(row["split"])
    several = [found for found in sides.values() if len(found) > 1]
    assert several, "the fixture must put some equal titles among the 300"
    assert all(len(set(found)) == 1 for found in several)
    header = json.loads((out / "split_header.json").read_text(encoding="utf-8"))
    assert header["groups_with_several_records"] == len(several)


def test_simplify_turns_digits_case_and_punctuation_into_one_form():
    """Check the simplified form: full-width digits, a no-break space and marks."""
    simplify = held_out_split.simplify
    assert simplify("Notice 12, Hearing (2026)") == "notice 0 hearing 0"
    assert simplify("NOTICE\u00a0\uff11\uff12  hearing") == "notice 0 hearing"
    assert simplify("--") == ""


def test_a_title_with_no_letter_or_digit_is_a_group_of_its_own():
    """Check that two titles that simplify to nothing are not put together."""
    pairs = [("a", "1"), ("a", "2"), ("a", "3")]
    titles = {("a", "1"): "--", ("a", "2"): "!!", ("a", "3"): "Same 1"}
    groups = held_out_split.group_records(pairs, titles)
    assert groups == [[("a", "1")], [("a", "2")], [("a", "3")]]


def test_take_groups_skips_a_group_that_does_not_fit_and_goes_on():
    """Check that a group is taken whole or skipped, and the pass goes on."""
    first = [("a", "1"), ("b", "1")]
    second = [("a", "2")]
    assert held_out_split.take_groups([first, second], {"a": 1, "b": 0}) == second
    pair = [("a", "1"), ("a", "2")]
    single = [("a", "3")]
    assert held_out_split.take_groups([pair, single], {"a": 1}) == single
    assert held_out_split.take_groups([pair], {"b": 5}) == []
    assert held_out_split.take_groups([pair, single], {"a": 3}) == pair + single


def test_two_runs_and_a_run_with_shuffled_rows_give_the_same_files(tmp_path):
    """Check that the split and the sheet do not depend on the order of the rows."""
    rows = corpus_rows()
    shuffled = list(rows)
    random.Random(3).shuffle(shuffled)
    runs = [
        run_split(tmp_path, corpus_bytes(rows), "one", "one.jsonl"),
        run_split(tmp_path, corpus_bytes(rows), "two", "two.jsonl"),
        run_split(tmp_path, corpus_bytes(shuffled), "three", "three.jsonl"),
    ]
    assert [code for code, _ in runs] == [0, 0, 0]
    one, two, three = (out for _, out in runs)
    for name in ("split_300.csv", "second_review_sheet.csv", "split_header.json"):
        assert (one / name).read_bytes() == (two / name).read_bytes()
    for name in ("split_300.csv", "second_review_sheet.csv"):
        assert (one / name).read_bytes() == (three / name).read_bytes()
    header_one = json.loads((one / "split_header.json").read_text(encoding="utf-8"))
    header_three = json.loads((three / "split_header.json").read_text(encoding="utf-8"))
    for key in ("selection_sha256", "split_sha256"):
        assert header_one[key] == header_three[key]
    assert header_one["corpus_sha256"] != header_three["corpus_sha256"]


# Set from one run of the next test. It stands nowhere else.
DRAW_SHA256 = "866384f730944f89773bf5b4345048ca2e5602debfbb57d1b0e65503be540a7c"


def test_the_draw_of_the_made_up_corpus_is_the_recorded_one():
    """Check one fixed draw, so that a later edit cannot change it unseen."""
    files, _ = held_out_split.draw_split(corpus_bytes(corpus_rows()))
    assert hashlib.sha256(files["split_300.csv"]).hexdigest() == DRAW_SHA256


def test_the_second_review_is_drawn_from_the_held_out_pairs_in_order():
    """Check that the 30 are sampled from the 100 pairs in sorted order."""
    files, _ = held_out_split.draw_split(corpus_bytes(corpus_rows()))
    text = files["split_300.csv"].decode("utf-8")
    rows = list(csv.DictReader(io.StringIO(text, newline="")))
    held = [(r["client"], r["id"]) for r in rows if r["split"] == "held_out"]
    drawn = {(r["client"], r["id"]) for r in rows if r["second_review"] == "yes"}
    assert drawn == set(random.Random(1156).sample(sorted(held), 30))


def test_the_300_and_their_hash_equal_what_select_sample_writes(tmp_path):
    """Check that split chooses the same 300, and the same selection hash."""
    rows = corpus_rows()
    manifest = tmp_path / "manifest.csv"
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["id", "client"])
    writer.writerows((row["id"], row["client"]) for row in rows if has_title(row))
    manifest.write_bytes(buffer.getvalue().encode("utf-8"))
    selection = tmp_path / "selection"
    argv = ["select", "--manifest", str(manifest), "--n", "300", "--seed", "115"]
    assert select_sample.main([*argv, "--out", str(selection)]) == 0
    code, out = run_split(tmp_path, corpus_bytes(rows))
    assert code == 0
    selected = json.loads((selection / "selection_header.json").read_text("utf-8"))
    header = json.loads((out / "split_header.json").read_text(encoding="utf-8"))
    assert header["selection_sha256"] == selected["selection_sha256"]
    lines = (selection / "selection.csv").read_text(encoding="utf-8").splitlines()
    split_rows = read_csv(out / "split_300.csv")
    assert [f"{row['client']},{row['id']}" for row in split_rows] == lines[1:]


def test_the_header_holds_the_hashes_of_the_corpus_and_the_split(tmp_path):
    """Check corpus_sha256 and split_sha256 against the bytes, and the seeds."""
    data = corpus_bytes(corpus_rows())
    code, out = run_split(tmp_path, data)
    assert code == 0
    header = json.loads((out / "split_header.json").read_text(encoding="utf-8"))
    assert header["corpus_sha256"] == held_out_split.sha256(data)
    split_bytes = (out / "split_300.csv").read_bytes()
    assert header["split_sha256"] == held_out_split.sha256(split_bytes)
    assert header["seeds"] == {"selection": 115, "groups": 1157, "second_review": 1156}
    assert header["python_version"]
    assert header["method"]
    assert b"\r" not in split_bytes


def test_the_sheet_has_30_held_out_rows_with_empty_labels(tmp_path):
    """Check the sheet: 30 numbered held-out rows, titles, and an empty labels cell."""
    rows = corpus_rows()
    titles = title_map(rows)
    code, out = run_split(tmp_path, corpus_bytes(rows))
    assert code == 0
    split_rows = {}
    for row in read_csv(out / "split_300.csv"):
        split_rows[(row["client"], row["id"])] = row
    asked = {key for key, row in split_rows.items() if row["second_review"] == "yes"}
    assert len(asked) == 30
    assert all(split_rows[key]["split"] == "held_out" for key in asked)
    sheet = read_csv(out / "second_review_sheet.csv")
    assert [row["number"] for row in sheet] == [str(n) for n in range(1, 31)]
    assert {(row["client"], row["id"]) for row in sheet} == asked
    assert all(row["labels"] == "" for row in sheet)
    assert all(row["title"] == titles[(row["client"], row["id"])] for row in sheet)
    text = (out / "second_review_sheet.csv").read_text(encoding="utf-8")
    assert text.splitlines()[0] == "number,client,id,title,labels"


def test_no_title_is_in_the_split_file_the_header_or_the_messages(tmp_path, capsys):
    """Check that a title is only in the sheet, and no message holds an id."""
    code, out = run_split(tmp_path, corpus_bytes(corpus_rows()))
    assert code == 0
    shown = capsys.readouterr()
    for name in ("split_300.csv", "split_header.json"):
        assert MARK not in (out / name).read_text(encoding="utf-8").lower()
    assert MARK in (out / "second_review_sheet.csv").read_text(encoding="utf-8").lower()
    assert MARK not in (shown.out + shown.err).lower()
    assert not ID_IN_TEXT.search(shown.out + shown.err)


# --------------------------------------------------------------- refusals


def assert_refused(capsys, code, out, expected=2):
    """Check an exit code, one stderr line, no stdout, no id or title, no files."""
    shown = capsys.readouterr()
    assert code == expected
    assert shown.out == ""
    assert shown.err.startswith("join_items: ")
    assert len(shown.err.strip().splitlines()) == 1
    assert MARK not in shown.err.lower()
    assert not ID_IN_TEXT.search(shown.err)
    assert not out.exists()
    return shown.err


def test_split_stops_below_100_and_writes_nothing(tmp_path, capsys):
    """Check that a draw that cannot reach 100 writes nothing and exits 2."""
    code, out = run_split(tmp_path, corpus_bytes(one_group_rows()))
    message = assert_refused(capsys, code, out)
    assert "only 83 of 100 could be held out" in message
    assert "synth_a 50 of 50" in message
    assert "synth_c 0 of 17" in message


def test_split_refuses_fewer_than_300_titled_records(tmp_path, capsys):
    """Check that 299 titled records are refused, with the count in the message."""
    rows = [row for row in corpus_rows() if has_title(row)][:299]
    code, out = run_split(tmp_path, corpus_bytes(rows))
    message = assert_refused(capsys, code, out)
    assert "only 299 records have a title; 300 needed" in message


GOOD_LINE = '{"id": "synth_a-0", "client": "synth_a", "title": "zzmark one"}'
CUT_LINE = b'{"id": "synth_a-1", "client": "synth_a", "title": "zzmark'
NEEDS = "needs id, client and title"


@pytest.mark.parametrize(
    ("bad", "fragment"),
    [
        (b"\xff\xfe", "the corpus file is not UTF-8"),
        (CUT_LINE, "not valid JSON"),
        (b'{"id": "synth_a-1", "client": "synth_a"}', NEEDS),
        (b'{"id": "", "client": "synth_a", "title": "x"}', "bad id or client"),
        (b'{"id": "synth_a-0", "client": "synth_a", "title": "x"}', "a repeated id"),
        (b'["synth_a-1"]', NEEDS),
    ],
    ids=["not-utf8", "bad-json", "no-key", "empty-id", "repeated-id", "not-object"],
)
def test_split_refuses_a_bad_corpus_without_naming_an_id_or_a_title(
    tmp_path, capsys, bad, fragment
):
    """Check that a bad corpus is refused with no id, and a bad line by its number."""
    if bad.startswith(b"\xff"):
        data = bad
    else:
        data = GOOD_LINE.encode("utf-8") + b"\n" + bad + b"\n"
    code, out = run_split(tmp_path, data)
    message = assert_refused(capsys, code, out)
    assert fragment in message
    if not bad.startswith(b"\xff"):
        assert "corpus line 2" in message


def test_split_refuses_a_corpus_that_cannot_be_read(tmp_path, capsys):
    """Check that a missing corpus file exits 2 and names only the error type."""
    out = local_out(tmp_path)
    missing = tmp_path / "absent.jsonl"
    code = join_items.main(["split", "--corpus", str(missing), "--out", str(out)])
    message = assert_refused(capsys, code, out)
    assert "cannot read the corpus: FileNotFoundError" in message


def test_split_refuses_an_out_folder_outside_handoff_local(tmp_path, capsys):
    """Check that an out folder outside handoff/local/ is refused."""
    corpus = tmp_path / "corpus.jsonl"
    corpus.write_bytes(corpus_bytes(corpus_rows()))
    out = tmp_path / "elsewhere"
    code = join_items.main(["split", "--corpus", str(corpus), "--out", str(out)])
    message = assert_refused(capsys, code, out)
    assert "must be under handoff/local/" in message


def test_split_refuses_an_out_folder_that_is_not_empty(tmp_path, capsys):
    """Check that a used out folder is refused and what it holds is left alone."""
    out = local_out(tmp_path)
    out.mkdir(parents=True)
    (out / "keep.txt").write_bytes(b"kept")
    code, _ = run_split(tmp_path, corpus_bytes(corpus_rows()))
    shown = capsys.readouterr()
    assert code == 2
    assert "must be empty or absent" in shown.err
    assert [path.name for path in out.iterdir()] == ["keep.txt"]
    assert (out / "keep.txt").read_bytes() == b"kept"


def test_split_without_hard_links_exits_1_and_leaves_nothing(
    tmp_path, capsys, monkeypatch
):
    """Check that a file system without hard links exits 1 with nothing written."""

    def no_link(source, target):
        """Fail as a file system without hard links does."""
        raise OSError(errno.EPERM, "no hard links here")

    monkeypatch.setattr(os, "link", no_link)
    code, out = run_split(tmp_path, corpus_bytes(corpus_rows()))
    message = assert_refused(capsys, code, out, expected=1)
    assert "cannot make hard links" in message


# --------------------------------------------------- join and check unchanged


def join_fixture(tmp_path):
    """Write a small weak-labels file and corpus; return their paths."""
    weak = [
        {"id": f"h-{n}", "client": "c", "labels": ["housing"], "queue_reason": "agree"}
        for n in range(1, 6)
    ]
    corpus = [
        {"id": "h-1", "client": "c", "title": "title one"},
        {"id": "h-2", "client": "c", "title": "title two"},
        {"id": "h-3", "client": "c", "title": "title three"},
        {"id": "h-5", "client": "c", "title": None},
        {"id": "h-6", "client": "c", "title": "title six"},
    ]
    weak_path = tmp_path / "weak.jsonl"
    corpus_path = tmp_path / "join_corpus.jsonl"
    weak_path.write_bytes(corpus_bytes(weak))
    corpus_path.write_bytes(corpus_bytes(corpus))
    return weak_path, corpus_path


def test_join_prints_and_writes_what_it_did_before_split_was_added(tmp_path, capsys):
    """Check join's printed counts and items file against fixed literals."""
    weak, corpus = join_fixture(tmp_path)
    out = local_out(tmp_path, "joined")
    code = join_items.main(
        ["join", "--weak", str(weak), "--corpus", str(corpus), "--out", str(out)]
    )
    assert code == 0
    expected = {
        "corpus": 5,
        "joined": 3,
        "missing_in_weak": 1,
        "refused": {"missing_in_corpus": 1, "null_title": 1},
        "weak_labels": 5,
    }
    printed = json.dumps(expected, indent=2, sort_keys=True) + "\n"
    assert capsys.readouterr().out == printed
    items = (out / "items.jsonl").read_text(encoding="utf-8")
    assert items == (
        '{"id":"h-1","source":"c","text":"title one"}\n'
        '{"id":"h-2","source":"c","text":"title two"}\n'
        '{"id":"h-3","source":"c","text":"title three"}\n'
    )
    names = sorted(path.name for path in out.iterdir())
    assert names == ["items.jsonl", "join_header.json"]


def test_the_join_options_are_the_same_and_split_takes_two_paths():
    """Check the option sets of join and split as the parser reads them."""
    parser = join_items.make_parser()
    plain = ["join", "--weak", "w", "--corpus", "c", "--out", "o"]
    joined = vars(parser.parse_args(plain))
    assert joined == {
        "command": "join",
        "weak": "w",
        "corpus": "c",
        "out": "o",
        "class_by_queue": False,
    }
    flagged = parser.parse_args([*plain, "--class-by-queue"])
    assert flagged.class_by_queue is True
    split = vars(parser.parse_args(["split", "--corpus", "c", "--out", "o"]))
    assert split == {"command": "split", "corpus": "c", "out": "o"}
    for argv in (["split", "--corpus", "c"], ["split", "--out", "o"], ["split"]):
        with pytest.raises(SystemExit):
            parser.parse_args(argv)


def test_no_network_module_is_imported():
    """Check that the split code and join_items.py import no network module."""
    for module in (held_out_split, join_items):
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module.split(".")[0])
        assert not names & NETWORK_MODULES


# --------------------------------------------------------- split, then publish


def test_publish_takes_the_split_file_that_split_writes(tmp_path, monkeypatch):
    """Check that publish reads split_300.csv as split wrote it."""
    code, out = run_split(tmp_path, corpus_bytes(corpus_rows()))
    assert code == 0
    drawn = read_csv(out / publishing.SPLIT)
    pairs = [(row["client"], row["id"]) for row in drawn]
    monkeypatch.chdir(out)
    publishing.write_jsonl(publishing.LABELS, publishing.first_rows(pairs))
    taxonomy = Path(publishing.TAXONOMY_FILE)
    taxonomy.write_text(publishing.TAXONOMY, encoding="utf-8", newline="")
    assert publishing.run_publish() == 0
    rows = publishing.read_jsonl(publishing.PUBLISH_OUT)
    assert [(row["client"], row["id"]) for row in rows] == pairs
    assert [row["split"] for row in rows] == [row["split"] for row in drawn]
    labels = [publishing.label_set(index) for index in range(len(pairs))]
    assert [row["labels"] for row in rows] == labels
    for row, asked in zip(rows, drawn, strict=True):
        again = [publishing.SECOND_REVIEWER] if asked["second_review"] == "yes" else []
        assert row["reviewed_by"] == [*publishing.MODELS, *again]
