"""Tests for ml/labelling/join_items.py (L115a).

Synthetic fixtures only: every title here is written for this file. No test
connects a socket.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import socket
import sys
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
ML_DIR = TESTS_DIR.parent
SOURCE_FILE = ML_DIR / "labelling" / "join_items.py"
LABEL_BATCH_FILE = ML_DIR / "labelling" / "label_batch.py"
NETWORK_MODULES = {"socket", "http", "urllib", "requests", "httpx"}

# label_batch.py check_item_row (:271-289 at sha256 3dd01c0c; the file is not on
# base 1849525c), copied: the reader needs these three as non-empty strings
# (:278-285); "class" is optional, a string with no "|" (:276, :286-287).
ITEM_REQUIRED = ("id", "text", "source")
ITEM_OPTIONAL = ("class",)


def _load(name, path):
    # ml/ has no package setting for pytest, so modules are loaded from their path.
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


join_items = _load("civicwindow_ml_labelling_join_items", SOURCE_FILE)


# ---------------------------------------------------------------- fixtures


def weak_row(record_id, client, queue_reason="keyword_only", labels=("housing",)):
    """Return a synthetic weak_labels.jsonl row."""
    return {
        "id": record_id,
        "client": client,
        "labels": sorted(labels),
        "fired": [],
        "queue_reason": queue_reason,
    }


def corpus_row(record_id, client, title):
    """Return a synthetic corpus.jsonl row."""
    return {"id": record_id, "client": client, "title": title, "MatterId": 1}


def write_jsonl(path, rows):
    """Write `rows` to `path` as JSONL; return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    path.write_bytes(text.encode("utf-8"))
    return path


WEAK = [
    weak_row("synthbeta-5", "synthbeta", "conflict"),
    weak_row("synthalpha-3", "synthalpha", "agree"),
    weak_row("synthalpha-12", "synthalpha", "no_rule", labels=()),
    weak_row("synthalpha-7", "synthalpha", "category_only"),
    weak_row("synthbeta-9", "synthbeta", "keyword_only"),
]
CORPUS = [
    corpus_row("synthalpha-3", "synthalpha", "Synthetic title of alpha three"),
    corpus_row("synthalpha-7", "synthalpha", None),
    corpus_row("synthalpha-12", "synthalpha", "Synthetic title of alpha twelve"),
    corpus_row("synthbeta-5", "synthbeta", "Synthetic title of beta five"),
    corpus_row("synthbeta-8", "synthbeta", "Synthetic title only in the corpus"),
]
TITLES = [row["title"] for row in CORPUS if row["title"]]


@pytest.fixture
def inputs(tmp_path):
    """Return (root, weak, corpus) for the synthetic input files."""
    weak = write_jsonl(tmp_path / "in" / "weak_labels.jsonl", WEAK)
    corpus = write_jsonl(tmp_path / "in" / "corpus.jsonl", CORPUS)
    return tmp_path, weak, corpus


def local_out(root, name="out"):
    """Return an out folder under handoff/local/ in `root`."""
    return root / "handoff" / "local" / name


def join_args(weak, corpus, out):
    """Return the command line for one join."""
    return ["join", "--weak", str(weak), "--corpus", str(corpus), "--out", str(out)]


def run_join(weak, corpus, out, *extra):
    """Run one join; return its exit code."""
    return join_items.main([*join_args(weak, corpus, out), *extra])


def read_items(out):
    """Return the rows of items.jsonl in `out`."""
    lines = (out / "items.jsonl").read_text("utf-8").splitlines()
    return [json.loads(line) for line in lines]


def read_header(out):
    """Return join_header.json in `out`."""
    return json.loads((out / "join_header.json").read_text("utf-8"))


# A match.


def test_matching_ids_become_reader_items(inputs):
    """Check that each joinable id becomes an {id, text, source} item."""
    root, weak, corpus = inputs
    out = local_out(root)
    assert run_join(weak, corpus, out) == 0
    assert read_items(out) == [
        {
            "id": "synthalpha-12",
            "text": "Synthetic title of alpha twelve",
            "source": "synthalpha",
        },
        {
            "id": "synthalpha-3",
            "text": "Synthetic title of alpha three",
            "source": "synthalpha",
        },
        {
            "id": "synthbeta-5",
            "text": "Synthetic title of beta five",
            "source": "synthbeta",
        },
    ]
    assert sorted(p.name for p in out.iterdir()) == sorted(join_items.OUTPUT_FILES)


def test_class_by_queue_puts_a_class_on_every_item(inputs):
    """Check that --class-by-queue sets each item's class to its queue reason."""
    root, weak, corpus = inputs
    out = local_out(root)
    assert run_join(weak, corpus, out, "--class-by-queue") == 0
    classes = {item["id"]: item["class"] for item in read_items(out)}
    assert classes == {
        "synthalpha-12": "no_rule",
        "synthalpha-3": "agree",
        "synthbeta-5": "conflict",
    }


def assert_fits_check_item_row(items):
    """Apply the copied reader rules: check_item_row and load_items (:302-315)."""
    for item in items:
        assert set(ITEM_REQUIRED) <= set(item) <= {*ITEM_REQUIRED, *ITEM_OPTIONAL}
        assert isinstance(item["id"], str) and item["id"]
        assert "\n" not in item["id"] and "\r" not in item["id"]
        for key in ("text", "source"):
            assert isinstance(item[key], str) and item[key].strip()
        stratum = item.get("class", "")
        assert isinstance(stratum, str) and "|" not in stratum
    ids = [item["id"] for item in items]
    assert ids and ids == sorted(set(ids))
    # All or none (:304-309), on the stripped class that :289 returns.
    assert len({bool(item.get("class", "").strip()) for item in items}) == 1


# J-5: a static check that runs in every phase, with no skip.
@pytest.mark.parametrize("extra", [(), ("--class-by-queue",)], ids=["plain", "class"])
def test_the_items_fit_check_item_row(extra, inputs):
    """Check the joined items against the copied check_item_row rules."""
    root, weak, corpus = inputs
    out = local_out(root)
    assert run_join(weak, corpus, out, *extra) == 0
    assert_fits_check_item_row(read_items(out))


@pytest.mark.parametrize(
    "bad",
    [
        {"id": "s-1", "source": "s"},
        {"id": "s-1", "text": " ", "source": "s"},
        {"id": "s-1", "text": "t", "source": "s", "class": "a|b"},
        {"id": "s-1", "text": "t", "source": "s", "labels": []},
    ],
    ids=["no-text", "blank-text", "pipe-class", "extra-field"],
)
def test_the_static_check_refuses_a_row_the_reader_refuses(bad):
    """Check that the static check fails on each row the reader refuses."""
    with pytest.raises(AssertionError):
        assert_fits_check_item_row([bad])


def check_item_row_gets(source):
    """Map each key check_item_row reads by row.get to whether it has a default."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef) and node.name == "check_item_row":
            return {
                call.args[0].value: len(call.args) > 1
                for call in ast.walk(node)
                if isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and call.func.attr == "get"
                and isinstance(call.func.value, ast.Name)
                and call.func.value.id == "row"
                and call.args
                and isinstance(call.args[0], ast.Constant)
            }
    return None


# The AST guard on the copy: runs where label_batch.py sits in ml/labelling/.
@pytest.mark.skipif(not LABEL_BATCH_FILE.is_file(), reason="label_batch.py absent")
def test_the_copied_fields_equal_check_item_row():
    """Check the copied field lists against check_item_row in label_batch.py."""
    # Read by parsing, as test_build_corpus.py does for MATTER_FIELDS.
    gets = check_item_row_gets(LABEL_BATCH_FILE.read_text(encoding="utf-8"))
    expected = dict.fromkeys(ITEM_REQUIRED, False)
    expected.update(dict.fromkeys(ITEM_OPTIONAL, True))
    assert gets == expected


def test_two_runs_give_byte_identical_outputs(inputs):
    """Check that two joins of the same inputs give byte-identical outputs."""
    root, weak, corpus = inputs
    outs = [local_out(root, "a"), local_out(root, "b")]
    for out in outs:
        assert run_join(weak, corpus, out) == 0
    for name in join_items.OUTPUT_FILES:
        assert (outs[0] / name).read_bytes() == (outs[1] / name).read_bytes()


# A missing id is a counted refusal.


def test_missing_and_null_title_ids_are_counted_refusals(inputs):
    """Check that missing and null-title ids are refused, listed and counted."""
    root, weak, corpus = inputs
    out = local_out(root)
    assert run_join(weak, corpus, out) == 0
    header = read_header(out)
    assert header["refused_ids"] == {
        "missing_in_corpus": ["synthbeta-9"],
        "null_title": ["synthalpha-7"],
    }
    assert header["counts"] == {
        "weak_labels": 5,
        "corpus": 5,
        "joined": 3,
        "refused": {"missing_in_corpus": 1, "null_title": 1},
        "missing_in_weak": 1,
    }
    joined = {item["id"] for item in read_items(out)}
    assert joined.isdisjoint({"synthbeta-9", "synthalpha-7", "synthbeta-8"})


def test_no_joinable_id_exits_2_and_writes_nothing(tmp_path):
    """Check that inputs with no shared id exit 2 and write nothing."""
    weak = write_jsonl(tmp_path / "w.jsonl", [weak_row("synthalpha-1", "synthalpha")])
    corpus = write_jsonl(
        tmp_path / "c.jsonl", [corpus_row("synthalpha-2", "synthalpha", "Synth x")]
    )
    out = local_out(tmp_path)
    assert run_join(weak, corpus, out) == 2
    assert not out.exists()


# A duplicate id is refused.


@pytest.mark.parametrize("which", ["weak", "corpus"])
def test_a_duplicate_id_is_refused_naming_the_id_only(which, tmp_path, capsys):
    """Check that a repeated id in either file exits 2, naming the id only."""
    weak_rows = [weak_row("synthalpha-4", "synthalpha")]
    corpus_rows = [corpus_row("synthalpha-4", "synthalpha", "Synthetic dup title")]
    if which == "weak":
        weak_rows = weak_rows * 2
    else:
        corpus_rows = corpus_rows * 2
    weak = write_jsonl(tmp_path / "w.jsonl", weak_rows)
    corpus = write_jsonl(tmp_path / "c.jsonl", corpus_rows)
    out = local_out(tmp_path)
    assert run_join(weak, corpus, out) == 2
    assert not out.exists()
    err = capsys.readouterr().err
    assert "synthalpha-4" in err
    assert "Synthetic" not in err


def test_a_client_mismatch_is_refused(tmp_path, capsys):
    """Check that one id under two clients exits 2 and writes nothing."""
    weak = write_jsonl(tmp_path / "w.jsonl", [weak_row("synthalpha-4", "synthalpha")])
    corpus = write_jsonl(
        tmp_path / "c.jsonl", [corpus_row("synthalpha-4", "synthbeta", "Synthetic")]
    )
    out = local_out(tmp_path)
    assert run_join(weak, corpus, out) == 2
    assert not out.exists()
    assert "synthalpha-4" in capsys.readouterr().err


# No text in the header.


def test_the_header_holds_no_title(inputs):
    """Check that the header holds no title, in any case, and the input hashes."""
    root, weak, corpus = inputs
    out = local_out(root)
    assert run_join(weak, corpus, out, "--class-by-queue") == 0
    header_text = (out / "join_header.json").read_text("utf-8")
    assert len(TITLES) == 4
    for title in TITLES:
        assert title.casefold() not in header_text.casefold()
    header = read_header(out)
    assert header["weak_labels_sha256"] == hashlib.sha256(weak.read_bytes()).hexdigest()
    assert header["corpus_sha256"] == hashlib.sha256(corpus.read_bytes()).hexdigest()
    assert header["code_sha256"] == hashlib.sha256(SOURCE_FILE.read_bytes()).hexdigest()


# The out folder.


def test_an_out_folder_outside_handoff_local_is_refused(inputs, capsys):
    """Check that an out folder outside handoff/local/ exits 2."""
    root, weak, corpus = inputs
    out = root / "elsewhere" / "out"
    assert run_join(weak, corpus, out) == 2
    assert not out.exists()
    assert "handoff/local" in capsys.readouterr().err


def test_a_non_empty_out_folder_is_refused(inputs):
    """Check that a non-empty out folder exits 2 and is left as it was."""
    root, weak, corpus = inputs
    out = local_out(root)
    out.mkdir(parents=True)
    (out / "keep.txt").write_bytes(b"x")
    assert run_join(weak, corpus, out) == 2
    assert [p.name for p in out.iterdir()] == ["keep.txt"]


# No network module.


def test_no_network_module_is_imported():
    """Check that join_items.py imports no network module."""
    tree = ast.parse(SOURCE_FILE.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    assert names.isdisjoint(NETWORK_MODULES)


class NetworkBlockedError(RuntimeError):
    """Raised on any socket connect."""


def _refuse(*args, **kwargs):
    raise NetworkBlockedError("a test tried to connect a socket")


# J-8: as test_weak_labels.py :392-397.
def test_the_join_never_connects_a_socket(inputs, monkeypatch):
    """Check that a join passes with every socket connect refused."""
    monkeypatch.setattr(socket.socket, "connect", _refuse)
    root, weak, corpus = inputs
    out = local_out(root)
    assert run_join(weak, corpus, out, "--class-by-queue") == 0
    assert read_items(out)
    with socket.socket() as sock, pytest.raises(NetworkBlockedError):
        sock.connect(("127.0.0.1", 9))
