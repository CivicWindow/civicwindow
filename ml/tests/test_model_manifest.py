"""Tests for ml/manifests/check_model_manifest.py (T-023 r3, phase D; A-049c R-1).

Every manifest here is written synthetic text with visible placeholder hashes; no
real model, file or record is read. Standard library and pytest only; no network.

The option allow_tbs_runtime is passed only here, and only for manifests that hold
the "TBS" runtime placeholder (T-023 AC-10b).
"""

from __future__ import annotations

import ast
import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ML_ROOT = Path(__file__).resolve().parents[1]
MANIFESTS = ML_ROOT / "manifests"
CHECKER_FILE = MANIFESTS / "check_model_manifest.py"
VALID = MANIFESTS / "model_manifest_valid.json"
MISSING_SHA256 = MANIFESTS / "model_manifest_invalid_missing_sha256.json"
# A-049c R-1: this fixture always holds "TBS" (on its second model only), whatever
# the valid example holds after W3-10, so the default refusal keeps its own test.
FIXTURES = ML_ROOT / "tests" / "fixtures" / "model_manifest"
RUNTIME_TBS = FIXTURES / "model_manifest_invalid_runtime_tbs.json"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "civicwindow_ml_check_model_manifest",
        CHECKER_FILE,
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


cm = _load_checker()
P = cm.Problem


def _models(path: Path) -> list[dict]:
    return json.loads(path.read_text("utf-8"))["models"]


def _holds_tbs(path: Path) -> bool:
    return any(m.get("runtime") == "TBS" for m in _models(path))


# Until W3-10 the examples hold "TBS", so their cases pass the option; after W3-10
# they hold the engine name and the cases run with the default. The switch follows
# the file.
TBS_NOW = _holds_tbs(VALID)


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "model_manifest.json"
    path.write_text(text, encoding="utf-8")
    return path


def _valid_data() -> dict:
    return json.loads(VALID.read_text("utf-8"))


# AC-1: the schema, on the two examples.


def test_ac1_valid_example_passes():
    """Check that the valid example has no problems."""
    assert cm.check(VALID, allow_tbs_runtime=TBS_NOW) == []


def test_ac1_missing_sha256_example_fails_at_sha256():
    """Check that the missing-sha256 example fails at models[0].sha256 only."""
    tbs = _holds_tbs(MISSING_SHA256)
    problems = cm.check(MISSING_SHA256, allow_tbs_runtime=tbs)
    assert problems == [P("models[0].sha256", "missing_required")]


# AC-2: strictness. Each case edits the valid example's text in one place.


def _edited(old: str, new: str) -> str:
    text = VALID.read_text("utf-8")
    assert text.count(old) >= 1, old
    return text.replace(old, new, 1)


SIZE = '"size_bytes": 1000,'
NON_FINITE = [P("$", "non_finite_number")]


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        pytest.param(
            '"task": "classification",',
            '"task": "classification", "extra_field": "x",',
            [P("models[0].extra_field", "unknown_field")],
            id="unknown_field",
        ),
        pytest.param(
            '"version": "0.0.0-example",',
            '"version": null,',
            [P("models[0].version", "null_value")],
            id="null",
        ),
        pytest.param(
            '"task": "classification",',
            '"task": "classification", "task": "matching",',
            [P("$", "duplicate_name")],
            id="repeated_name",
        ),
        pytest.param(SIZE, '"size_bytes": NaN,', NON_FINITE, id="NaN"),
        pytest.param(SIZE, '"size_bytes": Infinity,', NON_FINITE, id="Infinity"),
        pytest.param(SIZE, '"size_bytes": -Infinity,', NON_FINITE, id="-Infinity"),
    ],
)
def test_ac2_strictness(tmp_path, old, new, expected):
    """Check that each one-place text edit gives its own problem."""
    path = _write(tmp_path, _edited(old, new))
    assert cm.check(path, allow_tbs_runtime=TBS_NOW) == expected


@pytest.mark.parametrize(
    "text",
    ['{"a": 1, "a": 2}', '{"a": NaN}', '{"a": Infinity}', '{"a": -Infinity}'],
)
def test_ac2_plain_json_loads_would_accept_these(text):
    """Check that plain json.loads accepts the texts the checker refuses."""
    # Why the checker sets object_pairs_hook and parse_constant (AC-2, A-049 R-3).
    json.loads(text)


# AC-3: required fields. Each case removes one field from the valid example.

M0 = ("models", 0)
REC = (*M0, "record")
REQUIRED_PATHS = (
    [(key,) for key in cm.TOP_FIELDS]
    + [(*M0, key) for key in cm.MODEL_FIELDS]
    + [(*M0, "companions", 0, key) for key in cm.COMPANION_FIELDS]
    + [(*REC, key) for key in cm.RECORD_FIELDS]
    + [(*REC, "source", key) for key in cm.SOURCE_FIELDS]
    + [(*REC, "inputs", 0, key) for key in cm.TENSOR_FIELDS]
    + [(*REC, "evaluation", key) for key in cm.EVALUATION_FIELDS]
)


def _where(path: tuple) -> str:
    out = ""
    for part in path:
        if isinstance(part, int):
            out += f"[{part}]"
        else:
            out += f".{part}" if out else part
    return out


@pytest.mark.parametrize("path", REQUIRED_PATHS, ids=_where)
def test_ac3_removing_a_required_field_fails(tmp_path, path):
    """Check that removing one required field fails at that field."""
    data = _valid_data()
    parent = data
    for part in path[:-1]:
        parent = parent[part]
    del parent[path[-1]]
    file = _write(tmp_path, json.dumps(data))
    expected = [P(_where(path), "missing_required")]
    assert cm.check(file, allow_tbs_runtime=TBS_NOW) == expected


def test_ac3_rollback_needs_both_fields_once_it_is_not_empty(tmp_path):
    """Check that a non-empty rollback without previous_sha256 fails."""
    data = _valid_data()
    data["models"][0]["record"]["rollback"] = {"previous_version": "0.0.0-previous"}
    file = _write(tmp_path, json.dumps(data))
    problems = cm.check(file, allow_tbs_runtime=TBS_NOW)
    where = "models[0].record.rollback.previous_sha256"
    assert problems == [P(where, "missing_required")]


def test_ac3_empty_companions_and_rollback_pass(tmp_path):
    """Check that empty companions and an empty rollback pass."""
    data = _valid_data()
    for model in data["models"]:
        model["companions"] = []
        model["record"]["rollback"] = {}
    file = _write(tmp_path, json.dumps(data))
    assert cm.check(file, allow_tbs_runtime=TBS_NOW) == []


# The format's value rules (T-023 section 2; the L120 draft's field table).


def _set(data: dict, path: tuple, value) -> None:
    parent = data
    for part in path[:-1]:
        parent = parent[part]
    parent[path[-1]] = value


def _case(path: tuple, value, reason: str, case_id: str):
    return pytest.param(path, value, reason, id=case_id)


COMP0 = (*M0, "companions", 0)
IN0 = (*REC, "inputs", 0)


@pytest.mark.parametrize(
    ("path", "value", "reason"),
    [
        _case(("manifest_version",), "v0.2", "bad_value", "manifest_version"),
        _case(("models",), [], "bad_value", "models_empty"),
        _case((*M0, "id"), "civic classifier", "bad_value", "id_pattern"),
        _case((*M0, "task"), "ranking", "bad_value", "task"),
        _case((*M0, "runtime"), "", "bad_value", "runtime_empty"),
        _case((*M0, "file_name"), "..", "bad_value", "file_name_dotdot"),
        _case((*M0, "file_name"), "sub/model.bin", "bad_value", "file_name_slash"),
        _case((*M0, "size_bytes"), 0, "bad_value", "size_zero"),
        _case((*M0, "size_bytes"), 2147483648, "bad_value", "size_over"),
        _case((*M0, "size_bytes"), True, "wrong_type", "size_bool"),
        _case((*M0, "size_bytes"), 1000.0, "wrong_type", "size_float"),
        _case((*M0, "sha256"), "A" * 64, "bad_value", "sha256_upper"),
        _case((*M0, "sha256"), "0" * 63, "bad_value", "sha256_short"),
        _case((*COMP0, "name"), "Parameters", "bad_value", "companion_upper"),
        _case((*COMP0, "name"), "a:b", "bad_value", "companion_colon"),
        _case((*REC, "source", "code_commit"), "abc", "bad_value", "commit"),
        _case((*IN0, "element_type"), "int8", "bad_value", "element_type"),
        _case((*IN0, "shape", 0), 0, "bad_value", "shape_zero"),
        _case((*REC, "outputs"), [], "bad_value", "outputs_empty"),
    ],
)
def test_value_rules(path, value, reason):
    """Check that each bad value fails at its field with its reason."""
    data = _valid_data()
    _set(data, path, value)
    problems = cm.check_data(data, allow_tbs_runtime=TBS_NOW)
    assert problems == [P(_where(path), reason)]


def test_duplicate_id_fails():
    """Check that a repeated model id fails at the second model."""
    data = _valid_data()
    data["models"][1]["id"] = data["models"][0]["id"]
    problems = cm.check_data(data, allow_tbs_runtime=TBS_NOW)
    assert problems == [P("models[1].id", "duplicate_id")]


def test_file_name_is_unique_across_the_whole_manifest():
    """Check that a file name repeated across models fails."""
    data = _valid_data()
    first = data["models"][0]["companions"][1]["file_name"]
    data["models"][1]["companions"][0]["file_name"] = first
    problems = cm.check_data(data, allow_tbs_runtime=TBS_NOW)
    where = "models[1].companions[0].file_name"
    assert problems == [P(where, "duplicate_file_name")]


def test_companion_name_is_unique_in_its_entry():
    """Check that a companion name repeated in one model fails."""
    data = _valid_data()
    data["models"][0]["companions"][1]["name"] = "parameters"
    problems = cm.check_data(data, allow_tbs_runtime=TBS_NOW)
    assert problems == [P("models[0].companions[1].name", "duplicate_companion")]


def test_bad_json_and_non_object_top_level(tmp_path):
    """Check that bad JSON and a non-object top level each fail at $."""
    assert cm.check(_write(tmp_path, "{")) == [P("$", "bad_json")]
    assert cm.check(_write(tmp_path, "[]")) == [P("$", "wrong_type")]


# AC-10, AC-10a and the paired case: the dedicated always-TBS fixture (A-049c R-1).

TBS_AT_RUNTIME = [P("models[1].runtime", "tbs_runtime")]


def test_ac10_tbs_fixture_holds_tbs():
    """Check that the always-TBS fixture holds TBS on its second model."""
    # Guards the fixture: it must keep "TBS" after W3-10, or the cases below
    # prove nothing.
    runtimes = [m["runtime"] for m in _models(RUNTIME_TBS)]
    assert runtimes == ["synthetic-engine", "TBS"]


def test_ac10_default_refuses_tbs_at_runtime():
    """Check that the default call refuses the TBS runtime."""
    assert cm.check(RUNTIME_TBS) == TBS_AT_RUNTIME


def test_ac10a_tbs_fixture_without_the_option_fails():
    """Check that the TBS fixture fails with the option set to False."""
    assert cm.check(RUNTIME_TBS, allow_tbs_runtime=False) == TBS_AT_RUNTIME


def test_ac10_paired_tbs_fixture_with_the_option_passes():
    """Check that the TBS fixture passes with the option set to True."""
    assert cm.check(RUNTIME_TBS, allow_tbs_runtime=True) == []


def test_ac10a_valid_example_default_refuses_each_tbs_runtime():
    """Check that the default call refuses each TBS runtime in the example."""
    # AC-10a as the ticket words it. True before W3-10 (both models "TBS") and
    # after it (no "TBS", so no problem), because the expectation follows the file.
    expected = [
        P(f"models[{i}].runtime", "tbs_runtime")
        for i, m in enumerate(_models(VALID))
        if m["runtime"] == "TBS"
    ]
    assert cm.check(VALID) == expected


def test_ac10_cli_refuses_tbs(capsys):
    """Check that the CLI returns 1 and prints the TBS problem."""
    assert cm.main([str(RUNTIME_TBS)]) == 1
    assert "models[1].runtime: tbs_runtime" in capsys.readouterr().out


def test_ac10_option_is_keyword_only():
    """Check that the option cannot be passed by position."""
    with pytest.raises(TypeError):
        cm.check(RUNTIME_TBS, True)


# AC-10b: the option's reach.


def _calls_to_check(tree: ast.AST):
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Name) and node.func.id == "check":
            yield node


def test_ac10b_cli_calls_check_without_the_option():
    """Check that main calls check with no keyword and has no option parser."""
    source = CHECKER_FILE.read_text("utf-8")
    tree = ast.parse(source)
    main = next(
        n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main"
    )
    calls = list(_calls_to_check(main))
    assert calls, "main does not call check"
    for call in calls:
        assert [k.arg for k in call.keywords] == []
    names = {n.id for n in ast.walk(main) if isinstance(n, ast.Name)}
    assert "allow_tbs_runtime" not in names
    assert "argparse" not in source


def test_ac10b_no_true_option_outside_tests():
    """Check that no file outside tests sets the option to True."""
    tests_dir = ML_ROOT / "tests"
    found = []
    for path in ML_ROOT.rglob("*.py"):
        rel = path.relative_to(ML_ROOT)
        if path.is_relative_to(tests_dir):
            continue
        if any(part.startswith(".") for part in rel.parts):
            continue
        text = path.read_text("utf-8", errors="replace").replace(" ", "")
        if "allow_tbs_runtime=True" in text:
            found.append(str(rel))
    assert found == []


def test_ac10b_cli_on_valid_example_follows_its_runtime(capsys):
    """Check that the CLI result on the example follows its runtime value."""
    # Before W3-10 the CLI refuses the example (it holds "TBS"); after, it passes.
    assert cm.main([str(VALID)]) == (1 if TBS_NOW else 0)
    capsys.readouterr()


def test_examples_differ_only_by_the_removed_sha256():
    """Check that the two examples differ only by models[0].sha256."""
    valid = _valid_data()
    missing = json.loads(MISSING_SHA256.read_text("utf-8"))
    expected = copy.deepcopy(valid)
    del expected["models"][0]["sha256"]
    assert missing == expected
