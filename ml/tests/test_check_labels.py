"""Tests for ml/labelling/check_labels.py.

Synthetic data only: every id, client and label row here is made up for this
file. Each test runs the command through main() in the test process.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import socket
import sys
from pathlib import Path

import pytest

ML_DIR = Path(__file__).resolve().parents[1]
SOURCE_FILE = ML_DIR / "labelling" / "check_labels.py"
TOPICS = ("housing", "zoning", "taxes", "schools")
STALE = ("synthstaleone", "synthstaletwo")
# One tuple per record: client, number, weak labels, reviewed labels, decision.
RECORDS = (
    ("synthalpha", 9001, ["housing"], ["housing"], "confirm"),
    ("synthalpha", 9002, ["housing"], ["zoning"], "correct"),
    ("synthbeta", 9003, [], ["housing", "taxes"], "correct"),
    ("synthbeta", 9004, [], [], "none_fits"),
    ("synthstaleone", 9005, ["schools"], ["schools"], "confirm"),
    ("synthstaletwo", 9006, ["housing"], ["housing", "schools"], "correct"),
)
# The reason code of each record, in the same order.
CODES = (None, "wrong_and_missed", "topic_missed", "no_v0_topic", None, "topic_missed")
# One (weak labels, reviewed labels) pair for the change that each code names.
CHANGES = {
    "weak_label_wrong": (["housing", "zoning"], ["zoning"]),
    "topic_missed": (["housing"], ["housing", "zoning"]),
    "wrong_and_missed": (["housing"], ["zoning"]),
}
UNKNOWN_ID = "synthgamma-9999"
UNTITLED_IDS = ["synthalpha-9011", "synthbeta-9012"]
ALL_IDS = [f"{record[0]}-{record[1]}" for record in RECORDS]
ALL_IDS += [UNKNOWN_ID, *UNTITLED_IDS]
SOCKET_EVENTS = {
    "socket.__new__",
    "socket.bind",
    "socket.connect",
    "socket.getaddrinfo",
    "socket.gethostbyaddr",
    "socket.gethostbyname",
    "socket.getnameinfo",
    "socket.sendmsg",
    "socket.sendto",
}


def _load_module():
    # ml/ has no package setting for pytest, so the module is loaded from its path.
    spec = importlib.util.spec_from_file_location(
        "civicwindow_ml_labelling_check_labels", SOURCE_FILE
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


check_labels = _load_module()


# ---------------------------------------------------------------- recorder


class Recorder:
    """Record file opens and socket events while active; refuse every socket."""

    def __init__(self):
        """Start turned off, with empty lists."""
        self.active = False
        self.sockets = []
        self.opened = []

    def __call__(self, event, args):
        """Record one audit event; raise on a socket event."""
        if not self.active:
            return
        if event in SOCKET_EVENTS:
            self.sockets.append(event)
            raise RuntimeError("a socket was used")
        if event == "open" and isinstance(args[0], (str, os.PathLike)):
            self.opened.append(Path(args[0]))


RECORDER = Recorder()
# An audit hook can't be removed, so it does nothing unless a test turns it on.
sys.addaudithook(RECORDER)


@pytest.fixture
def recorder():
    """Turn the recorder on for one test, with empty lists."""
    RECORDER.sockets.clear()
    RECORDER.opened.clear()
    RECORDER.active = True
    yield RECORDER
    RECORDER.active = False


# ---------------------------------------------------------------- fixtures


def label_rows():
    """Return the reviewed rows, one per record."""
    return [
        {
            "id": f"{client}-{number}",
            "client": client,
            "labels": list(reviewed),
            "label_source": "reviewed",
            "decision": decision,
            "reason_code": code,
        }
        for (client, number, _, reviewed, decision), code in zip(
            RECORDS, CODES, strict=True
        )
    ]


def write_jsonl(path, rows):
    """Write one JSON line per row."""
    path.write_bytes("".join(json.dumps(row) + "\n" for row in rows).encode("utf-8"))


def write_join_header(folder, untitled):
    """Write the header of a join of weak.jsonl, with `untitled` as refused."""
    weak_bytes = (folder / "weak.jsonl").read_bytes()
    header = {
        "weak_labels_sha256": hashlib.sha256(weak_bytes).hexdigest(),
        "refused_ids": {"missing_in_corpus": [], "null_title": untitled},
    }
    (folder / "join_header.json").write_bytes(json.dumps(header).encode("utf-8"))


def write_inputs(folder):
    """Write the five inputs, and a corpus file that must never be opened."""
    pairs = "".join(f"{r[0]},{r[0]}-{r[1]}\n" for r in RECORDS)
    (folder / "selection.csv").write_bytes(f"client,id\n{pairs}".encode("utf-8"))
    write_jsonl(folder / "labels.jsonl", label_rows())
    weak = [
        {
            "id": f"{client}-{number}",
            "client": client,
            "labels": labels,
            "fired": [],
            "queue_reason": "no_rule",
        }
        for client, number, labels, _, _ in RECORDS
    ]
    # A weak-label file may cover more records than the selection.
    extra = {**weak[0], "id": UNKNOWN_ID, "client": "synthgamma"}
    write_jsonl(folder / "weak.jsonl", [*weak, extra])
    write_join_header(folder, UNTITLED_IDS)
    lines = ["| Version | v0 |", "", "| id | name |", "|---|---|"]
    lines += [f"| `{topic}` | {topic} |" for topic in TOPICS]
    (folder / "taxonomy.md").write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    write_jsonl(folder / "corpus.jsonl", [{"id": UNKNOWN_ID, "title": "Synthetic"}])


def run(folder, n=len(RECORDS), stale=STALE):
    """Run the command on the folder's inputs; return its exit code."""
    argv = ["check", "--out", str(folder / "report.json")]
    for option, name in (
        ("--selection", "selection.csv"),
        ("--labels", "labels.jsonl"),
        ("--weak", "weak.jsonl"),
        ("--taxonomy", "taxonomy.md"),
        ("--join-header", "join_header.json"),
    ):
        argv += [option, str(folder / name)]
    for client in stale:
        argv += ["--stale-client", client]
    if n is not None:
        argv += ["--n", str(n)]
    return check_labels.main(argv)


def assert_no_id(text):
    """Assert that no synthetic record id is in `text`."""
    assert [record_id for record_id in ALL_IDS if record_id in text] == []


def assert_refused(folder, capsys, code, message):
    """Run the command; assert its exit code and message, no id and no report."""
    assert run(folder) == code
    captured = capsys.readouterr()
    assert message in captured.err
    assert captured.out == ""
    assert_no_id(captured.err)
    assert not (folder / "report.json").exists()


@pytest.fixture
def inputs(tmp_path):
    """Return a folder that holds valid synthetic inputs."""
    write_inputs(tmp_path)
    return tmp_path


# ------------------------------------------------------------------ counts


def test_report_counts(inputs, capsys):
    """Check every count and input hash in the report, and that it is printed."""
    assert run(inputs) == 0
    written = (inputs / "report.json").read_bytes().decode("utf-8")
    assert capsys.readouterr().out == written
    report = json.loads(written)
    counts = {
        topic: (row["all"], row["without_stale_clients"])
        for topic, row in report["topics"].items()
    }
    assert counts == {
        "housing": (3, 2),
        "zoning": (1, 1),
        "taxes": (1, 1),
        "schools": (2, 0),
    }
    assert report["rows"] == 6
    assert report["rows_without_stale_clients"] == 4
    assert report["rows_without_labels"] == 1
    assert report["stale_clients"] == sorted(STALE)
    assert report["clients"] == {
        "synthalpha": 2,
        "synthbeta": 2,
        "synthstaleone": 1,
        "synthstaletwo": 1,
    }
    assert report["decisions"] == {"confirm": 2, "correct": 3, "none_fits": 1}
    assert report["agreement_with_weak_labels"] == {"rows": 3, "rate": 0.5}
    files = {
        "selection_sha256": "selection.csv",
        "labels_sha256": "labels.jsonl",
        "weak_labels_sha256": "weak.jsonl",
        "taxonomy_sha256": "taxonomy.md",
        "join_header_sha256": "join_header.json",
    }
    assert report["inputs"] == {
        key: hashlib.sha256((inputs / name).read_bytes()).hexdigest()
        for key, name in files.items()
    }


def test_topic_only_in_stale_clients_is_not_covered(inputs):
    """Check a topic that only stale clients have is reported as not covered."""
    assert run(inputs) == 0
    report = json.loads((inputs / "report.json").read_bytes())
    assert report["topics"]["schools"]["all"] == 2
    assert report["topics"]["schools"]["covered"] is False
    assert report["topics_not_covered"] == ["schools"]


def test_count_check_reports_a_wrong_total():
    """Check a wrong client total and a too-high topic count are both reported."""
    counts = {"clients": {"synthalpha": 5}, "topics": {"housing": {"all": 7}}}
    problems = check_labels.check_counts(counts, 6)
    assert len(problems) == 2


# ------------------------------------------------------------------ guards


def drop_row(rows):
    """Remove the second row."""
    del rows[1]


def add_unknown_row(rows):
    """Add a row whose id is not in the selection."""
    rows.append({**rows[0], "id": UNKNOWN_ID})


def repeat_row(rows):
    """Add a copy of the first row at the end."""
    rows.append(dict(rows[0]))


def swap_for_repeat(rows):
    """Replace the second row with a copy of the first."""
    # The row count stays right, so only the id checks can find this.
    rows[1] = dict(rows[0])


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (drop_row, "the selection line 3: no labels row"),
        (add_unknown_row, "the labels line 7: the id is not in the selection"),
        (repeat_row, "the labels line 7: a repeated id"),
        (swap_for_repeat, "the labels line 2: a repeated id"),
        (swap_for_repeat, "the selection line 3: no labels row"),
    ],
)
def test_wrong_ids_fail(inputs, capsys, change, message):
    """Check a missing, unknown or repeated id fails and writes no report."""
    rows = label_rows()
    change(rows)
    write_jsonl(inputs / "labels.jsonl", rows)
    assert_refused(inputs, capsys, 1, message)


@pytest.mark.parametrize(
    "message",
    [
        "the selection line 2: an untitled record",
        "the labels line 1: an untitled record",
    ],
)
def test_untitled_record_in_both_files_fails(inputs, capsys, message):
    """Check an untitled record is reported for the selection and the labels."""
    # Every other check passes, so only the join header can show this.
    write_join_header(inputs, [label_rows()[0]["id"]])
    assert_refused(inputs, capsys, 1, message)


def test_untitled_record_only_in_the_labels_fails(inputs, capsys):
    """Check an untitled record that only the labels hold fails."""
    rows = label_rows()
    rows[0]["id"] = UNTITLED_IDS[0]
    write_jsonl(inputs / "labels.jsonl", rows)
    assert_refused(inputs, capsys, 1, "the labels line 1: an untitled record")


@pytest.mark.parametrize(
    "header",
    [
        b"not json",
        b"[]",
        b"{}",
        b'{"refused_ids": {"missing_in_corpus": []}}',
        b'{"refused_ids": {"null_title": 2}}',
    ],
)
def test_join_header_without_the_untitled_list_is_refused(inputs, capsys, header):
    """Check a join header with no usable list of untitled records is refused."""
    (inputs / "join_header.json").write_bytes(header)
    assert_refused(inputs, capsys, 2, "the join header: ")


@pytest.mark.parametrize(
    "header",
    [
        b'{"refused_ids": {"null_title": []}}',
        b'{"refused_ids": {"null_title": []}, "weak_labels_sha256": null}',
    ],
)
def test_join_header_without_the_weak_label_hash_is_refused(inputs, capsys, header):
    """Check a join header with a missing or null weak-label hash is refused."""
    (inputs / "join_header.json").write_bytes(header)
    assert_refused(inputs, capsys, 2, "the join header: no weak_labels_sha256")


def test_weak_labels_of_another_join_are_refused(inputs, capsys):
    """Check a weak-label file whose hash the join header lacks is refused."""
    # A blank line changes the file's hash and none of its rows.
    path = inputs / "weak.jsonl"
    path.write_bytes(path.read_bytes() + b"\n")
    assert_refused(inputs, capsys, 2, "not the file that the join header names")


@pytest.mark.parametrize(
    ("index", "fields", "message"),
    [
        (0, {"labels": ["not_a_topic"]}, "a label outside the taxonomy"),
        (0, {"labels": ["housing", "housing"]}, "labels is not a list"),
        (0, {"labels": "housing"}, "labels is not a list"),
        (0, {"client": "synthbeta"}, "the client differs from the selection"),
        (0, {"label_source": "weak"}, "label_source is not 'reviewed'"),
        (0, {"label_source": None}, "label_source is not 'reviewed'"),
        (0, {"fired": []}, "a field that a reviewed row may not hold"),
        (0, {"queue_reason": "agree"}, "a field that a reviewed row may not hold"),
        (0, {"weak_labels": []}, "a field that a reviewed row may not hold"),
        (0, {"decision": None}, "the decision is not one of"),
        (0, {"decision": "correct"}, "'correct', but the labels equal"),
        (0, {"decision": "none_fits"}, "'none_fits', but the row has a label"),
        (1, {"decision": "none_fits"}, "'none_fits', but the row has a label"),
        # The weak labels of row 3 are empty too, so it agrees with them.
        (3, {"decision": "confirm"}, "'confirm', but the row has no label"),
        (1, {"labels": []}, "'correct', but the row has no label"),
        (1, {"decision": "confirm"}, "'confirm', but the labels differ"),
        (0, {"reason_code": "topic_missed"}, "'confirm', but reason_code is not"),
        (0, {"reason_code": ""}, "'confirm', but reason_code is not"),
        (1, {"reason_code": None}, "'correct', but reason_code is not"),
        (1, {"reason_code": "synthetic_code"}, "'correct', but reason_code is not"),
        (1, {"reason_code": "no_v0_topic"}, "'correct', but reason_code is not"),
        # A code is one string, not a list.
        (1, {"reason_code": ["wrong_and_missed"]}, "'correct', but reason_code is not"),
        (3, {"reason_code": None}, "'none_fits', but reason_code is not"),
        (3, {"reason_code": "synthetic_code"}, "'none_fits', but reason_code is not"),
        (3, {"reason_code": "topic_missed"}, "'none_fits', but reason_code is not"),
    ],
)
def test_bad_row_fails(inputs, capsys, index, fields, message):
    """Check each wrong field value fails with its own message."""
    rows = label_rows()
    rows[index].update(fields)
    write_jsonl(inputs / "labels.jsonl", rows)
    assert_refused(inputs, capsys, 1, message)


@pytest.mark.parametrize(
    ("field", "message"),
    [
        ("label_source", "label_source is not 'reviewed'"),
        ("decision", "the decision is not one of"),
        ("id", "the id is not in the selection"),
    ],
)
def test_missing_field_fails(inputs, capsys, field, message):
    """Check a missing field also fails the check that reads its value."""
    rows = label_rows()
    del rows[0][field]
    write_jsonl(inputs / "labels.jsonl", rows)
    assert_refused(inputs, capsys, 1, message)


@pytest.mark.parametrize(
    "field", ["id", "client", "labels", "label_source", "decision", "reason_code"]
)
def test_row_without_one_of_the_six_fields_fails(inputs, capsys, field):
    """Check a row that lacks any one of the six fields fails by field name."""
    # Row 0 needs no reason code, so only this check can find that one missing.
    rows = label_rows()
    del rows[0][field]
    write_jsonl(inputs / "labels.jsonl", rows)
    assert_refused(inputs, capsys, 1, f"the labels line 1: no {field} field")


def write_change(folder, change, code):
    """Give row 1 the labels of one of CHANGES, and the reason code `code`."""
    weak_labels, reviewed = CHANGES[change]
    lines = (folder / "weak.jsonl").read_bytes().splitlines()
    weak = [json.loads(line) for line in lines]
    weak[1]["labels"] = weak_labels
    write_jsonl(folder / "weak.jsonl", weak)
    write_join_header(folder, UNTITLED_IDS)
    rows = label_rows()
    rows[1].update(labels=reviewed, reason_code=code)
    write_jsonl(folder / "labels.jsonl", rows)


@pytest.mark.parametrize("code", list(CHANGES))
def test_correct_code_that_fits_the_change_passes(inputs, code):
    """Check each reason code passes with the label change that it names."""
    write_change(inputs, code, code)
    assert run(inputs) == 0


@pytest.mark.parametrize(
    ("change", "code"),
    [(change, code) for change in CHANGES for code in CHANGES if change != code],
)
def test_correct_code_that_does_not_fit_the_change_fails(inputs, capsys, change, code):
    """Check each reason code fails with a label change that it does not name."""
    write_change(inputs, change, code)
    message = "the labels line 2: reason_code does not fit the change"
    assert_refused(inputs, capsys, 1, message)


@pytest.mark.parametrize("code", ["no_v0_topic", "title_unclear"])
def test_each_none_fits_code_passes(inputs, code):
    """Check each reason code allowed for none_fits passes."""
    rows = label_rows()
    rows[3]["reason_code"] = code
    write_jsonl(inputs / "labels.jsonl", rows)
    assert run(inputs) == 0


def test_default_row_count_is_300(inputs, capsys):
    """Check a run without --n expects 300 rows."""
    assert run(inputs, n=None) == 1
    assert "the labels have 6 rows, expected 300" in capsys.readouterr().err
    assert not (inputs / "report.json").exists()


@pytest.mark.parametrize("stale", [("synthgamma",), (*STALE, "synthgamma")])
def test_unknown_stale_client_is_refused(inputs, capsys, stale):
    """Check a stale client that the selection lacks is refused."""
    assert run(inputs, stale=stale) == 2
    assert "a stale client is not a client" in capsys.readouterr().err
    assert not (inputs / "report.json").exists()


def test_other_taxonomy_version_is_refused(inputs, capsys):
    """Check a taxonomy file that is not version v0 is refused."""
    path = inputs / "taxonomy.md"
    path.write_bytes(path.read_bytes().replace(b"| v0 |", b"| v1 |"))
    assert_refused(inputs, capsys, 2, "the taxonomy is not version v0")


def test_repeated_json_key_is_refused(inputs, capsys):
    """Check a labels row that repeats a JSON key is refused."""
    path = inputs / "labels.jsonl"
    path.write_bytes(path.read_bytes().replace(b"{", b'{"labels": [], ', 1))
    assert_refused(inputs, capsys, 2, "the labels line 1: not valid JSON")


def test_selected_id_without_weak_row_is_refused(inputs, capsys):
    """Check a selected id that has no weak-label row is refused."""
    path = inputs / "weak.jsonl"
    path.write_bytes(b"".join(path.read_bytes().splitlines(keepends=True)[1:]))
    assert_refused(inputs, capsys, 2, "the selection line 2: no weak-label row")


def test_existing_report_is_kept(inputs, capsys):
    """Check a report file that already exists is refused and keeps its bytes."""
    (inputs / "report.json").write_bytes(b"kept")
    assert run(inputs) == 2
    assert "cannot write the report" in capsys.readouterr().err
    assert (inputs / "report.json").read_bytes() == b"kept"


# ----------------------------------------------------------------- privacy


def test_no_id_no_socket_and_only_the_named_files(inputs, capsys, recorder):
    """Check a run shows no id, uses no socket and opens only its named files."""
    code = run(inputs)
    recorder.active = False
    assert code == 0
    captured = capsys.readouterr()
    assert_no_id(captured.out + captured.err)
    assert_no_id((inputs / "report.json").read_bytes().decode("utf-8"))
    assert recorder.sockets == []
    opened = sorted(path.name for path in recorder.opened if path.parent == inputs)
    assert opened == [
        "join_header.json",
        "labels.jsonl",
        "report.json",
        "selection.csv",
        "taxonomy.md",
        "weak.jsonl",
    ]


def test_recorder_sees_a_swallowed_socket(recorder):
    """Check the recorder keeps a socket event whose error the caller hides."""
    # Without this, an empty list above could mean a recorder that never fires.
    try:
        socket.socket().close()
    except RuntimeError:
        pass
    recorder.active = False
    assert recorder.sockets == ["socket.__new__"]
