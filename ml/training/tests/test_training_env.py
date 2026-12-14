# Enforcement: pytest runs this file in the training environment (form F-T3 in
# docs/ai-ml/L116a-training-env.md); Ruff checks it in the python-checks job of CI.
"""Tests for the L116a training environment (T-024, W3-15).

The AC numbers are T-024's. AC-2, AC-3, AC-4 and AC-9 are unit tests; AC-5 is the
integration test that imports torch and transformers offline. AC-1, AC-6, AC-7, AC-8,
AC-10 and AC-11 are checked by the Phase W run and its report, not here.

Every test runs with the network blocked (AC-4).
"""

from __future__ import annotations

import importlib.util
import os
import socket
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

TESTS_DIR = Path(__file__).resolve().parent
TRAINING_DIR = TESTS_DIR.parent
# ml/, the base of config_dryrun.toml's relative paths (AC-5, N-2).
ML_DIR = Path(__file__).resolve().parents[2]
CONFIG_PATH = TRAINING_DIR / "config_dryrun.toml"


def _load_synthetic() -> ModuleType:
    """Import ml/training/synthetic.py by its path."""
    spec = importlib.util.spec_from_file_location(
        "synthetic", TRAINING_DIR / "synthetic.py"
    )
    if spec is None or spec.loader is None:
        raise ImportError("cannot load ml/training/synthetic.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


synthetic = _load_synthetic()


def _load_config(path: Path) -> dict[str, object]:
    """Read a TOML file; this is the config loader that AC-3 watches."""
    with open(path, "rb") as file:
        return tomllib.load(file)


# AC-4: no network.


class NetworkBlockedError(RuntimeError):
    """Raised by any network call made while a test runs."""


def _blocked(*args: object, **kwargs: object) -> None:
    """Refuse a network call."""
    raise NetworkBlockedError("network access is blocked in these tests")


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Block socket connects and name lookups for every test."""
    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
    monkeypatch.setattr(socket, "getaddrinfo", _blocked)


def test_ac4_the_network_block_raises() -> None:
    """Check that a socket connect under the block raises (TC-24e)."""
    with socket.socket() as sock:
        with pytest.raises(NetworkBlockedError):
            sock.connect(("127.0.0.1", 9))
    with pytest.raises(NetworkBlockedError):
        socket.create_connection(("127.0.0.1", 9))


# AC-2: determinism.


def test_ac2_same_seed_gives_identical_bytes() -> None:
    """Check that the same seed and size give byte-identical output."""
    first = synthetic.to_jsonl(synthetic.generate(1116, 90))
    second = synthetic.to_jsonl(synthetic.generate(1116, 90))
    assert first == second
    first_sha = synthetic.digest(synthetic.generate(1116, 90))
    second_sha = synthetic.digest(synthetic.generate(1116, 90))
    assert first_sha == second_sha


def test_ac2_a_different_seed_gives_different_output() -> None:
    """Check that another seed changes the output."""
    base_sha = synthetic.digest(synthetic.generate(1116, 90))
    other_sha = synthetic.digest(synthetic.generate(1117, 90))
    assert base_sha != other_sha


def test_ac2_the_config_pins_the_seed() -> None:
    """Check that the dry-run config pins the data and train seeds as ints."""
    config = _load_config(CONFIG_PATH)
    for table in ("data", "train"):
        seed = config[table]["seed"]
        assert isinstance(seed, int) and not isinstance(seed, bool)
    assert config["data"]["seed"] == 1116


def test_ac2_written_file_hash_equals_the_digest(tmp_path: Path) -> None:
    """Check that the written file's sha256 equals the in-memory digest."""
    rows = synthetic.generate(1116, 90)
    written = synthetic.write_jsonl(rows, tmp_path / "set.jsonl")
    assert written == synthetic.digest(rows)


# AC-3: no records. An audit hook records every path opened while it is on.

_OPENED: list[str] = []
_RECORDING: list[bool] = [False]


def _audit(event: str, args: tuple[object, ...]) -> None:
    """Record the path of each open event while recording is on."""
    if event != "open" or not _RECORDING[0] or not args:
        return
    path = args[0]
    if isinstance(path, (str, bytes, os.PathLike)):
        _OPENED.append(os.fsdecode(path))


sys.addaudithook(_audit)


def _record_opens(action: Callable[[], object]) -> list[Path]:
    """Run ``action`` with recording on and return the resolved opened paths."""
    _OPENED.clear()
    _RECORDING[0] = True
    try:
        action()
    finally:
        _RECORDING[0] = False
    return [Path(path).resolve() for path in _OPENED]


def _assert_inside(paths: list[Path], roots: list[Path]) -> None:
    """Assert that every path resolves under one of the roots."""
    outside = [path for path in paths if not any(path.is_relative_to(r) for r in roots)]
    assert not outside, f"opened outside {roots}: {outside}"


def test_ac3_generator_and_config_open_only_allowed_paths(tmp_path: Path) -> None:
    """Check that the generator and config loader open nothing outside the roots."""

    def run() -> None:
        """Load the config, generate the set and write it to tmp_path."""
        _load_config(CONFIG_PATH)
        rows = synthetic.generate(1116, 90)
        synthetic.write_jsonl(rows, tmp_path / "set.jsonl")

    opened = _record_opens(run)
    assert opened, "the hook recorded no open; it may be a no-op"
    _assert_inside(opened, [TRAINING_DIR, tmp_path.resolve()])


def test_ac3_an_open_outside_the_roots_trips_the_check(tmp_path: Path) -> None:
    """Check that opening ml/pyproject.toml trips the assertion (TC-24f)."""
    opened = _record_opens(lambda: _load_config(ML_DIR / "pyproject.toml"))
    with pytest.raises(AssertionError):
        _assert_inside(opened, [TRAINING_DIR, tmp_path.resolve()])


# AC-9: the lock is separate from L110's.


def _is_same_file(first: Path, second: Path) -> bool:
    """Return True if both paths name one file."""
    if first.resolve() == second.resolve():
        return True
    return first.exists() and second.exists() and os.path.samefile(first, second)


def _source_entries(sources: dict[str, object]) -> list[dict[str, object]]:
    """Flatten tool.uv.sources values, each a table or a list of tables."""
    entries: list[dict[str, object]] = []
    for value in sources.values():
        items = value if isinstance(value, list) else [value]
        entries.extend(item for item in items if isinstance(item, dict))
    return entries


def separation_problems(training_dir: Path, ml_dir: Path) -> list[str]:
    """Return every way the training project is not separate from ml/ (AC-9)."""
    problems: list[str] = []
    lock = training_dir / "uv.lock"
    project = training_dir / "pyproject.toml"
    if not lock.exists():
        problems.append("(a) the training uv.lock does not exist")
    if _is_same_file(lock, ml_dir / "uv.lock"):
        problems.append("(b) the training uv.lock is ml/uv.lock")
    if _is_same_file(project, ml_dir / "pyproject.toml"):
        problems.append("(c) the training pyproject.toml is ml/pyproject.toml")
    for path in (project, ml_dir / "pyproject.toml"):
        if path.exists():
            data = _load_config(path)
            if "workspace" in data.get("tool", {}).get("uv", {}):
                problems.append(f"(d) {path} has a tool.uv.workspace table")
    if project.exists():
        uv = _load_config(project).get("tool", {}).get("uv", {})
        above = [ml_dir.resolve(), *ml_dir.resolve().parents]
        for entry in _source_entries(uv.get("sources", {})):
            if entry.get("workspace") is True:
                problems.append("(e) a tool.uv.sources entry has workspace = true")
            if "path" in entry:
                target = (training_dir / str(entry["path"])).resolve()
                if target in above:
                    problems.append(f"(e) a sources path reaches {target}")
    return problems


def test_lock_is_separate_from_l110() -> None:
    """Check AC-9 (a) to (e) on the real training project and ml/."""
    assert separation_problems(TRAINING_DIR, ML_DIR) == []


def _make_pair(root: Path) -> tuple[Path, Path]:
    """Write a separate ml/ and ml/training/ pair under ``root``."""
    ml_dir = root / "ml"
    training_dir = ml_dir / "training"
    training_dir.mkdir(parents=True)
    (ml_dir / "pyproject.toml").write_text('[project]\nname = "ml"\n')
    (ml_dir / "uv.lock").write_text("version = 1\n")
    (training_dir / "pyproject.toml").write_text('[project]\nname = "training"\n')
    (training_dir / "uv.lock").write_text("version = 1\n")
    return training_dir, ml_dir


def test_ac9_a_separate_pair_passes(tmp_path: Path) -> None:
    """Check that a separate tmp pair gives no problem (the helper's baseline)."""
    training_dir, ml_dir = _make_pair(tmp_path)
    assert separation_problems(training_dir, ml_dir) == []


def test_ac9_a_shared_lock_fails(tmp_path: Path) -> None:
    """Check that a training lock linked to ml/uv.lock fails (TC-24c)."""
    training_dir, ml_dir = _make_pair(tmp_path)
    (training_dir / "uv.lock").unlink()
    os.link(ml_dir / "uv.lock", training_dir / "uv.lock")
    problems = separation_problems(training_dir, ml_dir)
    assert any(problem.startswith("(b)") for problem in problems)


@pytest.mark.parametrize("owner", ["training", "ml"])
def test_ac9_a_workspace_table_fails(tmp_path: Path, owner: str) -> None:
    """Check that a tool.uv.workspace table in either pyproject fails (TC-24d)."""
    training_dir, ml_dir = _make_pair(tmp_path)
    target = training_dir if owner == "training" else ml_dir
    with open(target / "pyproject.toml", "a") as file:
        file.write('\n[tool.uv.workspace]\nmembers = ["training"]\n')
    problems = separation_problems(training_dir, ml_dir)
    assert any(problem.startswith("(d)") for problem in problems)


@pytest.mark.parametrize(
    "source",
    ["{ workspace = true }", '{ path = ".." }', '{ path = "../.." }'],
)
def test_ac9_a_source_that_joins_ml_fails(tmp_path: Path, source: str) -> None:
    """Check that a workspace or ml/-or-above path source fails (AC-9 (e))."""
    training_dir, ml_dir = _make_pair(tmp_path)
    with open(training_dir / "pyproject.toml", "a") as file:
        file.write(f"\n[tool.uv.sources]\nshared = {source}\n")
    problems = separation_problems(training_dir, ml_dir)
    assert any(problem.startswith("(e)") for problem in problems)


# AC-5: the environment imports (integration; offline, under form F-T3).


def test_ac5_torch_and_the_model_config_load_offline() -> None:
    """Check CPU torch, and that the config's model class loads its config only."""
    import torch
    import transformers

    assert torch.version.cuda is None, "torch is not the CPU build"
    model = _load_config(CONFIG_PATH)["model"]
    source = ML_DIR / str(model["source"])
    if not (source / "config.json").is_file():
        pytest.fail(f"the L110 source copy is missing: {source}")
    model_class = getattr(transformers, str(model["class"]))
    config = model_class.config_class.from_pretrained(source, local_files_only=True)
    assert config.model_type == "modernbert"
