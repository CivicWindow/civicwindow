"""Tests for ml/corpus/build_corpus.py (tests 1 to 8).

Synthetic fixtures only: every title here is written for this file, and no
fixture holds copy data. No test opens a socket.
"""

from __future__ import annotations

import ast
import errno
import hashlib
import json
import os
import socket
from pathlib import Path

import pytest

from ml.corpus import build_corpus

TESTS_DIR = Path(__file__).resolve().parent
ML_DIR = TESTS_DIR.parent
SOURCE_FILE = ML_DIR / "corpus" / "build_corpus.py"
LEGISTAR_FILE = ML_DIR / "sources" / "legistar.py"
TEXT_FREE_FILES = ("corpus_manifest.csv", "corpus_counts.json", "corpus_header.json")


# ---------------------------------------------------------------- fixtures


def matter(matter_id, name, title=None, body="Synthetic Body"):
    """Return a synthetic matter row with the nine fields and one dropped field."""
    row = dict.fromkeys(build_corpus.MATTER_FIELDS)
    row.update(
        MatterId=matter_id,
        MatterName=name,
        MatterTitle=title,
        MatterBodyName=body,
        MatterNotes="Synthetic note that is never kept",
    )
    return row


def sha256(path):
    """Return the sha256 hex digest of the file at `path`."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def make_copy(root, clients, name="copy_synthetic"):
    """Write a synthetic copy: <client>/matters.jsonl, run_report.json, sums."""
    copy = root / name
    lines = []
    for client, rows in sorted(clients.items()):
        (copy / client).mkdir(parents=True)
        path = copy / client / "matters.jsonl"
        text = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
        path.write_bytes(text.encode("utf-8"))
        lines.append(f"{sha256(path)}  {client}/matters.jsonl")
    report = copy / "run_report.json"
    report.write_bytes(b'{"synthetic": true}\n')
    lines.append(f"{sha256(report)}  run_report.json")
    sums = copy / "SHA256SUMS.txt"
    sums.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return copy, sums


COPY_ROWS = {
    "synthalpha": [
        matter(12, "Synthetic name of the first alpha item"),
        matter(3, None, "Synthetic title used when the name is null"),
        matter(7, None, None),
    ],
    "synthbeta": [
        matter(5, "Synthetic name of the beta item", "Synthetic beta title, unused"),
        matter(1, "   ", "Synthetic title used when the name is blank"),
    ],
}
FIXTURE_TEXTS = sorted(
    {
        row[key]
        for rows in COPY_ROWS.values()
        for row in rows
        for key in ("MatterName", "MatterTitle", "MatterBodyName", "MatterNotes")
        if isinstance(row[key], str) and row[key].strip()
    }
)


@pytest.fixture
def synthetic_copy(tmp_path):
    """Return (root, copy, sums) for the synthetic two-client copy."""
    copy, sums = make_copy(tmp_path, COPY_ROWS)
    return tmp_path, copy, sums


def build_args(copy, sums, out):
    """Return the command line for one build."""
    return ["build", "--copy", str(copy), "--sums", str(sums), "--out", str(out)]


def read_corpus(out):
    """Return the rows of corpus.jsonl in `out`."""
    lines = (out / "corpus.jsonl").read_text("utf-8").splitlines()
    return [json.loads(line) for line in lines]


# Test 1: idempotency.


def test_1_two_builds_give_a_byte_identical_corpus(synthetic_copy):
    """Check that two builds of one copy give byte-identical outputs."""
    root, copy, sums = synthetic_copy
    outs = [root / "out1", root / "out2"]
    for out in outs:
        assert build_corpus.main(build_args(copy, sums, out)) == 0
    for name in build_corpus.OUTPUT_FILES:
        assert (outs[0] / name).read_bytes() == (outs[1] / name).read_bytes()
    headers = [json.loads((o / "corpus_header.json").read_text("utf-8")) for o in outs]
    assert headers[0]["corpus_ids_sha256"] == headers[1]["corpus_ids_sha256"]


def test_1_order_is_by_client_then_matter_id(synthetic_copy):
    """Check the order by client, then MatterId, and the header hashes."""
    root, copy, sums = synthetic_copy
    out = root / "out"
    assert build_corpus.main(build_args(copy, sums, out)) == 0
    ids = [row["id"] for row in read_corpus(out)]
    assert ids == [
        "synthalpha-3",
        "synthalpha-7",
        "synthalpha-12",
        "synthbeta-1",
        "synthbeta-5",
    ]
    header = json.loads((out / "corpus_header.json").read_text("utf-8"))
    expected = hashlib.sha256("".join(i + "\n" for i in ids).encode()).hexdigest()
    assert header["corpus_ids_sha256"] == expected
    assert header["sums_sha256"] == sha256(sums)
    assert header["run_report_sha256"] == sha256(copy / "run_report.json")
    assert header["code_sha256"] == sha256(SOURCE_FILE)
    assert header["copy_folder"] == "copy_synthetic"


def test_1_only_the_nine_fields_are_kept(synthetic_copy):
    """Check that each row holds the nine fields plus id, client and title."""
    root, copy, sums = synthetic_copy
    out = root / "out"
    assert build_corpus.main(build_args(copy, sums, out)) == 0
    for row in read_corpus(out):
        assert set(row) == {*build_corpus.MATTER_FIELDS, "id", "client", "title"}


def matter_fields_in(source):
    """Yield each literal value assigned to MATTER_FIELDS in `source`."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.AnnAssign):
            targets = [node.target]
        elif isinstance(node, ast.Assign):
            targets = node.targets
        else:
            continue
        if any(isinstance(t, ast.Name) and t.id == "MATTER_FIELDS" for t in targets):
            yield ast.literal_eval(node.value)


@pytest.mark.skipif(not LEGISTAR_FILE.is_file(), reason="ml/sources/legistar.py absent")
def test_1_the_field_list_equals_legistar_matter_fields():
    """Check the copied field list against legistar.py MATTER_FIELDS."""
    # Read by parsing, not import: legistar.py imports the HTTP modules.
    source = LEGISTAR_FILE.read_text(encoding="utf-8")
    assert list(matter_fields_in(source)) == [build_corpus.MATTER_FIELDS]


# Test 2: the MatterTitle fallback.


def test_2_title_falls_back_to_matter_title_and_null_is_kept(synthetic_copy):
    """Check the MatterTitle fallback and that a null title is kept and counted."""
    root, copy, sums = synthetic_copy
    out = root / "out"
    assert build_corpus.main(build_args(copy, sums, out)) == 0
    titles = {row["id"]: row["title"] for row in read_corpus(out)}
    assert titles == {
        "synthalpha-3": "Synthetic title used when the name is null",
        "synthalpha-7": None,
        "synthalpha-12": "Synthetic name of the first alpha item",
        "synthbeta-1": "Synthetic title used when the name is blank",
        "synthbeta-5": "Synthetic name of the beta item",
    }
    counts = json.loads((out / "corpus_counts.json").read_text("utf-8"))
    assert counts["null_title"] == 1
    manifest = (out / "corpus_manifest.csv").read_text("utf-8").splitlines()
    assert manifest[0] == "id,client,title_sha256"
    assert "synthalpha-7,synthalpha," in manifest


# Test 3: per-client counts.


def test_3_counts_per_client_and_total(synthetic_copy):
    """Check the per-client counts and the total."""
    root, copy, sums = synthetic_copy
    out = root / "out"
    assert build_corpus.main(build_args(copy, sums, out)) == 0
    counts = json.loads((out / "corpus_counts.json").read_text("utf-8"))
    expected = {client: len(rows) for client, rows in COPY_ROWS.items()}
    assert counts["per_client"] == expected
    assert counts["total"] == sum(expected.values()) == 5


# Test 4: the privacy scan runs before any write.


@pytest.mark.parametrize(
    "value",
    [
        "Synthetic note " + "Ab3_" * 12,
        "Synthetic link with token=fake1234",
    ],
    ids=["key-shape", "token-parameter"],
)
def test_4_a_key_like_title_is_refused_before_any_write(value, tmp_path, capsys):
    """Check that a key-like value exits 2, writes nothing and is not echoed."""
    copy, sums = make_copy(tmp_path, {"synthalpha": [matter(4, value)]})
    out = tmp_path / "out"
    assert build_corpus.main(build_args(copy, sums, out)) == 2
    assert not out.exists()
    err = capsys.readouterr().err
    assert "synthalpha-4" in err
    assert value not in err


# Test 5: no network.


class NetworkBlockedError(AssertionError):
    """Raised on any socket connect."""


def _refuse(*args, **kwargs):
    raise NetworkBlockedError("a test tried to connect a socket")


def test_5_the_build_never_connects_a_socket(synthetic_copy, monkeypatch):
    """Check that a build passes with every socket connect refused."""
    monkeypatch.setattr(socket.socket, "connect", _refuse)
    root, copy, sums = synthetic_copy
    assert build_corpus.main(build_args(copy, sums, root / "out")) == 0
    with socket.socket() as sock, pytest.raises(NetworkBlockedError):
        sock.connect(("127.0.0.1", 9))


# Test 6: a tampered file exits 3 and --out stays empty.


def test_6_a_tampered_file_exits_3_and_out_stays_empty(synthetic_copy, capsys):
    """Check that a hash mismatch exits 3 and leaves the out folder empty."""
    root, copy, sums = synthetic_copy
    target = copy / "synthalpha" / "matters.jsonl"
    target.write_bytes(target.read_bytes().replace(b"first", b"fifth"))
    out = root / "out"
    out.mkdir()
    assert build_corpus.main(build_args(copy, sums, out)) == 3
    assert list(out.iterdir()) == []
    assert "synthalpha/matters.jsonl" in capsys.readouterr().err


def test_6_a_missing_listed_file_exits_3(synthetic_copy):
    """Check that a file listed in the sums but absent exits 3."""
    root, copy, sums = synthetic_copy
    (copy / "run_report.json").unlink()
    out = root / "out"
    assert build_corpus.main(build_args(copy, sums, out)) == 3
    assert not out.exists()


# Test 7: duplicate ids within a client.


def test_7_a_duplicate_id_is_refused_naming_the_id_only(tmp_path, capsys):
    """Check that a repeated id in one client exits 2, naming the id only."""
    rows = [
        matter(9, "Synthetic first item with id nine"),
        matter(9, "Synthetic second item with id nine"),
    ]
    copy, sums = make_copy(tmp_path, {"synthalpha": rows})
    out = tmp_path / "out"
    assert build_corpus.main(build_args(copy, sums, out)) == 2
    assert not out.exists()
    err = capsys.readouterr().err
    assert "synthalpha-9" in err
    assert "Synthetic" not in err


def test_7_the_same_matter_id_in_two_clients_is_kept(tmp_path):
    """Check that one MatterId under two clients gives two distinct ids."""
    clients = {
        "synthalpha": [matter(9, "Synthetic alpha item nine")],
        "synthbeta": [matter(9, "Synthetic beta item nine")],
    }
    copy, sums = make_copy(tmp_path, clients)
    out = tmp_path / "out"
    assert build_corpus.main(build_args(copy, sums, out)) == 0
    assert [r["id"] for r in read_corpus(out)] == ["synthalpha-9", "synthbeta-9"]


# Test 8: the text-free outputs hold no fixture title.


def test_8_text_free_outputs_hold_no_fixture_title(synthetic_copy):
    """Check that the text-free outputs hold no fixture text, in any case."""
    root, copy, sums = synthetic_copy
    out = root / "out"
    assert build_corpus.main(build_args(copy, sums, out)) == 0
    assert len(FIXTURE_TEXTS) >= 6
    for name in TEXT_FREE_FILES:
        text = (out / name).read_text("utf-8")
        for title in FIXTURE_TEXTS:
            assert title not in text, name
            assert title.casefold() not in text.casefold(), name
    corpus = (out / "corpus.jsonl").read_text("utf-8")
    assert "Synthetic name of the first alpha item" in corpus
    assert "Synthetic note that is never kept" not in corpus
    assert sorted(p.name for p in out.iterdir()) == sorted(build_corpus.OUTPUT_FILES)


# Other refusals.


def test_a_non_empty_out_folder_is_refused(synthetic_copy):
    """Check that a non-empty out folder exits 2 and is left as it was."""
    root, copy, sums = synthetic_copy
    out = root / "out"
    out.mkdir()
    (out / "keep.txt").write_bytes(b"x")
    assert build_corpus.main(build_args(copy, sums, out)) == 2
    assert [p.name for p in out.iterdir()] == ["keep.txt"]


# Fails on: the file with the titles written into the repository.
def test_an_out_inside_the_repository_is_refused(synthetic_copy, monkeypatch, capsys):
    """Check a relative path, with the test's own folder in place of the repository."""
    root, copy, sums = synthetic_copy
    assert (build_corpus.REPO_ROOT / "ml" / "corpus").is_dir()
    monkeypatch.setattr(build_corpus, "REPO_ROOT", root.resolve())
    monkeypatch.chdir(root)
    assert build_corpus.main(build_args(copy, sums, "out")) == 2
    line = "corpus.jsonl holds titles; --out is inside the repository"
    assert capsys.readouterr().err == f"build_corpus: {line}\n"
    assert not (root / "out").exists()


# Fails before the change: the UnicodeDecodeError is not caught.
def test_a_sums_file_that_is_not_utf8_exits_3_with_one_line(synthetic_copy, capsys):
    """Check the exit code and the one line, and that nothing is written."""
    root, copy, sums = synthetic_copy
    sums.write_bytes(b"\xff" + sums.read_bytes())
    out = root / "out"
    assert build_corpus.main(build_args(copy, sums, out)) == 3
    assert capsys.readouterr().err == "build_corpus: the sums file is not UTF-8\n"
    assert not out.exists()


# Fails before the change: the UnicodeDecodeError is not caught.
def test_a_matters_file_that_is_not_utf8_exits_2_with_one_line(synthetic_copy, capsys):
    """Check the same for a matters file whose sha256 matches the sums file."""
    root, copy, sums = synthetic_copy
    target = copy / "synthalpha" / "matters.jsonl"
    old = sha256(target)
    target.write_bytes(b"\xff" + target.read_bytes())
    sums.write_bytes(sums.read_bytes().replace(old.encode(), sha256(target).encode()))
    out = root / "out"
    assert build_corpus.main(build_args(copy, sums, out)) == 2
    err = capsys.readouterr().err
    assert err == "build_corpus: synthalpha/matters.jsonl is not UTF-8\n"
    assert not out.exists()


# Fails before the change: the UnicodeEncodeError is not caught.
def test_half_of_a_character_pair_in_a_title_exits_2_with_one_line(tmp_path, capsys):
    """Check the exit code and the one line, and that nothing is written."""
    rows = [matter(4, "Synthetic \ud800 name")]
    copy, sums = make_copy(tmp_path, {"synthalpha": rows})
    out = tmp_path / "out"
    assert build_corpus.main(build_args(copy, sums, out)) == 2
    err = capsys.readouterr().err
    line = "synthalpha/matters.jsonl line 1: the title holds half of a character pair"
    assert err == f"build_corpus: {line}\n"
    assert not out.exists()


# Fails before the change: the PermissionError is not caught.
def test_an_out_folder_that_cannot_be_listed_is_refused(
    synthetic_copy, monkeypatch, capsys
):
    """Check that an out folder the system will not list exits 2 with one line."""
    root, copy, sums = synthetic_copy
    out = root / "out"
    out.mkdir()

    def refuse(self):
        """Refuse to list a folder, as the system does without read access."""
        raise PermissionError(f"synthetic: no access to {self}")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "iterdir", refuse)
        assert build_corpus.main(build_args(copy, sums, out)) == 2
    err = capsys.readouterr().err
    assert err == "build_corpus: cannot read the out folder: PermissionError\n"
    assert list(out.iterdir()) == []


def refuse_one(real, name):
    """Return `real`, changed to refuse the file or folder called `name`."""

    def call(path, *args, **kwargs):
        """Refuse one path, as the system does without access."""
        if Path(path).name == name:
            raise PermissionError(f"synthetic: no access to {path}")
        return real(path, *args, **kwargs)

    return call


# Each refused call: owner, method, refused name, exit code, line.
REFUSALS = {
    "listed-file-check": (
        Path,
        "is_file",
        "run_report.json",
        3,
        "run_report.json: cannot read (PermissionError)",
    ),
    "listed-file-read": (
        build_corpus,
        "sha256_file",
        "matters.jsonl",
        3,
        "synthalpha/matters.jsonl: cannot read (PermissionError)",
    ),
    "copy-listing": (
        Path,
        "glob",
        "copy_synthetic",
        2,
        "cannot list the copy: PermissionError",
    ),
    "header-hash": (
        build_corpus,
        "sha256_file",
        "SHA256SUMS.txt",
        2,
        "cannot read a file to hash: PermissionError",
    ),
    "out-folder-creation": (
        Path,
        "mkdir",
        "out",
        2,
        "cannot write the outputs: PermissionError",
    ),
}


# Fails before the change: the PermissionError is not caught.
@pytest.mark.parametrize(
    "owner, method, name, code, line", REFUSALS.values(), ids=list(REFUSALS)
)
def test_a_refused_file_call_exits_with_one_line(
    owner, method, name, code, line, synthetic_copy, monkeypatch, capsys
):
    """Check the exit code and the one line, and that nothing is written."""
    root, copy, sums = synthetic_copy
    out = root / "out"
    with monkeypatch.context() as patch:
        patch.setattr(owner, method, refuse_one(getattr(owner, method), name))
        assert build_corpus.main(build_args(copy, sums, out)) == code
    assert capsys.readouterr().err == f"build_corpus: {line}\n"
    assert not out.exists()


# The four outputs are written together: all or none.
WRITE_LINE = "build_corpus: cannot write the outputs: PermissionError\n"
NO_LINK_LINE = (
    "build_corpus: cannot write the outputs: "
    "the out folder's file system cannot make hard links\n"
)


# Fails before the change: the files written before the failure stay in `out`.
@pytest.mark.parametrize("out_exists", [False, True], ids=["new-out", "existing-out"])
@pytest.mark.parametrize("failure", ["temp-write", "link"])
def test_a_failed_write_leaves_no_output(
    failure, out_exists, synthetic_copy, monkeypatch, capsys
):
    """Check exit 2, one line, no file left, and that a rerun gives all four."""
    root, copy, sums = synthetic_copy
    out = root / "out"
    if out_exists:
        out.mkdir()
    real_link = os.link
    linked = []

    def link_then_refuse(src, dst, *args, **kwargs):
        """Link two outputs, then refuse the third, as a scanner can."""
        if len(linked) == 2:
            raise PermissionError(errno.EACCES, "synthetic: no access")
        real_link(src, dst, *args, **kwargs)
        linked.append(Path(dst).name)

    with monkeypatch.context() as patch:
        if failure == "temp-write":
            refuse = refuse_one(Path.write_bytes, ".corpus_counts.json.tmp")
            patch.setattr(Path, "write_bytes", refuse)
        else:
            patch.setattr(os, "link", link_then_refuse)
        assert build_corpus.main(build_args(copy, sums, out)) == 2
    assert capsys.readouterr().err == WRITE_LINE
    if failure == "link":
        # Two outputs had their final names when the third was refused.
        assert linked == ["corpus.jsonl", "corpus_manifest.csv"]
    if out_exists:
        assert list(out.iterdir()) == []
    else:
        assert not out.exists()
    assert build_corpus.main(build_args(copy, sums, out)) == 0
    assert sorted(p.name for p in out.iterdir()) == sorted(build_corpus.OUTPUT_FILES)


def no_fallback(*args, **kwargs):
    """Fail the test if the write falls back to a call that could overwrite."""
    raise AssertionError("the write must not fall back to a rename")


# Fails before the change: the outputs are written with no hard link.
def test_a_file_system_without_hard_links_exits_1_and_writes_nothing(
    synthetic_copy, monkeypatch, capsys
):
    """Check exit 1, one line, no file left, and no rename that could overwrite."""
    root, copy, sums = synthetic_copy
    out = root / "out"
    out.mkdir()

    def no_link(*args, **kwargs):
        """Refuse a hard link, as a FAT32 volume or some network shares do."""
        raise OSError(errno.EPERM, "synthetic: no hard links")

    with monkeypatch.context() as patch:
        patch.setattr(os, "link", no_link)
        patch.setattr(os, "replace", no_fallback)
        patch.setattr(os, "rename", no_fallback)
        assert build_corpus.main(build_args(copy, sums, out)) == 1
    assert capsys.readouterr().err == NO_LINK_LINE
    assert list(out.iterdir()) == []


def test_a_successful_run_gives_the_same_files_as_a_plain_write(synthetic_copy):
    """Check the same file names and bytes as when each output was written plainly."""
    root, copy, sums = synthetic_copy
    out = root / "out"
    assert build_corpus.main(build_args(copy, sums, out)) == 0
    files = build_corpus.render_outputs(copy, sums, build_corpus.read_records(copy))
    plain = root / "plain"
    plain.mkdir()
    for name in build_corpus.OUTPUT_FILES:
        (plain / name).write_bytes(files[name].encode("utf-8"))
    # Hidden files count: a temporary name left behind would show here.
    made = sorted(p.name for p in out.iterdir())
    assert made == sorted(p.name for p in plain.iterdir())
    for name in build_corpus.OUTPUT_FILES:
        assert (out / name).read_bytes() == (plain / name).read_bytes()
