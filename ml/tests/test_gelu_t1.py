# Enforcement: pytest runs this file and Ruff checks it, both in the python-checks
# job of CI; the job first runs on the first pull request after the repository is
# published, and review is the check until then.
"""Checks of T-1 and the attention fix (B-CAT) in ``conversion/convert_models.py``.

T-1 is EmbeddingGemma 2's tanh GELU written as x / (1 + exp(-2u)). Every
reference here is built from its own literals, sqrt(2 / pi) and 0.044715, never
from the script's constants, so a wrong constant in the script fails a test. The
first four tests need only the standard library, so they run in CI and on
Windows. The last test needs torch (the conversion extra, installed under WSL)
and is skipped without it; the preflight runs the same checks as P-SELF. The
script is loaded by its path, so no ``pyproject.toml`` setting is needed.
"""

import ast
import importlib.util
import math
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "conversion" / "convert_models.py"
# The tanh GELU's constants, written out here (independent of the script).
TANH_C = math.sqrt(2.0 / math.pi)
TANH_K = 0.044715
# The code that the converted EmbeddingGemma 2 runs (AC-3): no call of these.
EXPORTED_FUNCTIONS = ("tanh_gelu_t1", "make_tanh_gelu_t1", "gemma_attention_fix")
BANNED_CALLS = (
    "torch.tanh(",
    "torch.sigmoid(",
    "F.gelu(",
    "torch.nn.functional.gelu(",
    "torch.erf(",
    "torch.special",
)
# Two float64 forms of one function agree to rounding: |x| <= 12, so 1e-13.
FLOAT64_LIMIT = 1e-13
# Relative agreement of two non-cancelling float64 forms in the negative tail.
TAIL_RELATIVE_LIMIT = 1e-12
# The number of rows self_checks() returns (P-SELF).
SELF_CHECK_ROWS = 6


def load_script():
    """Load convert_models.py by its path, without writing bytecode."""
    spec = importlib.util.spec_from_file_location("convert_models_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def safe_exp(value):
    """Return exp(value), or infinity where math.exp would overflow (as torch)."""
    return math.exp(value) if value < 709.0 else math.inf


def inner(x):
    """Return u = sqrt(2 / pi) (x + 0.044715 x^3), from this file's literals."""
    return TANH_C * (x + TANH_K * x * x * x)


def tanh_form(x):
    """Return the tanh GELU as 0.5 x (1 + tanh(u)) in float64."""
    return 0.5 * x * (1.0 + math.tanh(inner(x)))


def tail_form(x):
    """Return the tanh GELU as x e^(2u) / (1 + e^(2u)), for x < 0: no cancellation."""
    grow = math.exp(2.0 * inner(x))
    return x * grow / (1.0 + grow)


def test_exported_code_calls_no_tanh_gelu_erf_or_sigmoid() -> None:
    """Fail when the code S runs calls tanh, sigmoid, gelu, erf or torch.special."""
    text = SCRIPT.read_text(encoding="utf-8")
    tree = ast.parse(text)
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in EXPORTED_FUNCTIONS:
            found[node.name] = ast.get_source_segment(text, node)
    assert sorted(found) == sorted(EXPORTED_FUNCTIONS), f"found {sorted(found)}"
    for name, source in found.items():
        for call in BANNED_CALLS:
            assert call not in source, f"{name} contains {call}"


def test_script_constants_are_the_tanh_gelu_constants() -> None:
    """Fail when the script's c or k is not sqrt(2 / pi) or 0.044715."""
    script = load_script()
    assert abs(script.GELU_TANH_C - TANH_C) <= 1e-16, script.GELU_TANH_C
    assert script.GELU_TANH_K == TANH_K, script.GELU_TANH_K


def test_t1_in_float64_equals_the_tanh_form() -> None:
    """Fail when T-1's steps or constants no longer give the tanh GELU."""
    script = load_script()
    worst = 0.0
    for number in range(-2_000, 12_001):
        x = number / 1000.0
        error = abs(script.tanh_gelu_t1(x, safe_exp) - tanh_form(x))
        worst = max(worst, error)
    assert worst <= FLOAT64_LIMIT, f"largest error {worst:.3e}, limit {FLOAT64_LIMIT}"


def test_t1_keeps_the_negative_tail_and_the_limits() -> None:
    """Fail when T-1 loses the tail the tanh form rounds away, or a limit value."""
    script = load_script()
    assert tanh_form(-8.0) == 0.0
    for number in range(-12_000, -1_999, 250):
        x = number / 1000.0
        ours = script.tanh_gelu_t1(x, safe_exp)
        wanted = tail_form(x)
        relative = abs(ours - wanted) / abs(wanted)
        assert relative <= TAIL_RELATIVE_LIMIT, f"T-1({x}) {ours}, wanted {wanted}"
    tail = script.tanh_gelu_t1(-8.0, safe_exp)
    assert -4e-21 < tail < -2e-21, f"T-1(-8) is {tail}"
    assert script.tanh_gelu_t1(1e3, safe_exp) == 1e3
    low = script.tanh_gelu_t1(-1e3, safe_exp)
    assert low == 0.0 and math.copysign(1.0, low) < 0.0, f"T-1(-1e3) is {low}"
    for x in (10.06, -10.06):
        value = script.tanh_gelu_t1(x, safe_exp)
        same_sign = math.copysign(1.0, value) == math.copysign(1.0, x)
        assert math.isfinite(value) and same_sign, f"T-1({x}) is {value}"


def test_self_checks_pass() -> None:
    """Fail when a T-1, slot, hook, export or attention-fix self-check fails."""
    pytest.importorskip("torch", reason="needs the conversion extra; runs under WSL")
    pytest.importorskip("numpy")
    script = load_script()
    rows = script.self_checks()
    assert len(rows) == SELF_CHECK_ROWS, f"{len(rows)} rows"
    failed = [f"{name}: {text}" for name, ok, text in rows if not ok]
    assert not failed, "; ".join(failed)
