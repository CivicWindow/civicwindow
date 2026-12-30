"""Known-answer tests of the statistics and of the fixed constants."""

import ast
from pathlib import Path

import pytest

from ml.evaluation import stats

EVALUATION_DIR = Path(__file__).resolve().parents[1] / "evaluation"


def test_wilson_matches_the_known_rows() -> None:
    """Check the Wilson interval and half-width on rows with known answers."""
    low, high = stats.wilson_interval(7, 150)
    assert (low, high) == pytest.approx((0.0228, 0.0932), abs=5e-4)
    low, high = stats.wilson_interval(8, 150)
    assert (low, high) == pytest.approx((0.0273, 0.1017), abs=5e-4)
    assert stats.wilson_half_width(7, 150) == pytest.approx(0.0352, abs=5e-4)


def test_wilson_rejects_empty_n() -> None:
    """Check that n = 0 is refused."""
    with pytest.raises(ValueError):
        stats.wilson_interval(0, 0)


def test_the_upper_bound_of_100_records_crosses_10_percent_at_five() -> None:
    """Check where the 95% upper bound on 100 records crosses 10 percent."""
    assert stats.wilson_interval(4, 100)[1] == pytest.approx(0.0984, abs=5e-4)
    assert stats.wilson_interval(5, 100)[1] == pytest.approx(0.1118, abs=5e-4)


def test_kish_equal_weights_gives_n() -> None:
    """Check the Kish effective n for equal and unequal weights."""
    assert stats.kish_n_eff([1.0] * 40) == pytest.approx(40.0)
    assert stats.kish_n_eff([1.0, 3.0]) == pytest.approx(16 / 10)


def test_stratified_error_equal_weights_matches_plain_count() -> None:
    """Check that equal weights give the plain error count."""
    strata = [
        {"name": "a", "n": 75, "errors": 3, "share": 0.5},
        {"name": "b", "n": 75, "errors": 4, "share": 0.5},
    ]
    result = stats.stratified_error(strata)
    assert result["rate"] == pytest.approx(7 / 150)
    assert result["n_eff"] == pytest.approx(150.0)
    bounds = (result["low"], result["upper"])
    assert bounds == pytest.approx((0.0228, 0.0932), abs=5e-4)


def mean_of(values: list[float]):
    """Return a figure function over ``values``."""

    def of(indices) -> dict[str, float]:
        return {"mean": sum(values[i] for i in indices) / len(indices)}

    return of


def test_unequal_weights_widen_the_interval() -> None:
    """Check that unequal weights widen the interval."""
    plain = stats.stratified_error(
        [
            {"name": "a", "n": 100, "errors": 5, "share": 0.5},
            {"name": "b", "n": 100, "errors": 5, "share": 0.5},
        ]
    )
    skewed = stats.stratified_error(
        [
            {"name": "a", "n": 190, "errors": 9, "share": 0.5},
            {"name": "b", "n": 10, "errors": 1, "share": 0.5},
        ]
    )
    assert skewed["n_eff"] < plain["n_eff"]
    assert skewed["half_width"] > plain["half_width"]


def test_the_record_bootstrap_is_seeded() -> None:
    """Check that one seed repeats and that the interval surrounds the value."""
    values = [number / 40 for number in range(40)]
    first = stats.record_bootstrap(40, mean_of(values), 300, seed=3)
    assert first == stats.record_bootstrap(40, mean_of(values), 300, seed=3)
    assert first != stats.record_bootstrap(40, mean_of(values), 300, seed=4)
    low, high = first["mean"]
    assert low < sum(values) / 40 < high


def test_the_record_bootstrap_draws_records_again() -> None:
    """Check that a constant gives no width and that nothing drawn is refused."""
    found = stats.record_bootstrap(10, mean_of([0.25] * 10), 50, seed=1)
    assert found["mean"] == (0.25, 0.25)
    with pytest.raises(ValueError):
        stats.record_bootstrap(0, mean_of([]), 50, seed=1)


def test_the_spread_over_seeds() -> None:
    """Check mean, standard deviation and range, and the case of one value."""
    found = stats.spread([0.4, 0.5, 0.6])
    assert found["mean"] == pytest.approx(0.5)
    assert found["sd"] == pytest.approx(0.1)
    assert (found["min"], found["max"], found["n"]) == (0.4, 0.6, 3)
    assert stats.spread([0.7])["sd"] == 0.0


def _numeric_module_constants(path: Path) -> set[str]:
    names = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        value = node.value if isinstance(node, ast.Assign | ast.AnnAssign) else None
        if isinstance(value, ast.Constant) and isinstance(value.value, int | float):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names.update(t.id for t in targets if isinstance(t, ast.Name))
    return names


def test_fixed_numbers_live_only_in_constants_py() -> None:
    """Check that numeric constants live in constants.py only.

    The file defines exactly the whitelist, and no threshold: that one comes from the
    round file.
    """
    from ml.evaluation import constants

    for path in sorted(EVALUATION_DIR.glob("*.py")):
        if path.name != "constants.py":
            found = _numeric_module_constants(path)
            assert not found, (path.name, found)
    assert _numeric_module_constants(EVALUATION_DIR / "constants.py") == set(
        constants.WHITELIST
    )
    forbidden = ("DELTA", "EPS", "P_MIN", "N_MIN", "G_MIN", "TAU", "THRESHOLD")
    assert not any(name.startswith(forbidden) for name in constants.WHITELIST)


def test_the_fixed_values_stand_unchanged() -> None:
    """Check that the constants hold the fixed values."""
    from ml.evaluation import constants

    assert constants.HELD_OUT_SIZE == 100
    assert constants.SEEDED_CHECKPOINTS == 5
