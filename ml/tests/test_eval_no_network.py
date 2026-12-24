"""What the core may import and run.

An AST scan of the harness modules, the .py files directly under ml/evaluation but
run_relevance.py: the standard library, ``ml.evaluation``, ``ml.training.score`` and
``ml.training.data`` only, no network module, and no tool but nvidia-smi. The scan does
not follow what ``ml.training.data`` loads by path.
"""

import ast
import sys
from pathlib import Path

import pytest

EVALUATION_DIR = Path(__file__).resolve().parents[1] / "evaluation"
# run_relevance.py starts the matcher's steps and is no module of this harness
CORE_FILES = sorted(
    p for p in EVALUATION_DIR.glob("*.py") if p.name != "run_relevance.py"
)
NETWORK_MODULES = {
    "socket",
    "urllib",
    "http",
    "ftplib",
    "smtplib",
    "ssl",
    "requests",
    "httpx",
    "aiohttp",
}


def imported_names(path: Path) -> set[str]:
    """Return the full dotted names that the file at ``path`` imports."""
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            names.update(f"{module}.{alias.name}" for alias in node.names)
    return names


def imported_roots(path: Path) -> set[str]:
    """Return the top-level names that the file at ``path`` imports."""
    return {name.split(".")[0] for name in imported_names(path)}


def outside_the_core(names: set[str]) -> set[str]:
    """Return the imports from ``ml`` that the core may not have."""
    refused = set()
    for name in names:
        allowed = (
            name == "ml.evaluation"
            or name.startswith("ml.evaluation.")
            or name in ("ml.training.data", "ml.training.score")
            or name.startswith(("ml.training.data.", "ml.training.score."))
        )
        if name.split(".")[0] == "ml" and not allowed:
            refused.add(name)
    return refused


def test_the_core_files_were_found() -> None:
    """Check that the scan finds the core modules."""
    names = {p.name for p in CORE_FILES}
    wanted = {"harness.py", "checks.py", "inputs.py", "lanes.py", "stoprules.py"}
    assert wanted <= names


@pytest.mark.parametrize("path", CORE_FILES, ids=lambda p: p.name)
def test_the_core_imports_only_the_standard_library_and_ml(path: Path) -> None:
    """Check that a core module imports nothing else."""
    assert imported_roots(path) <= set(sys.stdlib_module_names) | {"ml"}


@pytest.mark.parametrize("path", CORE_FILES, ids=lambda p: p.name)
def test_the_core_imports_no_other_part_of_ml(path: Path) -> None:
    """Check that of ml only evaluation, training.score and training.data come in."""
    assert outside_the_core(imported_names(path)) == set()
    assert "importlib" not in imported_roots(path)


def test_the_scan_sees_another_part_of_ml(tmp_path) -> None:
    """Check the scan itself on a made-up module."""
    path = tmp_path / "made_up.py"
    path.write_text(
        "from ml.training import score, train\nimport ml.labelling.build_rows\n",
        encoding="utf-8",
    )
    assert outside_the_core(imported_names(path)) == {
        "ml.training.train",
        "ml.labelling.build_rows",
    }


@pytest.mark.parametrize("path", CORE_FILES, ids=lambda p: p.name)
def test_no_network_module_is_imported(path: Path) -> None:
    """Check that a core module imports no network module."""
    assert not imported_roots(path) & NETWORK_MODULES


@pytest.mark.parametrize("path", CORE_FILES, ids=lambda p: p.name)
def test_subprocess_appears_only_in_stoprules(path: Path) -> None:
    """Check that ``subprocess`` is imported by stoprules.py and no other module."""
    uses = "subprocess" in imported_roots(path)
    assert uses == (path.name == "stoprules.py")


def test_stoprules_runs_only_nvidia_smi() -> None:
    """Check that stoprules.py names nvidia-smi and no other listed tool."""
    tree = ast.parse((EVALUATION_DIR / "stoprules.py").read_text(encoding="utf-8"))
    lists = [
        [elt.value for elt in node.elts if isinstance(elt, ast.Constant)]
        for node in ast.walk(tree)
        if isinstance(node, ast.List)
    ]
    commands = [items[0] for items in lists if items and isinstance(items[0], str)]
    assert "nvidia-smi" in commands
    forbidden = {"git", "uv", "pip", "curl", "wget", "powershell", "cmd", "wsl"}
    assert not set(commands) & forbidden


@pytest.mark.parametrize("path", CORE_FILES, ids=lambda p: p.name)
def test_no_call_names_a_download_lock_or_push_tool(path: Path) -> None:
    """Check that no core module names a download, lock or push command."""
    source = path.read_text(encoding="utf-8")
    words = (
        "urlopen",
        "urlretrieve",
        "git push",
        "uv lock",
        "uv sync",
        "pip install",
    )
    for word in words:
        assert word not in source, (path.name, word)
