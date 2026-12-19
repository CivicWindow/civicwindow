"""Tests for ml/labelling/weak_labels.py (tests 1 to 9; rules r2, 10 to 13).

Synthetic text only: every title here is written for this file, and no fixture
holds copy data. No test opens a socket.
"""

from __future__ import annotations

import ast
import hashlib
import json
import socket
from pathlib import Path

import pytest

from ml.labelling import weak_labels

TESTS_DIR = Path(__file__).resolve().parent
ML_DIR = TESTS_DIR.parent
SOURCE_FILE = ML_DIR / "labelling" / "weak_labels.py"
RULES_FILE = ML_DIR / "labelling" / "weak_label_rules_v0_r2.json"
FIRST_RULES_FILE = ML_DIR / "labelling" / "weak_label_rules_v0.json"
MATTER_FIELDS = (
    "MatterId",
    "MatterGuid",
    "MatterIntroDate",
    "MatterBodyName",
    "MatterTypeName",
    "MatterStatusName",
    "MatterName",
    "MatterTitle",
    "MatterLastModifiedUtc",
)
NEGATIVE_TEXT = "Synthetic item on nothing listed"
OTHER_BODY = "Synthetic Other Body"
HOUSING_BODY = "Synthetic Housing Committee"
SHIPPED_RULES = weak_labels.load_rules(RULES_FILE)


# ---------------------------------------------------------------- fixtures


def matter(matter_id, name, title=None, body=OTHER_BODY):
    """Return a synthetic matter row with the nine fields."""
    row = dict.fromkeys(MATTER_FIELDS)
    row.update(
        MatterId=matter_id, MatterName=name, MatterTitle=title, MatterBodyName=body
    )
    return row


def record(name, title=None, body=OTHER_BODY):
    """Return a synthetic record as label_record takes it."""
    return {**matter(1, name, title, body), "id": "synthclient-1", "client": "x"}


def sha256(path):
    """Return the sha256 hex digest of the file at `path`."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_taxonomy(folder, ids=weak_labels.TAXONOMY_V0_IDS):
    """Write a synthetic taxonomy file whose topic table lists `ids`."""
    lines = ["# Synthetic taxonomy", "", "| id | name |", "|---|---|"]
    lines += [f"| `{label}` | {label} |" for label in ids]
    path = folder / "taxonomy.md"
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return path


def write_rules(folder, rules):
    """Write a rules file holding `rules`."""
    path = folder / "rules.json"
    path.write_bytes(json.dumps({"rules": rules}).encode("utf-8"))
    return path


def make_copy(root, clients):
    """Write a synthetic copy: <client>/matters.jsonl, run_report.json, sums."""
    copy = root / "copy_synthetic"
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


def rule(rule_id, kind, field, match, labels):
    """Return one synthetic row of the rules file."""
    return {
        "rule_id": rule_id,
        "kind": kind,
        "field": field,
        "match": match,
        "labels": labels,
        "taxonomy_version": "v0",
    }


# Synthetic rules that use both kinds, for the queue reasons.
SYNTH_RULES = [
    rule(
        "t_cat_housing",
        "source_category",
        "MatterBodyName",
        [HOUSING_BODY],
        ["housing"],
    ),
    rule("t_kw_housing", "keyword", "MatterName", ["housing"], ["housing"]),
    rule("t_kw_park", "keyword", "MatterName", ["park"], ["public_space"]),
]
# One synthetic record per queue reason: (reason, name, body).
QUEUE_CASES = [
    ("no_rule", NEGATIVE_TEXT, OTHER_BODY),
    ("category_only", NEGATIVE_TEXT, HOUSING_BODY),
    ("keyword_only", "Synthetic housing item", OTHER_BODY),
    ("agree", "Synthetic housing item", HOUSING_BODY),
    ("conflict", "Synthetic park item", HOUSING_BODY),
]
COPY_ROWS = {
    "synthalpha": [
        matter(12, "Synthetic rezoning for housing near the river", body=HOUSING_BODY),
        matter(3, None, "Synthetic title for a new park plaza"),
        matter(7, NEGATIVE_TEXT, body=HOUSING_BODY),
    ],
    "synthbeta": [
        matter(5, "Synthetic park item", body=HOUSING_BODY),
        matter(1, None, None),
    ],
}
FIXTURE_TEXTS = sorted(
    {
        row[key]
        for rows in COPY_ROWS.values()
        for row in rows
        for key in ("MatterName", "MatterTitle", "MatterBodyName")
        if isinstance(row[key], str)
    }
)


@pytest.fixture
def synthetic_copy(tmp_path):
    """Return (root, copy, sums, rules, taxonomy) for the synthetic inputs."""
    copy, sums = make_copy(tmp_path, COPY_ROWS)
    rules = write_rules(tmp_path, SYNTH_RULES)
    taxonomy = write_taxonomy(tmp_path)
    return tmp_path, copy, sums, rules, taxonomy


def run_args(copy, sums, out, rules, taxonomy):
    """Return the command line for one run."""
    return [
        "run",
        "--copy",
        str(copy),
        "--sums",
        str(sums),
        "--out",
        str(out),
        "--rules",
        str(rules),
        "--taxonomy",
        str(taxonomy),
    ]


# Test 1: every shipped rule fires on a positive and stays silent on a negative.

POSITIVE_CASES = [(r.rule_id, term) for r in SHIPPED_RULES for term in r.match]


def test_1_the_shipped_rules_file_loads():
    """Check that the shipped rules file loads, with unique rule ids."""
    assert SHIPPED_RULES
    assert len({r.rule_id for r in SHIPPED_RULES}) == len(SHIPPED_RULES)


@pytest.mark.parametrize("rule_id, term", POSITIVE_CASES)
def test_1_each_rule_fires_on_a_synthetic_positive(rule_id, term):
    """Check that each shipped term fires its rule and gives its labels."""
    (shipped,) = [r for r in SHIPPED_RULES if r.rule_id == rule_id]
    item = record(NEGATIVE_TEXT)
    if shipped.kind == "keyword":
        item[shipped.field] = f"Synthetic item on {term.upper()} today"
    else:
        item[shipped.field] = term
    result = weak_labels.label_record(item, SHIPPED_RULES)
    assert rule_id in result["fired"]
    assert set(shipped.labels) <= set(result["labels"])


@pytest.mark.parametrize("rule_id", [r.rule_id for r in SHIPPED_RULES])
def test_1_each_rule_is_silent_on_a_synthetic_negative(rule_id):
    """Check that no shipped rule fires on the negative text."""
    result = weak_labels.label_record(record(NEGATIVE_TEXT), SHIPPED_RULES)
    assert rule_id not in result["fired"]


def test_1_keywords_match_whole_words_only():
    """Check that a keyword inside a longer word does not fire."""
    result = weak_labels.label_record(record("Synthetic parkway taxi"), SHIPPED_RULES)
    assert result["fired"] == []


# Test 2: load_rules refuses an unknown id, a duplicate rule_id, an unknown kind.

BAD_RULES = [
    ("unknown id", [rule("t_bad_id", "keyword", "MatterName", ["x"], ["parking"])]),
    (
        "duplicate rule_id",
        [
            rule("t_twice", "keyword", "MatterName", ["x"], ["housing"]),
            rule("t_twice", "keyword", "MatterName", ["y"], ["zoning"]),
        ],
    ),
    ("unknown kind", [rule("t_bad_kind", "model", "MatterName", ["x"], ["housing"])]),
]


@pytest.mark.parametrize("case, rules", BAD_RULES, ids=[c for c, _ in BAD_RULES])
def test_2_load_rules_refuses_and_names_the_rule(case, rules, tmp_path):
    """Check that load_rules raises with exit code 2, naming the bad rule."""
    path = write_rules(tmp_path, rules)
    with pytest.raises(weak_labels.WeakLabelError) as info:
        weak_labels.load_rules(path)
    assert info.value.exit_code == 2
    assert repr(rules[-1]["rule_id"]) in str(info.value)


@pytest.mark.parametrize("case, rules", BAD_RULES, ids=[c for c, _ in BAD_RULES])
def test_2_the_command_exits_2_and_names_the_rule(case, rules, synthetic_copy, capsys):
    """Check that a bad rules file exits 2, names the rule and writes nothing."""
    root, copy, sums, _, taxonomy = synthetic_copy
    bad = root / "bad"
    bad.mkdir()
    path = write_rules(bad, rules)
    out = root / "out"
    code = weak_labels.main(run_args(copy, sums, out, path, taxonomy))
    assert code == 2
    assert rules[-1]["rule_id"] in capsys.readouterr().err
    assert not out.exists()


# Test 3: multi-label.


def test_3_a_rezoning_for_housing_title_gives_both_labels():
    """Check that one title can give two labels, in sorted order."""
    item = record("Synthetic rezoning for housing near the river")
    result = weak_labels.label_record(item, SHIPPED_RULES)
    assert {"housing", "zoning"} <= set(result["labels"])
    assert result["labels"] == sorted(result["labels"])


# Test 4: all five queue reasons.


@pytest.mark.parametrize("reason, name, body", QUEUE_CASES)
def test_4_each_queue_reason_has_a_fixture(reason, name, body, tmp_path):
    """Check that each fixture record gets its queue reason."""
    rules = weak_labels.load_rules(write_rules(tmp_path, SYNTH_RULES))
    result = weak_labels.label_record(record(name, body=body), rules)
    assert result["queue_reason"] == reason


def test_4_conflict_and_agree_follow_shared_ids(tmp_path):
    """Check the labels and fired rules of a conflict record."""
    rules = weak_labels.load_rules(write_rules(tmp_path, SYNTH_RULES))
    conflict = weak_labels.label_record(
        record("Synthetic park item", body=HOUSING_BODY), rules
    )
    assert conflict["labels"] == ["housing", "public_space"]
    assert conflict["fired"] == ["t_cat_housing", "t_kw_park"]


def test_4_the_run_counts_all_five_reasons(synthetic_copy):
    """Check the header counts and input hashes of a full run."""
    root, copy, sums, rules, taxonomy = synthetic_copy
    out = root / "out"
    assert weak_labels.main(run_args(copy, sums, out, rules, taxonomy)) == 0
    header = json.loads((out / "weak_labels_header.json").read_text("utf-8"))
    assert header["counts_per_queue_reason"] == {
        reason: 1 for reason in weak_labels.QUEUE_REASONS
    }
    assert header["counts_per_label"]["housing"] == 3
    assert header["counts_per_label"]["public_space"] == 2
    assert header["counts_per_client"] == {"synthalpha": 3, "synthbeta": 2}
    assert header["record_count"] == 5
    assert header["sums_sha256"] == sha256(sums)
    assert header["rules_sha256"] == sha256(rules)
    assert header["taxonomy_sha256"] == sha256(taxonomy)
    assert header["copy_folder"] == "copy_synthetic"


# Test 5: MatterTitle is used when MatterName is null.


def test_5_matter_title_is_read_when_matter_name_is_null():
    """Check that a rule fires on MatterTitle when MatterName is null."""
    result = weak_labels.label_record(
        record(None, "Synthetic housing item"), SHIPPED_RULES
    )
    assert result["fired"] == ["kw_housing_01"]


def test_5_matter_title_is_not_read_when_matter_name_is_set():
    """Check that MatterTitle is ignored when MatterName holds text."""
    result = weak_labels.label_record(
        record(NEGATIVE_TEXT, "Synthetic housing item"), SHIPPED_RULES
    )
    assert result["fired"] == []


# Test 6: idempotency.


def test_6_two_runs_give_byte_identical_outputs(synthetic_copy):
    """Check that two runs give byte-identical, sorted, canonical outputs."""
    root, copy, sums, rules, taxonomy = synthetic_copy
    outs = [root / "out1", root / "out2"]
    for out in outs:
        assert weak_labels.main(run_args(copy, sums, out, rules, taxonomy)) == 0
    for name in weak_labels.OUTPUT_FILES:
        assert (outs[0] / name).read_bytes() == (outs[1] / name).read_bytes()
    lines = (outs[0] / "weak_labels.jsonl").read_text("utf-8").splitlines()
    rows = [json.loads(line) for line in lines]
    for line, row in zip(lines, rows, strict=True):
        assert line == json.dumps(row, sort_keys=True, separators=(",", ":"))
        assert row["labels"] == sorted(row["labels"])
        assert row["fired"] == sorted(row["fired"])
    assert [row["id"] for row in rows] == [
        "synthalpha-3",
        "synthalpha-7",
        "synthalpha-12",
        "synthbeta-1",
        "synthbeta-5",
    ]


# Test 7: a tampered file exits 3 and the out folder stays empty.


def test_7_a_tampered_file_exits_3_and_writes_nothing(synthetic_copy, capsys):
    """Check that a hash mismatch exits 3 and leaves the out folder empty."""
    root, copy, sums, rules, taxonomy = synthetic_copy
    target = copy / "synthbeta" / "matters.jsonl"
    target.write_bytes(target.read_bytes() + b"\n")
    out = root / "out"
    out.mkdir()
    assert weak_labels.main(run_args(copy, sums, out, rules, taxonomy)) == 3
    assert list(out.iterdir()) == []
    assert "synthbeta/matters.jsonl" in capsys.readouterr().err


def test_7_an_unlisted_matters_file_exits_3(synthetic_copy):
    """Check that a matters file absent from the sums exits 3."""
    root, copy, sums, rules, taxonomy = synthetic_copy
    (copy / "synthgamma").mkdir()
    (copy / "synthgamma" / "matters.jsonl").write_bytes(b"")
    out = root / "out"
    assert weak_labels.main(run_args(copy, sums, out, rules, taxonomy)) == 3
    assert not out.exists()


# Test 8: no output file holds any fixture title.


def test_8_no_output_holds_a_fixture_title(synthetic_copy):
    """Check that no output file holds any fixture text, in any case."""
    root, copy, sums, rules, taxonomy = synthetic_copy
    out = root / "out"
    assert weak_labels.main(run_args(copy, sums, out, rules, taxonomy)) == 0
    assert len(FIXTURE_TEXTS) >= 5
    for name in weak_labels.OUTPUT_FILES:
        text = (out / name).read_text("utf-8")
        for title in FIXTURE_TEXTS:
            assert title not in text, name
            assert title.casefold() not in text.casefold(), name


# Test 9: no network.


class NetworkBlockedError(AssertionError):
    """Raised on any socket connect."""


def _refuse(*args, **kwargs):
    raise NetworkBlockedError("a test tried to connect a socket")


def test_9_the_run_never_connects_a_socket(synthetic_copy, monkeypatch):
    """Check that a run passes with every socket connect refused."""
    monkeypatch.setattr(socket.socket, "connect", _refuse)
    root, copy, sums, rules, taxonomy = synthetic_copy
    assert weak_labels.main(run_args(copy, sums, root / "out", rules, taxonomy)) == 0
    with socket.socket() as sock, pytest.raises(NetworkBlockedError):
        sock.connect(("127.0.0.1", 9))


NETWORK_MODULES = {
    "http",
    "urllib",
    "socket",
    "ssl",
    "requests",
    "httpx",
    "aiohttp",
    "urllib3",
    "openai",
}


def test_9_no_http_or_sdk_module_is_imported():
    """Check that weak_labels.py imports no HTTP or model SDK module."""
    names = []
    for node in ast.walk(ast.parse(SOURCE_FILE.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names.append(node.module or "")
    assert names
    assert not {name.split(".")[0] for name in names} & NETWORK_MODULES


# Tests 10 and 11: a category rule needs the whole value; case and spaces do not count.

CATEGORY_CASES = [
    (r.rule_id, r.field, value)
    for r in SHIPPED_RULES
    if r.kind == "source_category"
    for value in r.match
]


@pytest.mark.parametrize("rule_id, field, value", CATEGORY_CASES)
def test_10_a_category_value_fires_in_any_case_and_spacing(rule_id, field, value):
    """Check that a lower-case value and a trailing space still fire the rule."""
    for text in (value.lower(), f"{value} "):
        item = {**record(NEGATIVE_TEXT), field: text}
        assert rule_id in weak_labels.label_record(item, SHIPPED_RULES)["fired"]


@pytest.mark.parametrize("rule_id, field, value", CATEGORY_CASES)
def test_11_a_category_value_with_a_word_added_is_silent(rule_id, field, value):
    """Check that a longer value does not fire the rule."""
    item = {**record(NEGATIVE_TEXT), field: f"{value} Synthetic"}
    assert rule_id not in weak_labels.label_record(item, SHIPPED_RULES)["fired"]


# Test 12: the second revision keeps the first revision's keyword rules.


def test_12_the_keyword_rules_equal_the_first_revision():
    """Check that the nine keyword rules are unchanged."""
    first = weak_labels.load_rules(FIRST_RULES_FILE)
    assert len(first) == 9
    assert [r for r in SHIPPED_RULES if r.kind == "keyword"] == first


# Test 13: the category rules are exactly these three.

EXPECTED_CATEGORY_RULES = [
    (
        "cat_zoning_type_01",
        "MatterTypeName",
        (
            "Zoning Ordinance",
            "Zoning and Neighborhood Plan Amendments",
            "Conditional Use",
        ),
        ("zoning",),
    ),
    (
        "cat_development_type_01",
        "MatterTypeName",
        ("Demolition Permit",),
        ("development",),
    ),
    (
        "cat_local_services_type_01",
        "MatterTypeName",
        ("License",),
        ("local_services",),
    ),
]


def test_13_the_category_rules_are_the_expected_three():
    """Check each category rule's id, field, match and labels."""
    shipped = [
        (r.rule_id, r.field, r.match, r.labels)
        for r in SHIPPED_RULES
        if r.kind == "source_category"
    ]
    assert shipped == EXPECTED_CATEGORY_RULES


# Other refusals.


def test_a_taxonomy_without_the_v0_ids_is_refused(synthetic_copy):
    """Check that a taxonomy missing v0 ids exits 2 and writes nothing."""
    root, copy, sums, rules, _ = synthetic_copy
    folder = root / "tax"
    folder.mkdir()
    taxonomy = write_taxonomy(folder, ("housing", "zoning"))
    out = root / "out"
    assert weak_labels.main(run_args(copy, sums, out, rules, taxonomy)) == 2
    assert not out.exists()


def test_a_non_empty_out_folder_is_refused(synthetic_copy):
    """Check that a non-empty out folder exits 2 and is left as it was."""
    root, copy, sums, rules, taxonomy = synthetic_copy
    out = root / "out"
    out.mkdir()
    (out / "keep.txt").write_bytes(b"x")
    assert weak_labels.main(run_args(copy, sums, out, rules, taxonomy)) == 2
    assert [p.name for p in out.iterdir()] == ["keep.txt"]


# Fails before the change: the PermissionError is not caught.
def test_an_out_folder_that_cannot_be_listed_is_refused(
    synthetic_copy, monkeypatch, capsys
):
    """Check that an out folder the system will not list exits 2 with one line."""
    root, copy, sums, rules, taxonomy = synthetic_copy
    out = root / "out"
    out.mkdir()

    def refuse(self):
        """Refuse to list a folder, as the system does without read access."""
        raise PermissionError(f"synthetic: no access to {self}")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "iterdir", refuse)
        assert weak_labels.main(run_args(copy, sums, out, rules, taxonomy)) == 2
    err = capsys.readouterr().err
    assert err == "weak_labels: cannot read the out folder: PermissionError\n"
    assert list(out.iterdir()) == []


def refuse_one(real, name):
    """Return `real`, changed to refuse the file or folder called `name`."""

    def call(path, *args, **kwargs):
        """Refuse one path, as the system does without access."""
        if Path(path).name == name:
            raise PermissionError(f"synthetic: no access to {path}")
        return real(path, *args, **kwargs)

    return call


# Each refused call: Path method, refused name, exit code, line.
REFUSALS = {
    "listed-file-check": (
        "is_file",
        "run_report.json",
        3,
        "run_report.json: cannot read (PermissionError)",
    ),
    "copy-listing": (
        "glob",
        "copy_synthetic",
        2,
        "cannot list the copy: PermissionError",
    ),
}


# Fails before the change: the PermissionError is not caught.
@pytest.mark.parametrize(
    "method, name, code, line", REFUSALS.values(), ids=list(REFUSALS)
)
def test_a_refused_file_call_exits_with_one_line(
    method, name, code, line, synthetic_copy, monkeypatch, capsys
):
    """Check the exit code and the one line, and that nothing is written."""
    root, copy, sums, rules, taxonomy = synthetic_copy
    out = root / "out"
    with monkeypatch.context() as patch:
        patch.setattr(Path, method, refuse_one(getattr(Path, method), name))
        assert weak_labels.main(run_args(copy, sums, out, rules, taxonomy)) == code
    assert capsys.readouterr().err == f"weak_labels: {line}\n"
    assert not out.exists()
