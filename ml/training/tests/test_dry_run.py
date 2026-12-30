# Enforcement: pytest runs this file in the training environment (form F-T3 in
# docs/ai-ml/L116a-training-env.md); Ruff checks it in the python-checks job of CI.
"""Tests for the fine-tune dry run (D-1 to D-9).

Synthetic rows only, and the tiny random ModernBERT of test_train.py. If the local model
copy's config or tokenizer is missing, the tests that build the model skip; a skip
there is a stop, not a pass.

Every step runs inside the test process, through ``main``, so patches and the network
recorder reach it. Sockets, connects and name lookups are recorded and refused. The
recorder is a Python audit hook, so it sees this process's Python-level calls, also
when a library catches the error. It can't see a call made inside native code.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import socket
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import torch
from safetensors.torch import load as load_tensors
from safetensors.torch import save as save_tensors

TESTS_DIR = Path(__file__).resolve().parent
TRAINING_DIR = TESTS_DIR.parent


def _load(name: str, path: Path) -> ModuleType:
    """Import a file by its path."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path.name}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


dry_run = _load("dry_run", TRAINING_DIR / "dry_run.py")
# Only its tiny model and TINY_CONFIG are used; its tests are not collected here.
shared = _load("test_train_shared", TESTS_DIR / "test_train.py")
train = dry_run.train
synthetic = train.synthetic

STEPS = ("rows", "run1", "run2", "compare")
KEY_LIKE = "A" * 40
TOKEN_VALUE = "https://example.invalid/?token=abc"


# The network recorder.

NETWORK_EVENTS = {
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
_ATTEMPTS: list[str] = []
_RECORDING: list[bool] = [False]


class NetworkBlockedError(RuntimeError):
    """Raised by any network attempt made while the recorder is on."""


def _audit(event: str, args: tuple[object, ...]) -> None:
    """Record and refuse a network attempt while the recorder is on."""
    if _RECORDING[0] and event in NETWORK_EVENTS:
        _ATTEMPTS.append(event)
        raise NetworkBlockedError(event)


sys.addaudithook(_audit)


@pytest.fixture(autouse=True)
def network_attempts() -> Iterator[list[str]]:
    """Record and refuse every network attempt of the test."""
    _ATTEMPTS.clear()
    _RECORDING[0] = True
    yield _ATTEMPTS
    _RECORDING[0] = False


@pytest.fixture(autouse=True)
def restore_torch_state() -> Iterator[None]:
    """Undo fix_seeds' global switches so other test files see torch's defaults."""
    deterministic = torch.are_deterministic_algorithms_enabled()
    threads = torch.get_num_threads()
    yield
    torch.use_deterministic_algorithms(deterministic)
    torch.set_num_threads(threads)


# The run folder and the steps.


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    """Write rows as JSON Lines, replacing the file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(synthetic.to_jsonl(rows))


def _inputs() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return 21 items and 23 weak-label rows: 18 labelled, 3 not, 2 with no item."""
    labelled = synthetic.generate(7, 18)
    items = [{"id": r["id"], "text": r["text"], "source": "syn"} for r in labelled]
    weak = [
        {
            "id": row["id"],
            "client": "syn",
            "labels": row["labels"],
            "fired": ["syn_rule_01"],
            "queue_reason": "keyword_only",
        }
        for row in labelled
    ]
    for index in range(5):
        key = f"syn-unlabelled-{index}"
        weak.append(
            {
                "id": key,
                "client": "syn",
                "labels": [],
                "fired": [],
                "queue_reason": "no_rule",
            }
        )
        if index < 3:
            items.append({"id": key, "text": f"invented {index}", "source": "syn"})
    return items, weak


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """Make a run folder with the two synthetic input files."""
    folder = tmp_path / "root"
    items, weak = _inputs()
    _write(folder / "input" / "items.jsonl", items)
    _write(folder / "input" / "weak_labels.jsonl", weak)
    return folder


@pytest.fixture
def config(tmp_path: Path) -> Path:
    """Write the tiny run's config outside the run folder."""
    path = tmp_path / "tiny.toml"
    path.write_text(shared.TINY_CONFIG, encoding="ascii")
    return path


def _file_sha(path: Path) -> str:
    """Return a file's sha256."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _step(
    root: Path, step: str, config: Path | None = None, attempt: str = "a1"
) -> int:
    """Run one step through main, with the tiny model, and return its exit code."""
    argv = [f"--root={root}", "--attempt", attempt, "--step", step]
    if step == "rows":
        source = root / "input"
        argv += ["--items-sha256", _file_sha(source / "items.jsonl")]
        argv += ["--labels-sha256", _file_sha(source / "weak_labels.jsonl")]
    if config is None:
        return dry_run.main(argv)
    return dry_run.main(argv, config_path=config, model_factory=shared.tiny_factory)


def _json(path: Path) -> dict[str, Any]:
    """Read one JSON file."""
    return json.loads(path.read_text(encoding="ascii"))


# D-1: the whole path.


def test_d1_the_four_steps_complete(root: Path, config: Path) -> None:
    """Check all steps exit 0, train at least once and write the planned files."""
    assert [_step(root, step, config) for step in STEPS] == [0, 0, 0, 0]
    attempt = root / "a1"
    header = _json(attempt / "rows" / "rows_header.json")
    assert header["scan"]["passed"] is True
    assert header["scan"]["rows_scanned"] == 44
    assert header["rows_sha256"] == _file_sha(attempt / "rows" / "rows.jsonl")
    for step in ("run1", "run2"):
        record = _json(attempt / step / "run.json")
        assert record["steps"] >= 1
        assert (record["train_rows"], record["eval_rows"]) == (5, 13)
        predictions = attempt / step / "predictions.jsonl"
        assert record["predictions_sha256"] == _file_sha(predictions)
        assert len(predictions.read_text(encoding="ascii").splitlines()) == 13
        assert (attempt / step / "checkpoint" / "config.json").is_file()
    assert _json(attempt / "compare.json")["equal"] is True


# D-2: predictions come from the reloaded checkpoint.


def test_d2_predictions_come_from_the_saved_weights(
    root: Path, config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check that changing the saved weights before the reload changes predictions."""
    assert _step(root, "rows") == 0
    assert _step(root, "run1", config) == 0
    reload_model = dry_run.reload_model

    def change_then_reload(cfg: dict[str, Any], checkpoint: Path) -> Any:
        path = checkpoint / "model.safetensors"
        tensors = load_tensors(path.read_bytes())
        heads = [name for name in tensors if name.startswith("classifier.")]
        assert heads
        for name in heads:
            tensors[name] = tensors[name] + 1.0
        path.write_bytes(save_tensors(tensors, metadata={"format": "pt"}))
        return reload_model(cfg, checkpoint)

    monkeypatch.setattr(dry_run, "reload_model", change_then_reload)
    assert _step(root, "run2", config) == 0
    assert _step(root, "compare") == 1
    # The weights hash is taken before the change, so only the predictions differ.
    assert _json(root / "a1" / "compare.json")["differ"] == ["predictions_sha256"]


# D-3: a repeat is identical, and compare can fail.


def test_d3_a_repeat_is_identical_and_a_new_seed_is_not(
    root: Path, config: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check equal hashes for one seed, and exit 1 naming the hashes for another."""
    assert [_step(root, step, config) for step in STEPS] == [0, 0, 0, 0]
    first, second = (_json(root / "a1" / s / "run.json") for s in ("run1", "run2"))
    for name in ("weights_sha256", "predictions_sha256"):
        assert first[name] == second[name]
    old = "[train]\nseed = 7\n"
    assert old in shared.TINY_CONFIG
    other = config.with_name("other.toml")
    other.write_text(
        shared.TINY_CONFIG.replace(old, "[train]\nseed = 8\n"), encoding="ascii"
    )
    assert _step(root, "rows", attempt="a2") == 0
    assert _step(root, "run1", config, "a2") == 0
    assert _step(root, "run2", other, "a2") == 0
    capsys.readouterr()
    assert _step(root, "compare", attempt="a2") == 1
    printed = capsys.readouterr().out
    assert "weights_sha256: differs" in printed
    assert "predictions_sha256: differs" in printed
    assert "rows_sha256: equal" in printed
    assert "lock_sha256: equal" in printed
    assert "versions: equal" in printed
    first, second = (_json(root / "a2" / s / "run.json") for s in ("run1", "run2"))
    assert first["weights_sha256"] != second["weights_sha256"]


@pytest.mark.parametrize("name", ["lock_sha256", "versions"])
def test_d3_another_lock_or_version_is_a_difference(
    root: Path, config: Path, name: str
) -> None:
    """Check compare exits 1 and names the lock or the versions if they differ."""
    for step in ("rows", "run1", "run2"):
        assert _step(root, step, config) == 0
    path = root / "a1" / "run2" / "run.json"
    record = _json(path)
    assert record["lock_sha256"] == _file_sha(TRAINING_DIR / "uv.lock")
    assert record["versions"]["torch"] == torch.__version__
    record[name] = "0" * 64 if name == "lock_sha256" else {"torch": "0"}
    path.write_text(json.dumps(record), encoding="ascii")
    assert _step(root, "compare") == 1
    assert _json(root / "a1" / "compare.json")["differ"] == [name]


def test_d3_compare_refuses_a_missing_hash(root: Path) -> None:
    """Check two runs that both lack a hash are refused, not called equal."""
    for step in ("run1", "run2"):
        folder = root / "a1" / step
        folder.mkdir(parents=True)
        (folder / "run.json").write_text("{}", encoding="ascii")
    assert _step(root, "compare") == 2
    assert not (root / "a1" / "compare.json").exists()


# D-4: no score, and no record in the output.


def _keys(value: Any) -> Iterator[str]:
    """Yield every key of a JSON value, at any depth."""
    if isinstance(value, dict):
        for key, part in value.items():
            yield key
            yield from _keys(part)
    elif isinstance(value, list):
        for part in value:
            yield from _keys(part)


def test_d4_no_metric_and_no_record_leaves_the_run(
    root: Path,
    config: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Check score.score is never called, and the output has no metric, id or title."""
    called: list[object] = []
    monkeypatch.setattr(train.score, "score", lambda *a, **k: called.append(a))
    assert [_step(root, step, config) for step in STEPS] == [0, 0, 0, 0]
    assert not called
    captured = capsys.readouterr()
    printed = captured.out + captured.err
    names = " ".join(
        key
        for step in ("run1", "run2")
        for key in _keys(_json(root / "a1" / step / "run.json"))
    )
    # A hash may hold the letters "f1", so hashes are taken out first.
    text = re.sub(r"[0-9a-f]{64}", "", printed + " " + names).lower()
    assert not re.search(r"precision|recall|f1", text)
    items, weak = _inputs()
    assert not any(row["id"] in printed for row in weak)
    assert not any(row["text"] in printed for row in items)


# D-5: a run needs scanned, unchanged rows.


def _no_header(folder: Path) -> None:
    (folder / "rows_header.json").unlink()


def _failed_scan(folder: Path) -> None:
    header = _json(folder / "rows_header.json")
    header["scan"]["passed"] = False
    (folder / "rows_header.json").write_text(json.dumps(header), encoding="ascii")


def _changed_rows(folder: Path) -> None:
    path = folder / "rows.jsonl"
    path.write_bytes(path.read_bytes() + b"\n")


@pytest.mark.parametrize(
    ("spoil", "message"),
    [
        (_no_header, "rows_header.json is missing"),
        (_failed_scan, "does not say that the scan passed"),
        (_changed_rows, "not the file that was scanned"),
    ],
)
def test_d5_a_run_without_a_good_scan_is_refused(
    root: Path,
    config: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    spoil: Any,
    message: str,
) -> None:
    """Check the refusal comes before any row is parsed, and nothing is written."""
    assert _step(root, "rows") == 0
    spoil(root / "a1" / "rows")
    parsed: list[object] = []
    monkeypatch.setattr(dry_run.data, "load_rows", parsed.append)
    assert _step(root, "run1", config) == 2
    assert message in capsys.readouterr().err
    assert not parsed
    assert not (root / "a1" / "run1").exists()


@pytest.mark.parametrize(
    ("put_back", "message"),
    [
        (False, "changed while it was read"),
        (True, "not the rows that were scanned"),
    ],
)
def test_d5_rows_swapped_after_the_hash_check_are_refused(
    root: Path,
    config: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    put_back: bool,
    message: str,
) -> None:
    """Check a file changed between the hash check and the parse is refused."""
    assert _step(root, "rows") == 0
    load_rows = dry_run.data.load_rows

    def swap_then_load(path: Path) -> Any:
        scanned = path.read_bytes()
        rows = load_rows(path)
        rows[0]["text"] = "not scanned"
        _write(path, rows)
        swapped = load_rows(path)
        if put_back:
            path.write_bytes(scanned)
        return swapped

    monkeypatch.setattr(dry_run.data, "load_rows", swap_then_load)
    assert _step(root, "run1", config) == 2
    assert message in capsys.readouterr().err
    assert not (root / "a1" / "run1").exists()


# D-6: the scan.

SCANNED_FIELDS = [
    ("items.jsonl", "id"),
    ("items.jsonl", "text"),
    ("items.jsonl", "source"),
    ("weak_labels.jsonl", "id"),
    ("weak_labels.jsonl", "client"),
    ("weak_labels.jsonl", "queue_reason"),
    ("weak_labels.jsonl", "labels[]"),
    ("weak_labels.jsonl", "fired[]"),
    ("weak_labels.jsonl", "extra.inner[]"),
]


@pytest.mark.parametrize("value", [KEY_LIKE, TOKEN_VALUE], ids=["key", "token"])
@pytest.mark.parametrize(("name", "field"), SCANNED_FIELDS)
def test_d6_a_key_like_value_stops_rows(
    root: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    field: str,
    value: str,
) -> None:
    """Check a hit in any field, also inside a list, writes nothing and is not shown."""
    items, weak = _inputs()
    rows = items if name == "items.jsonl" else weak
    if field == "extra.inner[]":
        rows[2]["extra"] = {"inner": ["plain", value]}
    elif field.endswith("[]"):
        key = field.removesuffix("[]")
        rows[2][key] = [*rows[2][key], value]
    else:
        rows[2][field] = value
    _write(root / "input" / name, rows)
    assert _step(root, "rows") == 2
    captured = capsys.readouterr()
    assert f"{name} field {field}: 1 hits" in captured.err
    assert value not in captured.out + captured.err
    assert not (root / "a1").exists()


def test_d6_a_key_like_field_name_stops_rows(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check a hit in a field's own name is found and not shown."""
    items, _ = _inputs()
    items[0][KEY_LIKE] = "plain"
    _write(root / "input" / "items.jsonl", items)
    assert _step(root, "rows") == 2
    captured = capsys.readouterr()
    assert "field <key>: 1 hits" in captured.err
    assert KEY_LIKE not in captured.out + captured.err


# D-7: paths.


def test_d7_a_root_inside_the_clone_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Check a root in the clone is refused for every step and nothing is made."""
    inside = TRAINING_DIR / "not-a-run-folder"
    assert not inside.exists()
    for step in STEPS:
        argv = [f"--root={inside}", "--attempt", "a1", "--step", step]
        assert dry_run.main(argv) == 2
        assert "inside the clone" in capsys.readouterr().err
    assert not inside.exists()


@pytest.mark.parametrize("linked", ["", "input", "a1", "a1/rows", "a1/run1"])
def test_d7_a_link_into_the_clone_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], linked: str
) -> None:
    """Check every step refuses a root, or a folder below it, that links in."""
    before = sorted(p.name for p in TESTS_DIR.iterdir())
    base = tmp_path / "base"
    link = base / linked
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(TESTS_DIR, target_is_directory=True)
    for step in STEPS:
        argv = [f"--root={base}", "--attempt", "a1", "--step", step]
        assert dry_run.main(argv) == 2
        assert "inside the clone" in capsys.readouterr().err
    assert sorted(p.name for p in TESTS_DIR.iterdir()) == before


def test_d7_a_link_out_of_the_root_is_refused(
    root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check a folder under the root that links elsewhere is refused."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (root / "a1").symlink_to(elsewhere, target_is_directory=True)
    assert _step(root, "rows") == 2
    assert "outside --root" in capsys.readouterr().err
    assert list(elsewhere.iterdir()) == []


@pytest.mark.parametrize("attempt", ["", "../a1", "a/b", "A1", "/tmp"])
def test_d7_an_attempt_that_is_no_plain_word_is_refused(
    root: Path, attempt: str
) -> None:
    """Check --attempt can't hold a path."""
    assert _step(root, "rows", attempt=attempt) == 2


# D-8: no network.


def test_d8_the_recorder_sees_an_attempt_that_is_caught(
    network_attempts: list[str],
) -> None:
    """Check a deliberate attempt is recorded, also when its error is swallowed."""
    _RECORDING[0] = False
    with socket.socket() as ready:
        _RECORDING[0] = True
        for attempt in (
            socket.socket,
            lambda: ready.connect(("127.0.0.1", 9)),
            lambda: socket.getaddrinfo("localhost", 9),
            lambda: socket.gethostbyname("localhost"),
        ):
            try:
                attempt()
            except NetworkBlockedError:
                pass
    assert network_attempts == [
        "socket.__new__",
        "socket.connect",
        "socket.getaddrinfo",
        "socket.gethostbyname",
    ]


def test_d8_the_four_steps_make_no_network_attempt(
    root: Path, config: Path, network_attempts: list[str]
) -> None:
    """Check no step, the reload included, tries a socket, connect or lookup."""
    for step in STEPS:
        assert _step(root, step, config) == 0
        assert network_attempts == [], f"{step} tried the network"


# D-9: the rows step.


def test_d9_the_counts_and_the_kept_rows(root: Path) -> None:
    """Check unlabelled rows are dropped and label rows with no item are counted."""
    assert _step(root, "rows") == 0
    folder = root / "a1" / "rows"
    assert _json(folder / "rows_header.json")["counts"] == {
        "items": 21,
        "weak_labels": 23,
        "joined": 21,
        "labels_without_item": 2,
        "items_without_label_row": 0,
        "dropped_no_label": 3,
        "kept": 18,
    }
    assert dry_run.data.load_rows(folder / "rows.jsonl") == synthetic.generate(7, 18)


def test_d9_an_existing_output_is_refused(root: Path, config: Path) -> None:
    """Check every step refuses to run twice and leaves its first output alone."""
    attempt = root / "a1"
    outputs = {
        "rows": attempt / "rows" / "rows_header.json",
        "run1": attempt / "run1" / "run.json",
        "run2": attempt / "run2" / "run.json",
        "compare": attempt / "compare.json",
    }
    for step in STEPS:
        assert _step(root, step, config) == 0
        before = outputs[step].read_bytes()
        assert _step(root, step, config) == 2
        assert outputs[step].read_bytes() == before


@pytest.mark.parametrize("option", ["--items-sha256", "--labels-sha256"])
@pytest.mark.parametrize("value", ["0" * 64, "aea1a6cb", None])
def test_d9_a_wrong_input_hash_is_refused(
    root: Path, option: str, value: str | None
) -> None:
    """Check a wrong, short or missing input hash writes nothing."""
    source = root / "input"
    hashes = {
        "--items-sha256": _file_sha(source / "items.jsonl"),
        "--labels-sha256": _file_sha(source / "weak_labels.jsonl"),
    }
    argv = [f"--root={root}", "--attempt", "a1", "--step", "rows"]
    for name, good in hashes.items():
        given = value if name == option else good
        if given is not None:
            argv += [name, given]
    assert dry_run.main(argv) == 2
    assert not (root / "a1").exists()
