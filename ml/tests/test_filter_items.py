"""Tests for ml/labelling/filter_items.py, on synthetic fixtures only."""

from __future__ import annotations

import csv
import errno
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from ml.labelling import filter_items, join_items

SOURCE_FILE = Path(__file__).resolve().parents[1] / "labelling" / "filter_items.py"
OUTPUTS = ["filter_header.json", "items.jsonl"]
PLACEHOLDER = b"synthetic placeholder"

ITEMS = [
    ("alpha", "alpha-1"),
    ("alpha", "alpha-2"),
    ("beta", "beta-1"),
    ("beta", "beta-2"),
]


@pytest.fixture(autouse=True)
def local_root(tmp_path, monkeypatch):
    """Point join_items.LOCAL_ROOT at this test's handoff/local/."""
    monkeypatch.setattr(join_items, "LOCAL_ROOT", tmp_path / "handoff" / "local")


def item_line(client, record_id):
    """Return one items line in join_items' form, with synthetic text."""
    item = {"id": record_id, "source": client, "text": f"synthetic title {record_id}"}
    return json.dumps(item, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def make_inputs(tmp_path, selected, items=ITEMS):
    """Write selection.csv and items.jsonl as bytes; return their paths."""
    selection = tmp_path / "selection.csv"
    rows = "".join(f"{client},{record_id}\n" for client, record_id in selected)
    selection.write_bytes(("client,id\n" + rows).encode("utf-8"))
    items_file = tmp_path / "items.jsonl"
    lines = "".join(item_line(client, rid) + "\n" for client, rid in items)
    items_file.write_bytes(lines.encode("utf-8"))
    return selection, items_file


def out_dir(tmp_path):
    """Return an out folder under handoff/local/, not yet made."""
    return tmp_path / "handoff" / "local" / "filtered"


def call(selection, items_file, out):
    """Run the command; return its exit code."""
    argv = ["filter", "--selection", str(selection), "--items", str(items_file)]
    return filter_items.main(argv + ["--out", str(out)])


def one_line(capsys):
    """Return standard error, checking that it is exactly one line."""
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1
    return err


# The kept items.


def test_the_selected_items_are_kept_byte_for_byte(tmp_path):
    """Check the happy path: selected items unchanged, and a text-free header."""
    selection, items_file = make_inputs(
        tmp_path, [("alpha", "alpha-2"), ("beta", "beta-1")]
    )
    out = out_dir(tmp_path)
    assert call(selection, items_file, out) == 0
    assert sorted(p.name for p in out.iterdir()) == OUTPUTS
    expected = item_line("alpha", "alpha-2") + "\n" + item_line("beta", "beta-1") + "\n"
    assert (out / "items.jsonl").read_bytes() == expected.encode("utf-8")
    raw = (out / "filter_header.json").read_bytes()
    assert b"synthetic title" not in raw
    header = json.loads(raw)
    assert header["counts"] == {
        "selection": 2,
        "items": 4,
        "kept": 2,
        "not_in_items": 0,
        "not_selected": 2,
    }
    assert header["not_in_items_ids"] == []


def test_a_selected_id_missing_from_the_items_is_counted_not_fatal(tmp_path):
    """Check that a selected id with no item is counted and named; the rest kept."""
    selection, items_file = make_inputs(
        tmp_path, [("alpha", "alpha-1"), ("alpha", "alpha-9")]
    )
    out = out_dir(tmp_path)
    assert call(selection, items_file, out) == 0
    header = json.loads((out / "filter_header.json").read_bytes())
    assert header["counts"]["kept"] == 1
    assert header["counts"]["not_in_items"] == 1
    assert header["not_in_items_ids"] == ["alpha-9"]
    expected = (item_line("alpha", "alpha-1") + "\n").encode("utf-8")
    assert (out / "items.jsonl").read_bytes() == expected


def test_the_output_of_a_join_is_filtered_unchanged(tmp_path):
    """Check the two steps in a row: the join's own lines are kept as written."""
    weak = [
        {"id": f"alpha-{n}", "client": "alpha", "labels": [], "queue_reason": "agree"}
        for n in (1, 2, 3)
    ]
    corpus = [
        {"id": "alpha-1", "client": "alpha", "title": "synthetic title one"},
        {"id": "alpha-2", "client": "alpha", "title": None},
        {"id": "alpha-3", "client": "alpha", "title": "synthetic title three"},
    ]
    for name, rows in (("weak", weak), ("corpus", corpus)):
        text = "".join(json.dumps(row) + "\n" for row in rows)
        (tmp_path / f"{name}.jsonl").write_bytes(text.encode("utf-8"))
    joined = tmp_path / "handoff" / "local" / "joined"
    argv = ["join", "--weak", str(tmp_path / "weak.jsonl"), "--class-by-queue"]
    argv += ["--corpus", str(tmp_path / "corpus.jsonl"), "--out", str(joined)]
    assert join_items.main(argv) == 0
    selection, _ = make_inputs(tmp_path, [("alpha", "alpha-2"), ("alpha", "alpha-3")])
    out = out_dir(tmp_path)
    assert call(selection, joined / "items.jsonl", out) == 0
    lines = (joined / "items.jsonl").read_bytes().splitlines(keepends=True)
    assert len(lines) == 2
    assert (out / "items.jsonl").read_bytes() == lines[1]
    header = json.loads((out / "filter_header.json").read_bytes())
    assert header["not_in_items_ids"] == ["alpha-2"]


# Refused inputs.


@pytest.mark.parametrize("where", ["selection", "items"])
def test_a_duplicate_id_exits_2_and_writes_nothing(tmp_path, capsys, where):
    """Check that a duplicate id in either file exits 2 with one line, no output."""
    selected = [("alpha", "alpha-1")]
    items = list(ITEMS)
    if where == "selection":
        selected.append(("alpha", "alpha-1"))
    else:
        items.append(("alpha", "alpha-1"))
    selection, items_file = make_inputs(tmp_path, selected, items)
    out = out_dir(tmp_path)
    assert call(selection, items_file, out) == 2
    assert f"{where}: duplicate id alpha-1" in one_line(capsys)
    assert not out.exists()


def test_a_client_conflict_exits_2_and_writes_nothing(tmp_path, capsys):
    """Check that a selected client that differs from the item's source is refused."""
    selection, items_file = make_inputs(tmp_path, [("beta", "alpha-1")])
    out = out_dir(tmp_path)
    assert call(selection, items_file, out) == 2
    assert "alpha-1: the client differs between the files" in one_line(capsys)
    assert not out.exists()


def test_an_empty_selection_exits_1_and_writes_nothing(tmp_path, capsys):
    """Check that a selection with a header and no row is refused."""
    selection, items_file = make_inputs(tmp_path, [])
    out = out_dir(tmp_path)
    assert call(selection, items_file, out) == 1
    assert "the selection has no id" in one_line(capsys)
    assert not out.exists()


@pytest.mark.parametrize(
    "case, message",
    [
        ("no selection", "cannot read the selection (FileNotFoundError)"),
        ("no items", "cannot read the items (FileNotFoundError)"),
        ("selection not UTF-8", "the selection is not UTF-8"),
        ("items not UTF-8", "the items file is not UTF-8"),
    ],
)
def test_an_unreadable_input_exits_1_with_one_line(tmp_path, capsys, case, message):
    """Check that an input that cannot be read or decoded is refused, no output."""
    selection, items_file = make_inputs(tmp_path, [("alpha", "alpha-1")])
    path = selection if "selection" in case else items_file
    if case.startswith("no "):
        path.unlink()
    else:
        path.write_bytes(bytes([0xFF, 0xFE, 0x7B]))
    out = out_dir(tmp_path)
    assert call(selection, items_file, out) == 1
    assert message in one_line(capsys)
    assert not out.exists()


@pytest.mark.parametrize(
    "line, message",
    [
        ('{"id": "alpha-2",', "items line 2: not valid JSON"),
        ("[]", "items line 2: not a JSON object"),
        ('{"id": 2, "source": "alpha"}', "items line 2: bad id or source"),
        ('{"id": "alpha-2", "source": ""}', "items line 2: bad id or source"),
    ],
    ids=["not-json", "not-an-object", "bad-id", "bad-source"],
)
def test_a_bad_items_line_exits_1_and_writes_nothing(tmp_path, capsys, line, message):
    """Check that a bad items line is refused by its line number."""
    selection, items_file = make_inputs(tmp_path, [("alpha", "alpha-1")])
    good = item_line("alpha", "alpha-1") + "\n"
    items_file.write_bytes((good + line + "\n").encode("utf-8"))
    out = out_dir(tmp_path)
    assert call(selection, items_file, out) == 1
    assert message in one_line(capsys)
    assert not out.exists()


@pytest.mark.parametrize(
    "case, message",
    [
        ("items without id", "items line 1: no key id"),
        ("items without source", "items line 1: no key source"),
        ("selection without id", "the selection has no column id"),
        ("selection without client", "the selection has no column client"),
    ],
)
def test_a_missing_id_or_source_column_exits_1(tmp_path, capsys, case, message):
    """Check that a missing key or column in either input is refused, no output."""
    selection, items_file = make_inputs(tmp_path, [("alpha", "alpha-1")])
    if case.startswith("items"):
        dropped = "id" if case == "items without id" else "source"
        item = {"id": "alpha-1", "source": "alpha", "text": "synthetic title"}
        del item[dropped]
        items_file.write_bytes((json.dumps(item) + "\n").encode("utf-8"))
    else:
        header = "client,key" if case == "selection without id" else "key,id"
        selection.write_bytes((header + "\nalpha,alpha-1\n").encode("utf-8"))
    out = out_dir(tmp_path)
    assert call(selection, items_file, out) == 1
    assert message in one_line(capsys)
    assert not out.exists()


@pytest.mark.parametrize(
    "case, message",
    [
        ("short row", "selection line 2: bad id or client"),
        ("field too long", "the selection is not a valid CSV file"),
    ],
)
def test_a_bad_selection_row_exits_1_and_writes_nothing(
    tmp_path, capsys, case, message
):
    """Check that a row with no id, or one the csv module refuses, is refused."""
    selection, items_file = make_inputs(tmp_path, [("alpha", "alpha-1")])
    row = "alpha" if case == "short row" else "a" * (csv.field_size_limit() + 1)
    selection.write_bytes(f"client,id\n{row}\n".encode())
    out = out_dir(tmp_path)
    assert call(selection, items_file, out) == 1
    assert message in one_line(capsys)
    assert not out.exists()


@pytest.mark.parametrize(
    "items, message",
    [
        ([], "the items file has no item"),
        ([("beta", "beta-1")], "no selected id has an item"),
    ],
    ids=["empty-items", "none-selected"],
)
def test_nothing_to_keep_exits_1_and_writes_nothing(tmp_path, capsys, items, message):
    """Check that an empty items file, or one with no selected id, is refused."""
    selection, items_file = make_inputs(tmp_path, [("alpha", "alpha-1")], items)
    out = out_dir(tmp_path)
    assert call(selection, items_file, out) == 1
    assert message in one_line(capsys)
    assert not out.exists()


# The out folder and the write.


@pytest.mark.parametrize(
    "parts",
    [("elsewhere", "filtered"), ("foreign", "handoff", "local", "filtered")],
    ids=["elsewhere", "foreign-local"],
)
def test_an_out_folder_outside_the_projects_local_exits_1(tmp_path, capsys, parts):
    """Check that the items are never written outside the project's handoff/local/."""
    selection, items_file = make_inputs(tmp_path, [("alpha", "alpha-1")])
    out = tmp_path.joinpath(*parts)
    assert call(selection, items_file, out) == 1
    assert "the out folder must be under handoff/local/" in one_line(capsys)
    assert not (tmp_path / parts[0]).exists()


@pytest.mark.parametrize("name", ["items.jsonl", "keep.txt"])
def test_a_non_empty_out_folder_is_refused_and_kept(tmp_path, capsys, name):
    """Check that a folder that holds any file exits 1 and is left as it was."""
    selection, items_file = make_inputs(tmp_path, [("alpha", "alpha-1")])
    out = out_dir(tmp_path)
    out.mkdir(parents=True)
    (out / name).write_bytes(PLACEHOLDER)
    assert call(selection, items_file, out) == 1
    assert "the out folder must be empty or absent" in one_line(capsys)
    assert [p.name for p in out.iterdir()] == [name]
    assert (out / name).read_bytes() == PLACEHOLDER


# Fails before the change: the PermissionError is not caught.
def test_an_out_folder_that_cannot_be_listed_exits_1(tmp_path, monkeypatch, capsys):
    """Check that an out folder the system will not list is refused with one line."""
    selection, items_file = make_inputs(tmp_path, [("alpha", "alpha-1")])
    out = out_dir(tmp_path)
    out.mkdir(parents=True)

    def refuse(self):
        """Refuse to list a folder, as the system does without read access."""
        raise PermissionError(f"synthetic: no access to {self}")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "iterdir", refuse)
        assert call(selection, items_file, out) == 1
    err = one_line(capsys)
    assert err == "filter_items: cannot read the out folder: PermissionError\n"
    assert list(out.iterdir()) == []


def test_an_output_that_appears_after_the_check_is_not_replaced(
    tmp_path, monkeypatch, capsys
):
    """Check that a file made after the folder check is kept, and nothing is added."""
    selection, items_file = make_inputs(tmp_path, [("alpha", "alpha-1")])
    out = out_dir(tmp_path)
    real_check_out = join_items.check_out

    def check_then_race(path):
        """Pass the check, then let a second run put items.jsonl in place."""
        checked = real_check_out(path)
        out.mkdir(parents=True)
        (out / "items.jsonl").write_bytes(PLACEHOLDER)
        return checked

    monkeypatch.setattr(join_items, "check_out", check_then_race)
    assert call(selection, items_file, out) == 1
    assert "cannot write the outputs (FileExistsError)" in one_line(capsys)
    assert [p.name for p in out.iterdir()] == ["items.jsonl"]
    assert (out / "items.jsonl").read_bytes() == PLACEHOLDER


def test_no_hard_links_exits_1_and_leaves_nothing(tmp_path, monkeypatch, capsys):
    """Check that a file system without hard links is refused with one line."""
    selection, items_file = make_inputs(tmp_path, [("alpha", "alpha-1")])
    out = out_dir(tmp_path)

    def no_links(src, dst):
        """Refuse every link, as a file system without hard links does."""
        raise OSError(errno.EPERM, "synthetic: no hard links")

    monkeypatch.setattr(os, "link", no_links)
    assert call(selection, items_file, out) == 1
    assert "file system cannot make hard links" in one_line(capsys)
    assert not out.exists()


# The module.


def test_the_step_uses_the_one_join_items_module():
    """Check that the folder check and the write helper are join_items' own."""
    assert filter_items.join_items is join_items
    assert filter_items.atomic_write is join_items.atomic_write


def test_the_step_runs_as_a_script(tmp_path):
    """Check that ``python <file> --help`` exits 0, run from outside the tree."""
    result = subprocess.run(
        [sys.executable, str(SOURCE_FILE), "--help"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout.startswith("usage:")
