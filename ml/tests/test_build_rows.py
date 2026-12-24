# Enforcement: pytest runs this file; Ruff checks it in the python-checks job of CI.
"""Tests B-1 to B-29 for ml/labelling/build_rows.py (the training-row builder).

Every fixture is synthetic and made in tmp_path: invented ids, invented titles
carrying the marker ZZ-SECRET-TEXT, and the thirteen taxonomy v1 label ids. No
record is read. The labels-file key names come from the builder's constants,
and two tests spell them out.
"""

from __future__ import annotations

import hashlib
import json
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from ml.labelling import build_rows as br
from ml.labelling import check_labels

data = br.data
MARK = "ZZ-SECRET-TEXT"


class NetworkBlockedError(RuntimeError):
    """Raised by any network call made while a test runs."""


def _blocked(*args: object, **kwargs: object) -> None:
    """Refuse a network call."""
    raise NetworkBlockedError("network access is blocked in these tests")


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Block socket connects and name lookups for every test."""
    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
    monkeypatch.setattr(socket, "getaddrinfo", _blocked)


# Synthetic fixtures (F-L labels rows, F-C corpus rows).


def lab(item_id: str, labels: Any, decision: str = "confirm") -> dict[str, Any]:
    """Return one synthetic labels row; client and reason code are ignored."""
    return {
        br.ID_KEY: item_id,
        br.LABELS_KEY: labels,
        br.DECISION_KEY: decision,
        "client": "client-a",
        "reason_code": None,
    }


def doc(item_id: str, title: Any = None) -> dict[str, Any]:
    """Return one synthetic corpus row; the default title carries the marker."""
    if title is None:
        title = f"{MARK} title of {item_id}"
    return {"id": item_id, "client": "client-a", "title": title}


OK_LABELS = [
    lab("syn-a", ["housing"]),
    lab("syn-b", ["zoning", "taxes"], "correct"),
    lab("syn-c", ["schools", "utilities", "public_space"]),
]
OK_CORPUS = [doc("syn-a"), doc("syn-b"), doc("syn-c")]
OK_IDS = ["syn-a", "syn-b", "syn-c"]
V1_HEADER = {br.HEADER_TAXONOMY_KEY: br.TAXONOMY_V1_SHA256, "item_count": 3}
OTHER_HEADER = {br.HEADER_TAXONOMY_KEY: "0" * 64, "item_count": 3}
NO_HEADER_FILE = object()
NO_SPLIT_FILE = object()
# The builder needs a held-out record, so the runner adds this row and a split
# that holds it out, unless a test gives its own split.
HELD_LABEL = lab("syn-held", ["housing"])


@dataclass
class Result:
    """One builder run: exit code, the --out path and the printed streams."""

    code: int
    out: Path
    stdout: str
    stderr: str

    def counts(self) -> dict[str, Any]:
        """Return the printed counts line."""
        return json.loads(self.stdout)


def _write(path: Path, rows: list[Any]) -> Path:
    """Write rows as JSON lines; a str row is written as it is (a raw line)."""
    lines = [row if isinstance(row, str) else json.dumps(row) for row in rows]
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    return path


def split_rows(labels: list[Any], *held: str) -> list[list[str]]:
    """Return split rows for the ids of the labels rows; ``held`` are held out."""
    ids = dict.fromkeys(
        row[br.ID_KEY] for row in labels if isinstance(row, dict) and br.ID_KEY in row
    )
    return [
        ["client-a", item_id, br.HELD_OUT if item_id in held else "train", "no"]
        for item_id in ids
    ]


def _write_split(path: Path, rows: list[list[str]]) -> Path:
    """Write the split's header line and its rows as CSV."""
    lines = [",".join(row) for row in [br.SPLIT_COLUMNS, *rows]]
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    return path


@pytest.fixture
def local(tmp_path: Path) -> Path:
    """Return an empty handoff/local folder under tmp_path."""
    folder = tmp_path / "handoff" / "local"
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def build(tmp_path: Path, local: Path, capsys: pytest.CaptureFixture[str]) -> Any:
    """Return a runner: write the inputs, call main, capture the output."""

    def runner(
        labels: list[Any],
        corpus: list[Any],
        out: Path | None = None,
        header: Any = None,
        split: Any = None,
    ) -> Result:
        if split is None:
            labels = [*labels, HELD_LABEL]
            split = split_rows(labels, "syn-held")
        labels_path = _write(tmp_path / "labels.jsonl", labels)
        corpus_path = _write(tmp_path / "corpus.jsonl", corpus)
        header_path = tmp_path / "labels_header.json"
        header = V1_HEADER if header is None else header
        if header is not NO_HEADER_FILE:
            header_path.write_text(json.dumps(header), encoding="utf-8")
        split_path = tmp_path / "split.csv"
        if isinstance(split, str):
            split_path.write_text(split, encoding="utf-8")
        elif split is not NO_SPLIT_FILE:
            _write_split(split_path, split)
        out = out if out is not None else local / "rows.jsonl"
        argv = ["--labels", str(labels_path), "--corpus", str(corpus_path)]
        argv += ["--header", str(header_path), "--split", str(split_path)]
        code = br.main([*argv, "--out", str(out)])
        captured = capsys.readouterr()
        return Result(code, out, captured.out, captured.err)

    return runner


def _rows(path: Path) -> list[dict[str, Any]]:
    """Read the output rows."""
    lines = path.read_text(encoding="ascii").splitlines()
    return [json.loads(line) for line in lines]


def _nothing_written(result: Result) -> bool:
    """Return True when --out does not exist and its folder holds no file."""
    folder = result.out.parent
    return not result.out.exists() and not (folder.is_dir() and any(folder.iterdir()))


# B-1, B-2: the kept rows and their shape.


def test_b1_kept_rows_have_id_text_labels(build: Any) -> None:
    """Check 3 rows with keys id, text, labels; text is the title; order is kept."""
    result = build(OK_LABELS, OK_CORPUS)
    assert result.code == 0
    rows = _rows(result.out)
    assert [set(row) for row in rows] == [{"id", "text", "labels"}] * 3
    assert [row["id"] for row in rows] == OK_IDS
    assert [row["text"] for row in rows] == [d["title"] for d in OK_CORPUS]
    assert [row["labels"] for row in rows] == [r[br.LABELS_KEY] for r in OK_LABELS]


def test_b2_output_loads_through_load_rows_and_multi_hot(build: Any) -> None:
    """Check load_rows reads the output and multi_hot accepts every row."""
    result = build(OK_LABELS, OK_CORPUS)
    rows = data.load_rows(result.out)
    assert len(rows) == 3
    for row in rows:
        vector = data.multi_hot(row["labels"])
        assert sum(vector) == len(row["labels"])


# The labels file's key names, spelled out: every other test uses the constants,
# so only these two fail if a constant stops matching the file.


def test_the_labels_file_key_names_are_the_ones_read(build: Any) -> None:
    """Check a row with the file's six literal keys is kept with its labels."""
    row = {
        "id": "syn-a",
        "client": "client-a",
        "labels": ["zoning", "taxes"],
        "label_source": "reviewed",
        "decision": "correct",
        "reason_code": "topic_missed",
    }
    result = build([row], OK_CORPUS)
    assert result.code == 0
    assert [kept["labels"] for kept in _rows(result.out)] == [["zoning", "taxes"]]


def test_a_confirm_row_with_only_reviewed_labels_stops(build: Any) -> None:
    """Check labels under the key reviewed_labels stop the build, nothing written."""
    row = {
        "id": "syn-d",
        "client": "client-a",
        "reviewed_labels": ["housing"],
        "label_source": "reviewed",
        "decision": "confirm",
        "reason_code": None,
    }
    result = build([*OK_LABELS, row], [*OK_CORPUS, doc("syn-d")])
    assert result.code == 2
    assert _nothing_written(result)
    assert "labels line 4: labels must be a list of str" in result.stderr


# B-3 to B-6: rows dropped and counted.


def _dropped(result: Result) -> dict[str, int]:
    """Return the printed dropped counts."""
    return result.counts()["dropped"]


def test_b3_none_fits_is_dropped_and_counted(build: Any) -> None:
    """Check a none_fits row is absent and counted; the other 3 are kept."""
    labels = [*OK_LABELS, lab("syn-nf", [], "none_fits")]
    result = build(labels, [*OK_CORPUS, doc("syn-nf")])
    assert result.code == 0
    assert result.counts()["kept"] == 3
    assert _dropped(result)["none_fits"] == 1
    assert "syn-nf" not in [row["id"] for row in _rows(result.out)]


def test_b3_none_fits_with_no_label_list_is_dropped(build: Any) -> None:
    """Check a none_fits row whose label value is null is dropped, not a stop."""
    labels = [*OK_LABELS, lab("syn-nf", None, "none_fits")]
    result = build(labels, OK_CORPUS)
    assert (result.code, _dropped(result)["none_fits"]) == (0, 1)


def test_b4_an_id_missing_in_the_corpus_is_dropped_and_counted(build: Any) -> None:
    """Check a labels id with no corpus row is absent and counted, never invented."""
    result = build([*OK_LABELS, lab("syn-miss", ["housing"])], OK_CORPUS)
    assert result.code == 0
    assert _dropped(result)["missing_in_corpus"] == 1
    assert [row["id"] for row in _rows(result.out)] == OK_IDS


def test_b4_null_title_is_not_a_drop_class() -> None:
    """Check null_title is gone from the drop classes."""
    assert "null_title" not in br.DROP_REASONS


def test_b5_an_unknown_label_id_is_fatal(build: Any) -> None:
    """Check a label outside taxonomy v1 exits 2 and writes nothing."""
    labels = [*OK_LABELS, lab("syn-unk", ["housing", "not_a_topic"])]
    result = build(labels, [*OK_CORPUS, doc("syn-unk")])
    assert result.code == 2
    assert _nothing_written(result)
    assert "not a v1 id" in result.stderr


def test_b5_an_unknown_label_in_a_none_fits_row_is_fatal(build: Any) -> None:
    """Check the v1 check covers every row, a none_fits row included."""
    labels = [*OK_LABELS, lab("syn-unk", ["not_a_topic"], "none_fits")]
    result = build(labels, OK_CORPUS)
    assert (result.code, _nothing_written(result)) == (2, True)


def test_b6_a_repeated_label_drops_the_row_and_is_counted(build: Any) -> None:
    """Check a row with a label twice is absent and counted."""
    labels = [*OK_LABELS, lab("syn-rep", ["housing", "housing"])]
    result = build(labels, [*OK_CORPUS, doc("syn-rep")])
    assert result.code == 0
    assert _dropped(result)["repeated_label"] == 1
    assert [row["id"] for row in _rows(result.out)] == OK_IDS


# B-7 to B-9: repeated ids are fatal; output ids are unique.


def test_b7_an_id_repeated_in_the_labels_is_fatal(build: Any) -> None:
    """Check a repeated labels id exits 2 and writes nothing."""
    labels = [*OK_LABELS, lab("syn-a", ["zoning"])]
    result = build(labels, OK_CORPUS)
    assert result.code == 2
    assert _nothing_written(result)
    assert "repeated in the labels file" in result.stderr


def test_b8_an_id_repeated_in_the_corpus_is_fatal(build: Any) -> None:
    """Check a repeated corpus id exits 2 and writes nothing."""
    result = build(OK_LABELS, [*OK_CORPUS, doc("syn-b", "another title")])
    assert result.code == 2
    assert _nothing_written(result)
    assert "repeated in the corpus file" in result.stderr


def test_b9_output_ids_are_unique(build: Any) -> None:
    """Check each output id appears once, with extra corpus rows present."""
    result = build(OK_LABELS, [*OK_CORPUS, doc("syn-x"), doc("syn-y")])
    ids = [row["id"] for row in _rows(result.out)]
    assert len(ids) == len(set(ids)) == 3


# B-10: printed lines hold counts only.


def test_b10_printed_lines_hold_counts_only(build: Any) -> None:
    """Check no title, marker or id is printed, on success or on a stop."""
    labels = [
        *OK_LABELS,
        lab("syn-nf", [], "none_fits"),
        lab("syn-miss", ["housing"]),
        lab("syn-rep", ["taxes", "taxes"]),
    ]
    corpus = [*OK_CORPUS, doc("syn-nf"), doc("syn-rep")]
    ok = build(labels, corpus)
    stop = build([*labels, lab("syn-a", ["zoning"])], corpus, ok.out.parent / "b")
    assert (ok.code, stop.code) == (0, 2)
    ids = {row["id"] for row in labels} | {row["id"] for row in corpus}
    for printed in (ok.stdout, ok.stderr, stop.stdout, stop.stderr):
        assert MARK not in printed
        assert not any(item_id in printed for item_id in ids)
    keys = {
        "label_rows",
        "kept",
        "dropped",
        "untitled_corpus_rows",
        "split_sha256",
        "out_sha256",
    }
    assert set(ok.counts()) == keys


# B-11: which classes are fatal.

FATAL_CASES = {
    "repeated id, labels": ([*OK_LABELS, lab("syn-a", ["zoning"])], OK_CORPUS),
    "repeated id, corpus": (OK_LABELS, [*OK_CORPUS, doc("syn-a")]),
    "unknown label id": (
        [*OK_LABELS, lab("syn-d", ["not_a_topic"])],
        [*OK_CORPUS, doc("syn-d")],
    ),
    "line not JSON": ([*OK_LABELS, "{not json"], OK_CORPUS),
    "row not an object": ([*OK_LABELS, '["syn-d"]'], OK_CORPUS),
    "no id": ([*OK_LABELS, {br.LABELS_KEY: ["housing"]}], OK_CORPUS),
    "bad decision": ([*OK_LABELS, lab("syn-d", ["housing"], "maybe")], OK_CORPUS),
    "no label key": (
        [*OK_LABELS, {br.ID_KEY: "syn-d", br.DECISION_KEY: "confirm"}],
        OK_CORPUS,
    ),
    "labels not a list": ([*OK_LABELS, lab("syn-d", "housing")], OK_CORPUS),
    "confirm with no label": ([*OK_LABELS, lab("syn-d", [])], OK_CORPUS),
    "no row kept": ([lab("syn-a", [], "none_fits")], OK_CORPUS),
    "no decision key": (
        [*OK_LABELS, {br.ID_KEY: "syn-d", br.LABELS_KEY: ["housing"]}],
        [*OK_CORPUS, doc("syn-d")],
    ),
    "corpus no id": (OK_LABELS, [*OK_CORPUS, {"title": "synthetic item"}]),
    "corpus no title": (OK_LABELS, [*OK_CORPUS, {"id": "syn-d"}]),
    "corpus null title": (
        [*OK_LABELS, lab("syn-d", ["housing"])],
        [*OK_CORPUS, {"id": "syn-d", "title": None}],
    ),
    "corpus empty title": (
        [*OK_LABELS, lab("syn-d", ["housing"])],
        [*OK_CORPUS, doc("syn-d", "  ")],
    ),
    "corpus line not JSON": (OK_LABELS, [*OK_CORPUS, "{not json"]),
    "all missing in corpus": ([lab("syn-m1", ["housing"])], OK_CORPUS),
    "all repeated label": (
        [lab("syn-a", ["housing", "housing"])],
        OK_CORPUS,
    ),
}

COUNTED_CASES = {
    "none_fits": ([*OK_LABELS, lab("syn-d", [], "none_fits")], OK_CORPUS),
    "missing_in_corpus": ([*OK_LABELS, lab("syn-d", ["housing"])], OK_CORPUS),
    "repeated_label": (
        [*OK_LABELS, lab("syn-d", ["housing", "housing"])],
        [*OK_CORPUS, doc("syn-d")],
    ),
}


@pytest.mark.parametrize("case", sorted(FATAL_CASES))
def test_b11_a_fatal_class_exits_2_and_writes_nothing(build: Any, case: str) -> None:
    """Check each fatal class exits 2, leaves no file and prints no count."""
    result = build(*FATAL_CASES[case])
    assert result.code == 2
    assert _nothing_written(result)
    assert result.stdout == ""
    assert result.stderr.startswith("build_rows: ")


@pytest.mark.parametrize("case", sorted(COUNTED_CASES))
def test_b11_a_counted_class_exits_0(build: Any, case: str) -> None:
    """Check each counted class exits 0 and counts one row beside the held-out one."""
    result = build(*COUNTED_CASES[case])
    assert result.code == 0
    assert _dropped(result)[case] == 1
    assert _dropped(result)["held_out"] == 1
    assert sum(_dropped(result).values()) == 2


# B-12: the counts add up.


def test_b12_counts_add_up(build: Any) -> None:
    """Check kept plus every dropped count equals the label rows read."""
    labels = [
        *OK_LABELS,
        lab("syn-nf", [], "none_fits"),
        lab("syn-miss", ["housing"]),
        lab("syn-rep", ["taxes", "taxes"]),
    ]
    corpus = [*OK_CORPUS, doc("syn-rep")]
    counts = build([*labels, ""], corpus).counts()
    assert counts["label_rows"] == len(labels) + 1 == 7
    assert counts["kept"] + sum(counts["dropped"].values()) == counts["label_rows"]
    assert counts["dropped"] == {
        "held_out": 1,
        "none_fits": 1,
        "missing_in_corpus": 1,
        "repeated_label": 1,
    }


# B-13: the label ids are the v1 set.


def test_b13_label_ids_are_the_v1_set_from_data(build: Any) -> None:
    """Check the builder uses data.LABEL_IDS itself, all 13 ids, each kept."""
    assert br.LABEL_IDS is data.LABEL_IDS
    assert len(br.LABEL_IDS) == 13
    labels = [lab(f"syn-{i}", [label]) for i, label in enumerate(br.LABEL_IDS)]
    corpus = [doc(f"syn-{i}") for i in range(len(br.LABEL_IDS))]
    result = build(labels, corpus)
    assert result.counts()["kept"] == 13
    assert {row["labels"][0] for row in _rows(result.out)} == set(br.LABEL_IDS)


def test_b13_label_ids_are_those_of_the_topic_list() -> None:
    """Check data.LABEL_IDS and NEW_TOPICS against the v1 file, in its order."""
    path = Path(__file__).resolve().parents[1] / "taxonomy" / "civic-topics-v1.md"
    topics, _ = check_labels.read_taxonomy(path)
    assert list(br.LABEL_IDS) == topics
    assert check_labels.NEW_TOPICS == set(br.LABEL_IDS[9:])


# B-14: output only under --out.


def test_b14_an_existing_out_is_refused_and_left_unchanged(
    build: Any, local: Path
) -> None:
    """Check an existing --out exits 2 and keeps its bytes."""
    out = local / "rows.jsonl"
    out.write_bytes(b"earlier run")
    result = build(OK_LABELS, OK_CORPUS, out)
    assert result.code == 2
    assert out.read_bytes() == b"earlier run"
    assert sorted(local.iterdir()) == [out]


def test_b11_out_exists_follows_the_out_pattern(build: Any, local: Path) -> None:
    """Check the sweep's OUT case: exit 2, same bytes, no file beside --out."""
    out = local / "rows.jsonl"
    out.write_bytes(b"earlier run")
    before = br.hashlib.sha256(out.read_bytes()).hexdigest()
    result = build(OK_LABELS, OK_CORPUS, out)
    assert result.code == 2
    assert br.hashlib.sha256(out.read_bytes()).hexdigest() == before
    assert sorted(local.iterdir()) == [out]
    assert result.stdout == ""


def test_b14_an_out_outside_handoff_local_is_refused(
    build: Any, tmp_path: Path
) -> None:
    """Check an --out not under handoff/local exits 2 and is not made."""
    result = build(OK_LABELS, OK_CORPUS, tmp_path / "rows.jsonl")
    assert result.code == 2
    assert not result.out.exists()


def test_b14_a_run_writes_only_the_out_file(build: Any, local: Path) -> None:
    """Check a run leaves exactly one file, --out, whose sha256 is printed."""
    result = build(OK_LABELS, OK_CORPUS)
    assert sorted(local.iterdir()) == [result.out]
    printed = result.counts()["out_sha256"]
    assert printed == br.hashlib.sha256(result.out.read_bytes()).hexdigest()


# B-15: every stop is found before the output is opened.

_OPENED: list[str] = []


@pytest.mark.parametrize(
    ("labels", "corpus", "header"),
    [
        (OK_LABELS, [*OK_CORPUS, doc("syn-c", "a later copy")], None),
        ([*OK_LABELS, lab("syn-z", ["not_a_topic"])], OK_CORPUS, None),
        ([*OK_LABELS, "{not json"], OK_CORPUS, None),
        ([lab("syn-a", [], "none_fits")], OK_CORPUS, None),
        (OK_LABELS, OK_CORPUS, OTHER_HEADER),
    ],
    ids=[
        "repeated corpus id last",
        "unknown label last",
        "bad line last",
        "no row kept",
        "header not v1",
    ],
)
def test_b15_the_fatal_checks_run_before_any_write(
    build: Any,
    monkeypatch: pytest.MonkeyPatch,
    labels: list,
    corpus: list,
    header: Any,
) -> None:
    """Check a stop placed after valid rows exits 2 and never opens the output.

    The valid rows come first, so a builder that wrote as it went would leave a
    partial file. The spy records every open of a path beside --out.
    """
    real_open = open

    def spy(path: Any, *args: Any, **kwargs: Any) -> Any:
        _OPENED.append(str(path))
        return real_open(path, *args, **kwargs)

    _OPENED.clear()
    monkeypatch.setattr(br, "open", spy, raising=False)
    result = build(labels, corpus, None, header)
    assert result.code == 2
    assert _nothing_written(result)
    assert not [p for p in _OPENED if Path(p).parent == result.out.parent]


def test_b15_the_spy_sees_the_output_open_on_a_good_run(
    build: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check the B-15 spy records the output's open, so its empty list means it."""
    real_open = open
    _OPENED.clear()

    def spy(path: Any, *args: Any, **kwargs: Any) -> Any:
        _OPENED.append(str(path))
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(br, "open", spy, raising=False)
    result = build(OK_LABELS, OK_CORPUS)
    assert result.code == 0
    assert [Path(p) for p in _OPENED] == [result.out]


# Rule 8, the taxonomy header check: only a v1 header passes.


def test_header_with_the_v1_sha_passes(build: Any) -> None:
    """Check a header holding the taxonomy v1 sha256 lets the run write its rows."""
    result = build(OK_LABELS, OK_CORPUS, None, V1_HEADER)
    assert result.code == 0
    assert result.counts()["kept"] == 3


def test_the_header_key_name_is_the_one_read(build: Any) -> None:
    """Check the literal key taxonomy_sha256 passes; the fixtures use the constant."""
    header = {"taxonomy_sha256": br.TAXONOMY_V1_SHA256}
    result = build(OK_LABELS, OK_CORPUS, None, header)
    assert result.code == 0
    assert result.counts()["kept"] == 3


@pytest.mark.parametrize(
    "header",
    [OTHER_HEADER, NO_HEADER_FILE, {"item_count": 3}, ["not", "an", "object"]],
    ids=["other taxonomy", "no header file", "no taxonomy key", "not an object"],
)
def test_header_not_v1_is_fatal(build: Any, header: Any) -> None:
    """Check a header without the taxonomy v1 sha256 exits 2 and writes nothing."""
    result = build(OK_LABELS, OK_CORPUS, None, header)
    assert result.code == 2
    assert _nothing_written(result)
    assert result.stdout == ""
    assert "0" * 64 not in result.stderr
    assert br.TAXONOMY_V1_SHA256 not in result.stderr


def test_header_mismatch_prints_the_class_only(build: Any) -> None:
    """Check a mismatch prints the class "taxonomy mismatch" and no sha value."""
    result = build(OK_LABELS, OK_CORPUS, None, OTHER_HEADER)
    assert result.stderr.strip() == "build_rows: stop: taxonomy mismatch"


def test_header_runs_before_the_out_check(build: Any, local: Path) -> None:
    """Check rule 8 runs first: a bad header stops even when --out exists."""
    out = local / "rows.jsonl"
    out.write_bytes(b"earlier run")
    result = build(OK_LABELS, OK_CORPUS, out, OTHER_HEADER)
    assert result.code == 2
    assert "taxonomy mismatch" in result.stderr
    assert out.read_bytes() == b"earlier run"


def test_header_v1_sha_is_the_full_taxonomy_hash() -> None:
    """Check the pinned value is the sha256 of the v1 file with LF line ends."""
    path = Path(__file__).resolve().parents[1] / "taxonomy" / "civic-topics-v1.md"
    lf = path.read_bytes().replace(b"\r\n", b"\n")
    assert br.TAXONOMY_V1_SHA256 == hashlib.sha256(lf).hexdigest()


def _fatal(result: Result) -> None:
    """Assert the B-15 pattern: exit 2, nothing written, no count, no text."""
    assert result.code == 2
    assert _nothing_written(result)
    assert result.stdout == ""
    assert MARK not in result.stderr


# B-16: a row of either input missing a needed key is fatal.

B16_CASES = {
    "labels no id": (
        [*OK_LABELS, {br.LABELS_KEY: ["housing"], br.DECISION_KEY: "confirm"}],
        OK_CORPUS,
    ),
    "labels no label list": (
        [*OK_LABELS, {br.ID_KEY: "syn-d", br.DECISION_KEY: "confirm"}],
        [*OK_CORPUS, doc("syn-d")],
    ),
    "labels no decision": (
        [*OK_LABELS, {br.ID_KEY: "syn-d", br.LABELS_KEY: ["housing"]}],
        [*OK_CORPUS, doc("syn-d")],
    ),
    "corpus no id": (OK_LABELS, [*OK_CORPUS, {"title": f"{MARK} no id"}]),
    "corpus no title": (OK_LABELS, [*OK_CORPUS, {"id": "syn-d"}]),
}


@pytest.mark.parametrize("case", sorted(B16_CASES))
def test_b16_a_row_missing_a_needed_key_is_fatal(build: Any, case: str) -> None:
    """Check each missing needed key, labels or corpus side, exits 2 unwritten."""
    _fatal(build(*B16_CASES[case]))


# Untitled corpus rows: skipped and counted with no labels row, fatal with one.

UNTITLED = {"null": None, "empty": "", "only spaces": "   "}
UNTITLED_CORPUS = [
    {"id": f"syn-u{i}", "client": "client-a", "title": title}
    for i, title in enumerate(UNTITLED.values())
]
NUMBER_TITLE = 987654321
BAD_TITLE_ROWS = {
    "no title key": {"id": "syn-u", "client": "client-a"},
    "number title": {"id": "syn-u", "client": "client-a", "title": NUMBER_TITLE},
}


def _untitled_with_label(title: Any, decision: str) -> tuple[list, list]:
    """Return labels and corpus rows where one untitled row has a labels row."""
    labels = [] if decision == "none_fits" else ["housing"]
    row = {"id": "syn-u", "client": "client-a", "title": title}
    return [*OK_LABELS, lab("syn-u", labels, decision)], [*OK_CORPUS, row]


def test_untitled_rows_with_no_labels_row_are_skipped_and_counted(
    build: Any, local: Path
) -> None:
    """Check three untitled rows are counted and leave the output unchanged."""
    plain = build(OK_LABELS, OK_CORPUS, local / "plain.jsonl")
    result = build(OK_LABELS, [*UNTITLED_CORPUS, *OK_CORPUS])
    assert (plain.code, result.code) == (0, 0)
    assert plain.counts()["untitled_corpus_rows"] == 0
    assert result.counts()["untitled_corpus_rows"] == 3
    assert result.out.read_bytes() == plain.out.read_bytes()


@pytest.mark.parametrize("decision", br.DECISIONS)
@pytest.mark.parametrize("title", UNTITLED.values(), ids=UNTITLED.keys())
def test_an_untitled_row_with_a_labels_row_is_fatal(
    build: Any, title: Any, decision: str
) -> None:
    """Check each untitled form stops the build, whatever the decision."""
    result = build(*_untitled_with_label(title, decision))
    _fatal(result)
    assert "corpus line 4: no title, but it has a labels row" in result.stderr


@pytest.mark.parametrize(
    ("case", "message"),
    [
        ("no title key", "corpus line 4: no title key"),
        ("number title", "corpus line 4: the title must be a str or null"),
    ],
)
def test_a_malformed_title_with_no_labels_row_is_fatal(
    build: Any, case: str, message: str
) -> None:
    """Check a missing title key and a number title stop the build."""
    result = build(OK_LABELS, [*OK_CORPUS, BAD_TITLE_ROWS[case]])
    _fatal(result)
    assert message in result.stderr


def test_the_title_checks_print_no_id_and_no_title(build: Any, local: Path) -> None:
    """Check the skipped, untitled and malformed cases print no id or title."""
    skipped = [*OK_CORPUS, *UNTITLED_CORPUS]
    ok = build(OK_LABELS, skipped, local / "ok.jsonl")
    stops = [
        build(*_untitled_with_label(title, decision))
        for title in UNTITLED.values()
        for decision in br.DECISIONS
    ]
    stops += [build(OK_LABELS, [*OK_CORPUS, row]) for row in BAD_TITLE_ROWS.values()]
    assert ok.code == 0
    assert [stop.code for stop in stops] == [2] * 11
    for result in (ok, *stops):
        printed = result.stdout + result.stderr
        assert "syn-" not in printed
        assert MARK not in printed
        assert str(NUMBER_TITLE) not in printed


# B-18: a line that is not JSON, in either file, is fatal.


@pytest.mark.parametrize("which", ["labels", "corpus"])
def test_b18_a_line_that_is_not_json_is_fatal(build: Any, which: str) -> None:
    """Check a non-JSON line exits 2 and names the class, not the line's text."""
    bad = "{not json " + MARK
    labels = [*OK_LABELS, bad] if which == "labels" else OK_LABELS
    corpus = [*OK_CORPUS, bad] if which == "corpus" else OK_CORPUS
    result = build(labels, corpus)
    _fatal(result)
    assert f"{which} line 4: not valid JSON" in result.stderr


# B-19: all rows dropped is fatal (rule 7).


@pytest.mark.parametrize(
    "labels",
    [
        [lab("syn-a", [], "none_fits"), lab("syn-b", [], "none_fits")],
        [lab("syn-m1", ["housing"]), lab("syn-m2", ["zoning"])],
        [lab("syn-a", ["housing", "housing"]), lab("syn-b", ["taxes", "taxes"])],
    ],
    ids=["all none_fits", "all missing in corpus", "all repeated label"],
)
def test_b19_all_rows_dropped_is_fatal(build: Any, labels: list) -> None:
    """Check a run that keeps no row exits 2 and leaves no empty file."""
    result = build(labels, OK_CORPUS)
    _fatal(result)
    assert "no row kept" in result.stderr


# B-24: the header check runs first, before a duplicate id is found.


def test_b24_the_header_check_runs_first(build: Any) -> None:
    """Check a bad header with a repeated labels id prints taxonomy mismatch."""
    labels = [*OK_LABELS, lab("syn-a", ["zoning"])]
    result = build(labels, OK_CORPUS, None, OTHER_HEADER)
    _fatal(result)
    assert result.stderr.strip() == "build_rows: stop: taxonomy mismatch"
    assert "repeated" not in result.stderr


# B-25 to B-29: the split. No held-out record reaches the training rows.


def test_b25_no_held_out_id_reaches_the_training_rows(build: Any) -> None:
    """Check the output holds the train ids only, with the columns spelled out."""
    split = (
        "client,id,split,second_review\n"
        "client-a,syn-a,train,no\n"
        "client-a,syn-b,held_out,no\n"
        "client-a,syn-c,train,no\n"
        "client-a,syn-d,held_out,yes\n"
    )
    labels = [*OK_LABELS, lab("syn-d", ["housing"])]
    result = build(labels, [*OK_CORPUS, doc("syn-d")], split=split)
    assert result.code == 0
    assert [row["id"] for row in _rows(result.out)] == ["syn-a", "syn-c"]
    assert (result.counts()["kept"], _dropped(result)["held_out"]) == (2, 2)
    written = result.out.read_text(encoding="ascii")
    assert "syn-b" not in written
    assert "syn-d" not in written


def test_b26_a_call_without_a_split_is_refused(
    local: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check the parser exits 2 without --split, and nothing is written."""
    argv = ["--labels", "l", "--header", "h", "--corpus", "c"]
    with pytest.raises(SystemExit) as stopped:
        br.main([*argv, "--out", str(local / "rows.jsonl")])
    assert stopped.value.code == 2
    assert "--split" in capsys.readouterr().err
    assert not any(local.iterdir())


GOOD_SPLIT = split_rows(OK_LABELS, "syn-a")
BAD_SPLITS = {
    "no file": (NO_SPLIT_FILE, "cannot read the split file"),
    "empty file": ("", "split: the columns must be client,id,split,second_review"),
    "other columns": ("client,id,split\n", "split: the columns must be"),
    "short line": (
        [*GOOD_SPLIT[:2], ["client-a", "syn-c", "train"]],
        "split line 4: needs 4 values",
    ),
    "other side": (
        [*GOOD_SPLIT[:2], ["client-a", "syn-c", "test", "no"]],
        "split line 4: split must be held_out or train",
    ),
    "repeated id": ([*GOOD_SPLIT, GOOD_SPLIT[0]], "split line 5: a repeated id"),
    "id missing": (GOOD_SPLIT[:2], "hold different ids"),
    "id added": (
        [*GOOD_SPLIT, ["client-a", "syn-x", "train", "no"]],
        "hold different ids",
    ),
    "other client": (
        [*GOOD_SPLIT[:2], ["client-b", "syn-c", "train", "no"]],
        "another client",
    ),
    "none held out": (split_rows(OK_LABELS), "holds out no record"),
}


@pytest.mark.parametrize("case", sorted(BAD_SPLITS))
def test_b27_a_bad_split_is_fatal(build: Any, case: str) -> None:
    """Check each bad split exits 2, leaves no file and prints no id."""
    split, message = BAD_SPLITS[case]
    result = build(OK_LABELS, OK_CORPUS, split=split)
    _fatal(result)
    assert message in result.stderr
    assert "syn-" not in result.stderr


def test_b28_the_split_sha256_is_printed(build: Any, tmp_path: Path) -> None:
    """Check the printed split_sha256 is that of the split file's bytes."""
    result = build(OK_LABELS, OK_CORPUS)
    digest = br.hashlib.sha256((tmp_path / "split.csv").read_bytes()).hexdigest()
    assert result.counts()["split_sha256"] == digest


def test_b29_a_held_out_row_is_counted_once(build: Any) -> None:
    """Check a held-out none_fits row counts as held_out only."""
    labels = [*OK_LABELS, lab("syn-nf", [], "none_fits")]
    result = build(labels, OK_CORPUS, split=split_rows(labels, "syn-nf"))
    assert result.code == 0
    assert result.counts()["kept"] == 3
    assert _dropped(result) == dict.fromkeys(br.DROP_REASONS, 0) | {"held_out": 1}
