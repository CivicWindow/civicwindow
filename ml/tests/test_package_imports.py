"""Tests that the labelling, corpus and manifest modules load as packages.

Each module is imported by its package name, as the tests that use it import it.
Each one still runs as a script from its file. No test connects a socket.
"""

from __future__ import annotations

import ast
import importlib
import subprocess
import sys
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
ML_DIR = TESTS_DIR.parent
MANIFESTS_DIR = ML_DIR / "manifests"
MODULES = {
    "ml.labelling.filter_items": ML_DIR / "labelling" / "filter_items.py",
    "ml.labelling.join_items": ML_DIR / "labelling" / "join_items.py",
    "ml.labelling.weak_labels": ML_DIR / "labelling" / "weak_labels.py",
    "ml.labelling.build_rows": ML_DIR / "labelling" / "build_rows.py",
    "ml.labelling.check_labels": ML_DIR / "labelling" / "check_labels.py",
    "ml.corpus.select_sample": ML_DIR / "corpus" / "select_sample.py",
    "ml.corpus.build_corpus": ML_DIR / "corpus" / "build_corpus.py",
    "ml.manifests.check_model_manifest": MANIFESTS_DIR / "check_model_manifest.py",
}
# This script takes file names only, so it has no --help to run.
NO_HELP = {"ml.manifests.check_model_manifest"}
# The modules that write through the shared helper in ml/labelling/_atomic_write.py.
WRITERS = (
    "ml.labelling.filter_items",
    "ml.labelling.join_items",
    "ml.labelling.weak_labels",
    "ml.corpus.select_sample",
    "ml.corpus.build_corpus",
)
PACKAGES = {
    "ml": ML_DIR / "__init__.py",
    "ml.labelling": ML_DIR / "labelling" / "__init__.py",
    "ml.corpus": ML_DIR / "corpus" / "__init__.py",
    "ml.manifests": MANIFESTS_DIR / "__init__.py",
    "ml.sources": ML_DIR / "sources" / "__init__.py",
}
# The starts of the made-up names these modules had when loaded by path.
OLD_NAME_PREFIXES = (
    "civicwindow_ml_labelling_",
    "civicwindow_ml_corpus_",
    "civicwindow_ml_check_model_manifest",
)


@pytest.mark.parametrize("name", sorted(MODULES))
def test_each_module_imports_by_its_package_name(name):
    """Check that the module imports by name, from its file in the ml tree."""
    module = importlib.import_module(name)
    assert Path(module.__file__).resolve() == MODULES[name].resolve()
    assert callable(module.main)


@pytest.mark.parametrize("name", sorted(PACKAGES))
def test_each_package_is_a_regular_package(name):
    """Check that the package loads from its __init__.py, not as a namespace."""
    package = importlib.import_module(name)
    assert package.__file__ is not None
    assert Path(package.__file__).resolve() == PACKAGES[name].resolve()


def loads_by_path(source):
    """Return True if `source` calls spec_from_file_location, by attribute or name."""
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "spec_from_file_location":
            return True
        if isinstance(func, ast.Name) and func.id == "spec_from_file_location":
            return True
    return False


def test_no_test_of_these_modules_loads_by_path():
    """Check that no test of these modules loads a module from its file path."""
    assert loads_by_path("importlib.util.spec_from_file_location('m', 'm.py')")
    assert loads_by_path("spec_from_file_location('m', 'm.py')")
    # These two test files match no stem in MODULES, so their stems are added.
    added = {"model_manifest", "sources_legistar"}
    stems = {path.stem for path in MODULES.values()} | added
    tests = [
        path
        for path in sorted(TESTS_DIR.glob("test_*.py"))
        if any(path.stem.startswith(f"test_{stem}") for stem in stems)
    ]
    moved = {
        "test_build_corpus.py",
        "test_build_rows.py",
        "test_check_labels.py",
        "test_filter_items.py",
        "test_join_items.py",
        "test_join_items_encoding.py",
        "test_join_items_same_bytes.py",
        "test_join_items_write.py",
        "test_model_manifest.py",
        "test_sources_legistar.py",
        "test_weak_labels.py",
        "test_weak_labels_encoding.py",
        "test_weak_labels_same_bytes.py",
        "test_weak_labels_write.py",
    }
    assert moved <= {path.name for path in tests}
    assert [p.name for p in tests if loads_by_path(p.read_text("utf-8"))] == []


def test_one_module_object_per_module():
    """Check that each module is held under its package name, none under an old one."""
    for name in MODULES:
        importlib.import_module(name)
    assert set(MODULES) <= set(sys.modules)
    assert [name for name in sys.modules if name.startswith(OLD_NAME_PREFIXES)] == []


def test_the_writers_share_one_atomic_write():
    """Check that the five modules that write hold one copy of the write helper."""
    path = ML_DIR / "labelling" / "_atomic_write.py"
    helper = importlib.import_module("ml.labelling._atomic_write")
    assert Path(helper.__file__).resolve() == path.resolve()
    for name in WRITERS:
        assert importlib.import_module(name).atomic_write is helper


@pytest.mark.parametrize("name", sorted(set(MODULES) - NO_HELP))
def test_each_module_still_runs_as_a_script(name, tmp_path):
    """Check that ``python <file> --help`` exits 0, run from outside the tree."""
    result = subprocess.run(
        [sys.executable, str(MODULES[name]), "--help"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout.startswith("usage:")


def test_the_tests_folder_is_not_a_package():
    """Check that ml/tests has no __init__.py, so pytest names test files as now."""
    assert not (TESTS_DIR / "__init__.py").exists()
    assert (ML_DIR / "__init__.py").is_file()
