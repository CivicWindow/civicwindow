# Enforcement: pytest runs this file and Ruff checks it, both in the python-checks
# job of CI; the job first runs on the first pull request after the repository is
# published, and review is the check until then.
"""Checks of the exact-GELU formula (a-1) in ``conversion/convert_models.py``.

The first test needs only the standard library, so it runs in CI and on Windows.
It evaluates the formula's steps in float64 and compares them with ``math.erfc``,
so a wrong constant or step fails there. The second test needs torch (the
conversion extra, installed under WSL) and is skipped without it. The script is
loaded by its path, so no ``pyproject.toml`` setting is needed.
"""

import importlib.util
import math
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "conversion" / "convert_models.py"
# The largest float64 error of the formula's steps against math.erfc, on the grid
# below, was measured at 1.18e-08 (it is the formula's own approximation error,
# not rounding). The limit is that value with a margin of about 1.7 times.
FLOAT64_LIMIT = 2e-8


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


def test_a1_in_float64_matches_erfc() -> None:
    """Fail when the formula's steps or constants no longer give exact GELU."""
    script = load_script()
    worst = 0.0
    for number in range(-12_000, 12_001):
        x = number / 1000.0
        exact = 0.5 * x * math.erfc(-x / math.sqrt(2.0))
        worst = max(worst, abs(script.exact_gelu_a1_float(x) - exact))
    assert worst <= FLOAT64_LIMIT, f"largest error {worst:.3e}, limit {FLOAT64_LIMIT}"


BAND_EDGES = (0.0, 1.0, 2.0, 4.0, 8.0, 16.0)


def band_rows(numpy, grid, g32, g64, a1):
    """Return one row per band and sign, with both clauses of the pass rule.

    ``mine`` is the largest |A1 - G64|, ``own`` the largest |G32 - G64| and ``unit``
    the float32 spacing at the band's lower edge (at least 1). Clause 1 holds when
    mine <= own + unit, and clause 2 holds when mine <= 4 * unit.
    """
    absx = numpy.abs(grid.astype(numpy.float64))
    rows = []
    for low, high in zip(BAND_EDGES, BAND_EDGES[1:]):
        for sign in (1, -1):
            side = grid >= 0 if sign > 0 else grid < 0
            chosen = (absx >= low) & (absx < high) & side
            unit = float(numpy.spacing(numpy.float32(max(low, 1.0))))
            own = float(numpy.abs(g32[chosen] - g64[chosen]).max())
            mine = float(numpy.abs(a1[chosen] - g64[chosen]).max())
            rows.append(
                {
                    "low": low,
                    "sign": sign,
                    "mine": mine,
                    "own": own,
                    "unit": unit,
                    "clause1": mine <= own + unit,
                    "clause2": mine <= 4 * unit,
                }
            )
    return rows


def band_table(rows):
    """Return the rows as text, one line each, with every value printed by repr."""
    return "\n".join(
        f"band {r['low']!r} sign {r['sign']!r} mine={r['mine']!r} own={r['own']!r} "
        f"unit={r['unit']!r} clause1={r['clause1']!r} clause2={r['clause2']!r}"
        for r in rows
    )


def failure_message(torch, numpy, rows):
    """Return the table text, then one line with the setup of this run."""
    setup = (
        f"setup torch={torch.__version__} numpy={numpy.__version__} "
        f"threads={torch.get_num_threads()} "
        f"cpu={torch.backends.cpu.get_cpu_capability()}"
    )
    return band_table(rows) + "\n" + setup


def test_a1_in_torch_is_no_worse_than_torchs_own_gelu() -> None:
    """Fail when a-1 in float32 is worse than torch's GELU, by band and sign."""
    torch = pytest.importorskip(
        "torch", reason="needs the conversion extra; runs under WSL"
    )
    numpy = pytest.importorskip("numpy")
    script = load_script()
    module = script.make_exact_gelu_a1().eval()
    grid = numpy.linspace(-12.0, 12.0, 100_001).astype(numpy.float32)
    x32 = torch.from_numpy(grid)
    gelu = torch.nn.functional.gelu
    with torch.no_grad():
        g32 = gelu(x32).numpy().astype(numpy.float64)
        g64 = gelu(x32.double()).numpy()
        a1 = module(x32).numpy().astype(numpy.float64)
    rows = band_rows(numpy, grid, g32, g64, a1)
    # The message holds the setup, so a failure shows which torch build ran it.
    message = failure_message(torch, numpy, rows)
    assert all(r["clause1"] and r["clause2"] for r in rows), message
