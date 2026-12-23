"""Tests for G-4's scoring and output folder in conversion/convert_models.py (T-018).

They need numpy, not torch, for the scoring tests, which skip without it. They
test the scoring functions with made-up vectors and counts, and the "--out"
folder rules with plain strings and a temporary folder. The wiring tests run
main() with both model conversions stubbed, so the "--out" folder is followed
from the command line to each model; the conversion itself is G-4's run.
"""

import importlib.util
import warnings
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "conversion" / "convert_models.py"


@pytest.fixture(scope="module")
def convert_models():
    """Load convert_models.py from its path, as test_gelu_t1.py does."""
    spec = importlib.util.spec_from_file_location("convert_models_g4", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def numpy():
    """Return numpy, or skip when it is not installed."""
    return pytest.importorskip("numpy")


@pytest.fixture
def wired(convert_models, monkeypatch, tmp_path):
    """Stub the models, the source check and the side effects of main().

    Each stub records (name, out) and appends one scored row, whose ok the test
    sets. ml/ is tmp_path for the test, so every folder the run makes is in it.
    """
    calls = []
    rows = {"ok": True}

    def stub(name):
        """Return a stand-in for one model's conversion."""

        def convert(results, out):
            """Record the call and append one scored row."""
            calls.append((name, out))
            results.append((f"{name} row", rows["ok"]))

        return convert

    monkeypatch.setattr(convert_models, "ML_DIR", tmp_path)
    monkeypatch.setattr(convert_models, "CONVERTED_DIR", tmp_path / "converted")
    monkeypatch.setattr(convert_models, "source_folder", lambda _name: tmp_path)
    monkeypatch.setattr(convert_models, "convert_modernbert", stub("ModernBERT"))
    monkeypatch.setattr(convert_models, "convert_gemma", stub("Gemma"))
    monkeypatch.setattr(convert_models, "print_cost", lambda *_args: None)
    monkeypatch.setattr(convert_models, "set_offline", lambda: None)
    monkeypatch.setattr(warnings, "showwarning", warnings.showwarning)
    return SimpleNamespace(calls=calls, rows=rows, root=tmp_path)


def gemma_counts(module, forwards):
    """Return counts equal to a whole number of Gemma forwards."""
    repeat = module.GEMMA_REPEAT_CALLS
    eager = module.GEMMA_EAGER_CALLS
    return SimpleNamespace(
        repeat_total=forwards * repeat[0],
        repeat_cat=forwards * repeat[1],
        eager_total=forwards * eager[0],
        eager_wide=forwards * eager[1],
        softcaps=[],
    )


def test_equal_vectors_pass(convert_models, numpy):
    """Two equal vectors pass and are recorded as passed."""
    vector = numpy.arange(1.0, 9.0, dtype=numpy.float32)
    results = []
    assert convert_models.scored_line(results, "same", vector, vector.copy())
    assert results == [("same", True)]


def test_scale_alone_passes(convert_models, numpy):
    """The bounds apply to vectors scaled to length 1, as for ModernBERT's state."""
    vector = numpy.arange(1.0, 9.0, dtype=numpy.float64)
    results = []
    assert convert_models.scored_line(results, "scaled", 3.0 * vector, vector)


def test_one_value_past_the_max_abs_bound_fails(convert_models, numpy):
    """One value off by 1% fails on max-abs (about 3.6e-4) though cosine passes."""
    vector = numpy.ones(768, dtype=numpy.float64)
    changed = vector.copy()
    changed[0] += 0.01
    results = []
    assert not convert_models.scored_line(results, "changed", changed, vector)
    assert results == [("changed", False)]


def test_counts_pass_for_the_export_and_every_sample(convert_models):
    """One export forward and one forward per sample, or more, pass."""
    samples = len(convert_models.SAMPLE_SENTENCES)
    for forwards in (samples + 1, samples + 3):
        counts = gemma_counts(convert_models, forwards)
        assert convert_models.gemma_counts_ok(counts, samples) == (True, forwards)


def test_counts_fail_when_the_fix_did_not_run(convert_models):
    """No forwards, no export forward, or uneven counts all fail."""
    samples = len(convert_models.SAMPLE_SENTENCES)
    for forwards in (0, samples):
        counts = gemma_counts(convert_models, forwards)
        assert not convert_models.gemma_counts_ok(counts, samples)[0]
    uneven = gemma_counts(convert_models, samples + 1)
    uneven.repeat_cat -= 1
    assert not convert_models.gemma_counts_ok(uneven, samples)[0]


def test_result_line_is_last_and_sets_the_exit_code(convert_models):
    """All passed gives 0; any failure or no scored row gives 1."""
    code, lines = convert_models.g4_result([("a", True), ("b", True)])
    assert code == 0
    assert lines == ["G-4 result: 2 PASS, 0 FAIL (of 2 scored)"]
    code, lines = convert_models.g4_result([("a", True), ("b", False)])
    assert code == 1
    assert lines == ["FAILED: b", "G-4 result: 1 PASS, 1 FAIL (of 2 scored)"]
    assert convert_models.g4_result([])[0] == 1


def test_out_default_is_the_old_converted_folder(convert_models):
    """The default "--out" name gives the folder the script always used."""
    default = convert_models.CONVERTED_DIR
    assert convert_models.output_folder(default.name) == default


def test_out_plain_name_is_a_sibling_of_converted(convert_models):
    """A plain name gives checkpoints/L110/<name>, beside "converted"."""
    folder = convert_models.output_folder("converted_t018")
    assert folder.parent == convert_models.CONVERTED_DIR.parent
    assert folder.name == "converted_t018"


@pytest.mark.parametrize(
    "name",
    ["../x", "..", ".", "a/b", "a\\b", "/abs", "C:/x", "C:\\x", "", "x y", "-x"],
)
def test_out_refuses_anything_but_one_plain_segment(convert_models, name):
    """Parent steps, separators, absolute paths and odd names are refused."""
    with pytest.raises(ValueError, match="plain folder name"):
        convert_models.output_folder(name)


def test_a_folder_with_a_file_is_not_fresh(convert_models, monkeypatch, tmp_path):
    """The freshness check takes the folder it is given and refuses a used one.

    ml/ is tmp_path here, so the message's relative_name() can name the folder.
    """
    monkeypatch.setattr(convert_models, "ML_DIR", tmp_path)
    folder = tmp_path / "out"
    convert_models.check_output_folder_is_fresh(folder)
    folder.mkdir()
    convert_models.check_output_folder_is_fresh(folder)
    (folder / "model.onnx").write_bytes(b"x")
    with pytest.raises(FileExistsError, match="out is not empty"):
        convert_models.check_output_folder_is_fresh(folder)


@pytest.mark.parametrize(
    ("arguments", "name"),
    [([], "converted"), (["--out", "converted_t018"], "converted_t018")],
)
def test_main_passes_the_out_folder_to_both_models(
    wired, convert_models, arguments, name
):
    """The full run gives both models (results, folder) and exits 0 when all pass."""
    assert convert_models.main(arguments) == 0
    folder = wired.root / name
    assert wired.calls == [("ModernBERT", folder), ("Gemma", folder)]


def test_main_exits_1_when_a_scored_row_fails(wired, convert_models):
    """One failed row gives exit code 1, after both models have run."""
    wired.rows["ok"] = False
    assert convert_models.main([]) == 1
    assert len(wired.calls) == 2


def test_main_refuses_a_bad_out_before_any_conversion(wired, convert_models):
    """An "--out" that is not a plain name ends the run with 1 and makes nothing."""
    assert convert_models.main(["--out", "../x"]) == 1
    assert wired.calls == []
    assert list(wired.root.iterdir()) == []
