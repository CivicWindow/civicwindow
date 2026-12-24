# Enforcement: pytest runs this file in the training environment (form F-T3 in
# docs/ai-ml/L116a-training-env.md); Ruff checks it in the python-checks job of CI.
"""Tests for the scored first fine-tune.

The test ids are those of docs/ai-ml/L116-scored-finetune.md: T-1 to T-8b, T-10
and T-11 are here; T-9 is the real fine-tune run, not a test. T-8 builds a tiny
ModernBERT with random weights from the local copy's config.json and loads that
copy's own tokenizer, so it reads no weights. If the copy or a file it needs is
missing, the tests that use it skip and name the file; a skip there means the local
copy is missing, not a pass.

Every test runs with the network blocked, as in test_training_env.py.
"""

from __future__ import annotations

import importlib.util
import json
import os
import random
import socket
import sys
import tomllib
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import torch
import transformers

TESTS_DIR = Path(__file__).resolve().parent
TRAINING_DIR = TESTS_DIR.parent
SHIPPED_CONFIG = TRAINING_DIR / "config_ft1.toml"


def _load_train() -> ModuleType:
    """Import ml/training/train.py by its path (as test_training_env.py does)."""
    spec = importlib.util.spec_from_file_location("train", TRAINING_DIR / "train.py")
    if spec is None or spec.loader is None:
        raise ImportError("cannot load ml/training/train.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


train = _load_train()
# train.py loads these by path; the tests use the same module objects.
data = train.data
score = train.score
synthetic = train.synthetic
LABELS = data.LABEL_IDS


# The network block, one per test file (as in test_training_env.py).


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


@pytest.fixture(autouse=True)
def restore_torch_state() -> Iterator[None]:
    """Undo fix_seeds' global switches so other test files see torch's defaults."""
    deterministic = torch.are_deterministic_algorithms_enabled()
    threads = torch.get_num_threads()
    yield
    torch.use_deterministic_algorithms(deterministic)
    torch.set_num_threads(threads)


# The tiny model (T-8): the local config and tokenizer; shrunk, random weights.

TINY_CONFIG = """\
[model]
id = "ModernBERT-base"
source = "checkpoints/L110/source/ModernBERT-base"
class = "ModernBertForSequenceClassification"
num_labels = 13

[data]
generator = "training/synthetic.py"
seed = 7
size = 26
eval_size = 13

[train]
seed = 7
epochs = 1
batch_size = 13
lr = 1.0e-3
max_length = 16
threads = 1
device = "cpu"
fp16 = false

[score]
threshold = 0.5
"""

# The local files T-8 reads and hashes: the config and the three tokenizer files
# needed for T-8, never the weights.
TOKENIZER_FILES = (
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
)
SOURCE_FILES = ("config.json", *TOKENIZER_FILES)


def _source(config: dict[str, Any]) -> Path:
    """Return the local copy, or skip and name each needed file that is missing."""
    source = train.model_source(config)
    missing = [name for name in SOURCE_FILES if not (source / name).is_file()]
    if missing:
        pytest.skip(
            "Local source copy not in reach (a stop, not a pass): "
            f"{source} lacks {', '.join(missing)}"
        )
    return source


def tiny_factory(
    config: dict[str, Any],
) -> tuple[torch.nn.Module, Callable[..., dict[str, torch.Tensor]], Any, dict]:
    """Build a 2-layer ModernBERT from the local config.json and the local tokenizer.

    The weights are random; no weights file is read or hashed. The tokenizer
    is the one train.local_model loads, wrapped the same way, so T-8 covers its
    local load, padding, truncation and the inputs the model accepts.

    NOT VERIFIED against the locked transformers 5.27.1 (its source was not read):
    that from_pretrained takes these overrides as keywords, and the
    attn_implementation and reference_compile keywords. T-8 proves them when it
    runs.
    """
    source = _source(config)
    tokenizer = transformers.AutoTokenizer.from_pretrained(
        source, local_files_only=True
    )
    model_config = transformers.ModernBertConfig.from_pretrained(
        source,
        local_files_only=True,
        num_hidden_layers=2,
        hidden_size=32,
        intermediate_size=64,
        num_attention_heads=2,
        num_labels=len(LABELS),
        problem_type="multi_label_classification",
        id2label=dict(enumerate(LABELS)),
        label2id={label: i for i, label in enumerate(LABELS)},
        attn_implementation="eager",
        reference_compile=False,
    )
    # layer_types still holds one entry per source layer (22): the keyword above
    # sets num_hidden_layers after it is built. Keep the first two, or save_pretrained
    # refuses the config.
    layers = model_config.num_hidden_layers
    model_config.layer_types = model_config.layer_types[:layers]
    model = transformers.ModernBertForSequenceClassification(model_config)
    assert len(tokenizer) <= model_config.vocab_size

    def tokenize(texts: list[str], max_length: int) -> dict[str, torch.Tensor]:
        """Tokenize as train.local_model does: padded and cut to ``max_length``."""
        return tokenizer(
            texts,
            padding="max_length",
            truncation=True,
            max_length=max_length,
            return_tensors="pt",
        )

    identity = {
        "id": f"{config['model']['id']} (tiny, random init)",
        "source_files": train.file_hashes(source, list(SOURCE_FILES)),
        "weights_loaded": False,
    }
    return model, tokenize, tokenizer, identity


@pytest.fixture
def tiny_config(tmp_path: Path) -> Path:
    """Write the tiny run's config to tmp_path."""
    path = tmp_path / "tiny.toml"
    path.write_text(TINY_CONFIG, encoding="ascii")
    return path


def _tiny_run(
    config: Path,
    out: Path,
    data_path: Path | None = None,
    train_seed: int | None = None,
) -> dict:
    """Run train.run with the tiny model and return score.json."""
    score_path = train.run(
        config, out, data_path, model_factory=tiny_factory, train_seed=train_seed
    )
    return json.loads(score_path.read_text(encoding="ascii"))


# T-1: the entry point refuses bad arguments.


def test_t1_main_requires_config_and_out(capsys: pytest.CaptureFixture[str]) -> None:
    """Check that a missing --config or --out exits non-zero."""
    for argv in ([], ["--config", "x.toml"], ["--out", "x"]):
        with pytest.raises(SystemExit) as stop:
            train.main(argv)
        assert stop.value.code != 0
    capsys.readouterr()


def test_t1_an_existing_out_is_refused(tiny_config: Path, tmp_path: Path) -> None:
    """Check that an existing --out dir is refused and left empty."""
    out = tmp_path / "run"
    out.mkdir()
    assert train.main(["--config", str(tiny_config), "--out", str(out)]) == 2
    assert list(out.iterdir()) == []


def test_t1_an_out_inside_the_clone_is_refused(tiny_config: Path) -> None:
    """Check that an --out inside the clone is refused and not made."""
    inside = TRAINING_DIR / "not-a-run-dir"
    assert not inside.exists()
    assert train.main(["--config", str(tiny_config), "--out", str(inside)]) == 2
    assert not inside.exists()


# T-2: the split.


def test_t2_split_is_deterministic_disjoint_and_complete() -> None:
    """Check one seed gives one split, disjoint and covering all 90 ids."""
    rows = synthetic.generate(1116, 90)
    first = data.split(rows, 1116, 18)
    assert first == data.split(rows, 1116, 18)
    train_ids = {r["id"] for r in first[0]}
    eval_ids = {r["id"] for r in first[1]}
    assert not train_ids & eval_ids
    assert train_ids | eval_ids == {r["id"] for r in rows}
    assert (len(train_ids), len(eval_ids)) == (72, 18)


def test_t2_every_label_is_in_eval() -> None:
    """Check that all 13 labels appear in the eval rows."""
    _, held = data.split(synthetic.generate(1116, 90), 1116, 18)
    assert {label for row in held for label in row["labels"]} == set(LABELS)


def test_t2_a_different_seed_changes_the_split() -> None:
    """Check that another seed holds out other rows."""
    rows = synthetic.generate(1116, 90)
    assert data.split(rows, 1, 18)[1] != data.split(rows, 2, 18)[1]


@pytest.mark.parametrize("eval_size", [12, 90])
def test_t2_an_eval_size_that_cannot_work_is_refused(eval_size: int) -> None:
    """Check eval_size below the label count, or leaving no train row, raises."""
    with pytest.raises(ValueError):
        data.split(synthetic.generate(1116, 90), 1116, eval_size)


# T-3: multi-hot targets.


def test_t3_multi_hot_marks_exactly_the_given_labels() -> None:
    """Check housing and taxes give 1.0 at their indices and 0.0 elsewhere."""
    vector = data.multi_hot(["housing", "taxes"])
    expected = [1.0 if label in ("housing", "taxes") else 0.0 for label in LABELS]
    assert vector == expected


@pytest.mark.parametrize("labels", [["parking"], [], ["housing", "housing"]])
def test_t3_bad_labels_raise(labels: list[str]) -> None:
    """Check an unknown, empty or repeated label list raises."""
    with pytest.raises(ValueError):
        data.multi_hot(labels)


# T-4: the score.

THREE = ["a", "b", "c"]


def test_t4_perfect_predictions_give_every_value_one() -> None:
    """Check perfect predictions give 1.0 for every per-topic and summary value."""
    y_true = [[1, 0, 1], [0, 1, 0]]
    result = score.score(y_true, [[0.9, 0.1, 0.8], [0.2, 0.7, 0.1]], 0.5, THREE)
    for topic in result["per_topic"].values():
        assert topic == {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    assert (result["micro_f1"], result["macro_f1"]) == (1.0, 1.0)


def test_t4_all_wrong_predictions_give_zero() -> None:
    """Check all-wrong predictions give 0.0 for every value."""
    y_true = [[1, 0, 0], [0, 1, 0]]
    result = score.score(y_true, [[0.1, 0.9, 0.9], [0.9, 0.1, 0.9]], 0.5, THREE)
    for topic in result["per_topic"].values():
        assert topic == {"precision": 0.0, "recall": 0.0, "f1": 0.0}
    assert (result["micro_f1"], result["macro_f1"]) == (0.0, 0.0)


def test_t4_a_mixed_case_has_exact_values() -> None:
    """Check exact per-topic precision, recall and F1, micro F1 and macro F1."""
    # a: tp1 fp0 fn1; b: tp1 fp1 fn0; c: no positive at all. micro: tp2 fp1 fn1.
    y_true = [[1, 1, 0], [1, 0, 0]]
    y_prob = [[0.9, 0.8, 0.1], [0.2, 0.7, 0.3]]
    result = score.score(y_true, y_prob, 0.5, THREE)
    topics = result["per_topic"]
    assert topics["a"] == pytest.approx({"precision": 1.0, "recall": 0.5, "f1": 2 / 3})
    assert topics["b"] == pytest.approx({"precision": 0.5, "recall": 1.0, "f1": 2 / 3})
    assert result["micro_f1"] == pytest.approx(4 / 6)
    assert result["macro_f1"] == pytest.approx(4 / 9)
    assert result["eval_rows"] == 2


def test_t4_a_zero_denominator_gives_zero() -> None:
    """Check a topic with no true and no predicted positive scores 0.0."""
    result = score.score([[1, 0, 0]], [[0.9, 0.1, 0.1]], 0.5, THREE)
    assert result["per_topic"]["c"] == {"precision": 0.0, "recall": 0.0, "f1": 0.0}


def test_t4_threshold_table_has_exact_values() -> None:
    """Check two thresholds; a probability equal to the threshold counts as shown."""
    y_true = [[1, 1, 0], [1, 0, 0]]
    y_prob = [[0.9, 0.8, 0.1], [0.2, 0.7, 0.3]]
    half, high = score.threshold_table(y_true, y_prob, (0.5, 0.8), THREE)
    # At 0.5 three results are shown and two of them are right; three are true.
    assert half["metrics"] == score.score(y_true, y_prob, 0.5, THREE)
    assert half["micro_precision"] == pytest.approx(2 / 3)
    assert half["micro_recall"] == pytest.approx(2 / 3)
    assert (half["share_below"], half["rows_without_topic"]) == (0.5, 0)
    # At 0.8 the first row keeps both topics and the second row has none left.
    assert (high["threshold"], high["micro_precision"]) == (0.8, 1.0)
    assert high["micro_recall"] == pytest.approx(2 / 3)
    assert high["share_below"] == pytest.approx(4 / 6)
    assert high["rows_without_topic"] == 1


@pytest.mark.parametrize(
    ("y_true", "y_prob", "threshold"),
    [
        ([], [], 0.5),
        ([[1, 0, 0]], [], 0.5),
        ([[1, 0, 0]], [[0.9, 0.1]], 0.5),
        ([[2, 0, 0]], [[0.9, 0.1, 0.1]], 0.5),
        ([[1, 0, 0]], [[0.9, 0.1, 0.1]], 1.0),
    ],
)
def test_t4_bad_input_raises(y_true: list, y_prob: list, threshold: float) -> None:
    """Check empty, mismatched or out-of-range input raises."""
    with pytest.raises(ValueError):
        score.score(y_true, y_prob, threshold, THREE)


# T-5: seeds.


def test_t5_fix_seeds_repeats_draws_and_loader_order() -> None:
    """Check two seed setups give equal random, torch.rand and loader draws."""

    def draw() -> tuple[float, list[float], list[int]]:
        train.fix_seeds(5, 1)
        loader = torch.utils.data.DataLoader(
            list(range(20)),
            batch_size=20,
            shuffle=True,
            generator=train.loader_generator(5),
        )
        return random.random(), torch.rand(4).tolist(), next(iter(loader)).tolist()

    assert draw() == draw()


def test_t5_fix_seeds_reports_what_it_set() -> None:
    """Check fix_seeds returns the seed, threads and deterministic switch."""
    record = train.fix_seeds(5, 1)
    assert record == {"seed": 5, "threads": 1, "deterministic_algorithms": True}
    assert torch.get_num_threads() == 1


# T-6: the run opens only allowed paths (as in test_training_env.py).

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


def test_t6_the_run_opens_only_allowed_paths(tmp_path: Path) -> None:
    """Check train.run opens only ml/training, the source, --data and --out.

    The roots are these four, no wider. A first run, not recorded, does the
    library's lazy imports, so the recorded second run sees only the run's own
    opens.
    """
    config, _ = train.load_config(SHIPPED_CONFIG)
    data_path = tmp_path / "rows.jsonl"
    synthetic.write_jsonl(synthetic.generate(1116, 90), data_path)
    train.run(SHIPPED_CONFIG, tmp_path / "warm", data_path, tiny_factory)
    out = tmp_path / "run"
    _OPENED.clear()
    _RECORDING[0] = True
    try:
        train.run(SHIPPED_CONFIG, out, data_path, tiny_factory)
    finally:
        _RECORDING[0] = False
    opened = [Path(path).resolve() for path in _OPENED]
    assert opened, "the hook recorded no open; it may be a no-op"
    roots = [TRAINING_DIR, _source(config), data_path.resolve(), out.resolve()]
    outside = [p for p in opened if not any(p.is_relative_to(r) for r in roots)]
    assert not outside, f"opened outside {roots}: {outside}"


# T-7: config checks.


def test_t7_the_shipped_config_loads() -> None:
    """Check config_ft1.toml passes the schema and gives a sha256."""
    config, digest = train.load_config(SHIPPED_CONFIG)
    assert config["model"]["num_labels"] == len(LABELS)
    assert config["data"]["eval_size"] == 18
    assert len(digest) == 64


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("lr = 1.0e-3\n", "", "missing key train.lr"),
        ("lr = 1.0e-3", "lr = 1", "train.lr must be float"),
        ("num_labels = 13", "num_labels = 9", "num_labels must be 13"),
        ("threads = 1", "threads = true", "train.threads must be int"),
        ("eval_size = 13\n", "", "missing key data.eval_size"),
        ("[score]\nthreshold = 0.5\n", "", "missing section"),
    ],
)
def test_t7_bad_configs_are_refused(
    tmp_path: Path, old: str, new: str, message: str
) -> None:
    """Check a missing key, a wrong type or a wrong num_labels is refused."""
    assert old in TINY_CONFIG
    path = tmp_path / "bad.toml"
    path.write_text(TINY_CONFIG.replace(old, new), encoding="ascii")
    with pytest.raises(train.ConfigError, match=message):
        train.load_config(path)


# T-8 and T-8b: the tiny-model smoke run.

SCORE_FIELDS = {
    "baseline",
    "checkpoint_bytes",
    "checkpoint_files",
    "config_sha256",
    "data_digest",
    "data_source",
    "elapsed_s",
    "eval_ids",
    "eval_rows_per_topic",
    "metrics",
    "model_identity",
    "repeat_tolerance",
    "score_kind",
    "seeds",
    "step_losses",
    "threshold",
    "threshold_table",
    "train_rows",
    "versions",
}


def test_t8_the_most_frequent_topic_and_a_tie() -> None:
    """Check the simple rule's topic; on a tie the first label is taken."""
    rows = [{"labels": [LABELS[2]]}, {"labels": [LABELS[1], LABELS[2]]}]
    assert train.most_frequent_topic(rows) == LABELS[2]
    assert train.most_frequent_topic(rows[1:]) == LABELS[1]


def test_t8_tiny_run_writes_every_field(tiny_config: Path, tmp_path: Path) -> None:
    """Check the 1-step run's score.json fields, checkpoint, log and hashed files."""
    record = _tiny_run(tiny_config, tmp_path / "run")
    assert set(record) == SCORE_FIELDS
    assert (record["train_rows"], len(record["step_losses"])) == (13, 1)
    metrics = record["metrics"]
    assert set(metrics) == {"per_topic", "micro_f1", "macro_f1", "eval_rows"}
    assert set(metrics["per_topic"]) == set(LABELS)
    assert metrics["eval_rows"] == len(record["eval_ids"]) == 13
    assert record["score_kind"] == "validation"
    assert set(record["eval_rows_per_topic"]) == set(LABELS)
    assert all(0 <= n <= 13 for n in record["eval_rows_per_topic"].values())
    table = record["threshold_table"]
    assert [entry["threshold"] for entry in table] == list(train.TABLE_THRESHOLDS)
    assert record["baseline"]["always"] in LABELS
    assert set(record["baseline"]["metrics"]) == set(metrics)
    assert len(record["checkpoint_files"]["model.safetensors"]) == 64
    identity = record["model_identity"]
    assert identity["weights_loaded"] is False
    assert set(identity["source_files"]) == set(SOURCE_FILES)
    assert record["repeat_tolerance"] == 1e-6
    assert record["checkpoint_bytes"] > 0
    assert (tmp_path / "run" / "checkpoint" / "config.json").is_file()
    assert (tmp_path / "run" / "checkpoint" / "tokenizer_config.json").is_file()
    assert (tmp_path / "run" / "run.log").is_file()


def test_t8b_same_seed_gives_metrics_within_the_tolerance(
    tiny_config: Path, tmp_path: Path
) -> None:
    """Check two same-seed tiny runs give metrics equal within 1e-6."""
    first = _tiny_run(tiny_config, tmp_path / "a")
    second = _tiny_run(tiny_config, tmp_path / "b")
    tolerance = train.REPEAT_TOLERANCE
    assert score.compare(first["metrics"], second["metrics"], tolerance) == []
    # The trained weights are the proof of a repeat: scores can agree by being zero.
    name = "model.safetensors"
    assert first["checkpoint_files"][name] == second["checkpoint_files"][name]


def test_t8b_compare_reports_a_value_past_the_tolerance() -> None:
    """Check compare flags a 2e-6 difference and passes a 5e-7 one."""
    base = {"macro_f1": 0.5, "per_topic": {"a": {"f1": 0.5}}}
    near = {"macro_f1": 0.5 + 5e-7, "per_topic": {"a": {"f1": 0.5}}}
    far = {"macro_f1": 0.5, "per_topic": {"a": {"f1": 0.5 + 2e-6}}}
    assert score.compare(base, near, 1e-6) == []
    assert [d.split(":")[0] for d in score.compare(base, far, 1e-6)] == [
        "per_topic.a.f1"
    ]


# T-10: no network.


def test_t10_the_block_is_on_and_the_tiny_run_completes(
    tiny_config: Path, tmp_path: Path
) -> None:
    """Check the block raises and T-8 completes under it (the HF hub isn't reached)."""
    with pytest.raises(NetworkBlockedError):
        socket.create_connection(("127.0.0.1", 9))
    assert _tiny_run(tiny_config, tmp_path / "run")["metrics"]["eval_rows"] == 13


# T-11: --data rows.


@pytest.mark.parametrize(
    "line",
    [
        '{"text": "t", "labels": ["housing"]}',
        '{"id": "x", "labels": ["housing"]}',
        '{"id": "x", "text": "t"}',
        '{"id": "x", "text": "t", "labels": "housing"}',
        '["x", "t", ["housing"]]',
    ],
)
def test_t11_load_rows_refuses_a_bad_row(tmp_path: Path, line: str) -> None:
    """Check a row missing id, text or labels, or of a wrong shape, is refused."""
    path = tmp_path / "rows.jsonl"
    path.write_text(line + "\n", encoding="ascii")
    with pytest.raises(ValueError, match="line 1"):
        data.load_rows(path)


def test_t11_data_file_runs_the_tiny_path(tiny_config: Path, tmp_path: Path) -> None:
    """Check --data with a synthetic file runs T-8's path and is recorded as a file.

    The file has 18 rows, not 3: split keeps all 13 labels in eval
    which 3 rows can't do and still leave a train row.
    """
    rows = synthetic.generate(7, 18)
    data_path = tmp_path / "rows.jsonl"
    synthetic.write_jsonl(rows, data_path)
    assert data.load_rows(data_path) == rows
    record = _tiny_run(tiny_config, tmp_path / "run", data_path)
    assert record["data_source"] == "file"
    assert record["data_digest"] == synthetic.digest(rows)


# T-12 to T-16: five more tests on the tiny untrained model.


def _tiny(tiny_config: Path) -> tuple[dict[str, Any], Any, Any]:
    """Load the tiny config and return it with a tiny_factory model and tokenize."""
    config, _ = train.load_config(tiny_config)
    model, tokenize, _, _ = tiny_factory(config)
    return config, model, tokenize


def test_t12_logits_shape_and_label_names(tiny_config: Path) -> None:
    """Check logits of shape (2, 13), the problem type and id2label in order."""
    config, model, tokenize = _tiny(tiny_config)
    model.eval()
    rows = synthetic.generate(config["data"]["seed"], 2)
    inputs = tokenize([r["text"] for r in rows], config["train"]["max_length"])
    with torch.no_grad():
        logits = model(**inputs).logits
    assert tuple(logits.shape) == (2, len(LABELS)) == (2, 13)
    assert model.config.problem_type == "multi_label_classification"
    assert [model.config.id2label[i] for i in range(len(LABELS))] == list(LABELS)
    assert model.config.label2id == {label: i for i, label in enumerate(LABELS)}


def test_t13_one_adamw_step_trains(tiny_config: Path) -> None:
    """Check one AdamW step on 9 rows gives a finite loss and changes a tensor."""
    config, model, tokenize = _tiny(tiny_config)
    before = {k: v.detach().clone() for k, v in model.state_dict().items()}
    rows = synthetic.generate(config["data"]["seed"], 9)
    losses = train.train_loop(model, tokenize, rows, config["train"])
    assert len(losses) == 1
    assert torch.isfinite(torch.tensor(losses)).all()
    after = model.state_dict()
    assert any(not torch.equal(before[k], after[k]) for k in before)


def test_t14_predictions_give_a_full_score(tiny_config: Path) -> None:
    """Check sigmoid outputs in [0, 1], a 0/1 multi-hot at 0.5 and a full score."""
    config, model, tokenize = _tiny(tiny_config)
    rows = synthetic.generate(config["data"]["seed"], 9)
    probs = train.predict(model, tokenize, rows, 9, config["train"]["max_length"])
    assert len(probs) == 9
    assert all(len(row) == len(LABELS) for row in probs)
    assert all(0.0 <= p <= 1.0 for row in probs for p in row)
    threshold = config["score"]["threshold"]
    hot = [[1 if p >= threshold else 0 for p in row] for row in probs]
    assert {value for row in hot for value in row} <= {0, 1}
    y_true = [data.multi_hot(r["labels"]) for r in rows]
    result = score.score(y_true, probs, threshold, labels=LABELS)
    assert score.score(y_true, hot, threshold, labels=LABELS) == result
    assert set(result["per_topic"]) == set(LABELS)
    values = [v for topic in result["per_topic"].values() for v in topic.values()]
    values += [result["micro_f1"], result["macro_f1"]]
    assert all(0.0 <= v <= 1.0 for v in values)
    assert result["eval_rows"] == 9


def test_t15_a_checkpoint_round_trip_keeps_the_logits(
    tiny_config: Path, tmp_path: Path
) -> None:
    """Check a save and local reload of a tiny_factory model keep its logits.

    The round trip uses a model built directly by tiny_factory, since train.run
    does not return its model. Both models are in eval() and the reload is eager.
    weights_loaded is asserted on the score.json of a separate tiny run
    (train.run with tiny_factory), not on the round trip.
    """
    config, model, tokenize = _tiny(tiny_config)
    model.eval()
    rows = synthetic.generate(config["data"]["seed"], 2)
    inputs = tokenize([r["text"] for r in rows], config["train"]["max_length"])
    with torch.no_grad():
        first = model(**inputs).logits
    checkpoint = tmp_path / "checkpoint"
    model.save_pretrained(checkpoint)
    reloaded = transformers.ModernBertForSequenceClassification.from_pretrained(
        checkpoint, local_files_only=True, attn_implementation="eager"
    )
    reloaded.eval()
    with torch.no_grad():
        second = reloaded(**inputs).logits
    assert torch.allclose(first, second, rtol=0.0, atol=1e-6)
    record = _tiny_run(tiny_config, tmp_path / "run")
    assert record["model_identity"]["weights_loaded"] is False


def test_t16_the_seed_decides_the_random_init(tiny_config: Path) -> None:
    """Check one seed repeats the random init and another seed changes it.

    fix_seeds(seed, 1) runs before each tiny_factory call. This shows that
    T-8b's match is not trivially true.
    """
    config, _ = train.load_config(tiny_config)
    seed = config["train"]["seed"]

    def init(value: int) -> dict[str, torch.Tensor]:
        train.fix_seeds(value, 1)
        model, _, _, _ = tiny_factory(config)
        return model.state_dict()

    first, again, other = init(seed), init(seed), init(seed + 1)
    assert all(torch.equal(first[k], again[k]) for k in first)
    assert any(not torch.equal(first[k], other[k]) for k in first)


# T-17 to T-28: device placement, fp16, resources.json and the config keys.
# These run on the CPU. A CPU test can't show a CUDA device mismatch; only the GPU
# smoke run does. The spies below record the device each site is given and the
# device of what it makes. They move nothing, and no meta device is used.


def _with_device(tiny_config: Path, device: str, fp16: bool = False) -> Path:
    """Rewrite the tiny config with ``[train].device`` and ``fp16`` set."""
    text = tiny_config.read_text(encoding="ascii")
    text = text.replace('device = "cpu"', f'device = "{device}"')
    text = text.replace("fp16 = false", f"fp16 = {'true' if fp16 else 'false'}")
    path = tiny_config.with_name(f"tiny_{device}_{int(fp16)}.toml")
    path.write_text(text, encoding="ascii")
    return path


@pytest.fixture
def no_cuda(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make torch report that CUDA is not available."""
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)


def _resources(out: Path) -> dict:
    """Return resources.json from a run dir."""
    return json.loads((out / "resources.json").read_text(encoding="ascii"))


class DeviceSpy:
    """Record the device argument given to _targets and _move_inputs, and more.

    ``calls`` holds (site, device argument) pairs; ``made`` holds (site, device of
    each tensor the site returned); ``forward`` holds the device of each tensor
    passed to the model; ``loss`` holds the devices of the loss's two inputs.
    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Patch _targets, _move_inputs and the loss so each call is recorded."""
        self.calls: list[tuple[str, torch.device]] = []
        self.made: list[tuple[str, torch.device]] = []
        self.forward: list[torch.device] = []
        self.loss: list[tuple[torch.device, torch.device]] = []
        targets, move = train._targets, train._move_inputs
        loss_forward = torch.nn.BCEWithLogitsLoss.forward

        def spy_targets(rows: Any, device: torch.device) -> torch.Tensor:
            self.calls.append(("targets", device))
            result = targets(rows, device)
            self.made.append(("targets", result.device))
            return result

        def spy_move(inputs: dict, device: torch.device) -> dict:
            self.calls.append(("move", device))
            result = move(inputs, device)
            for value in result.values():
                if isinstance(value, torch.Tensor):
                    self.made.append(("move", value.device))
            return result

        def spy_loss(module: Any, logits: torch.Tensor, target: torch.Tensor) -> Any:
            self.loss.append((logits.device, target.device))
            return loss_forward(module, logits, target)

        monkeypatch.setattr(train, "_targets", spy_targets)
        monkeypatch.setattr(train, "_move_inputs", spy_move)
        monkeypatch.setattr(torch.nn.BCEWithLogitsLoss, "forward", spy_loss)

    def watch(self, model: torch.nn.Module) -> None:
        """Record the device of every tensor passed to ``model.forward``."""

        def hook(module: Any, args: tuple, kwargs: dict) -> None:
            for value in (*args, *kwargs.values()):
                if isinstance(value, torch.Tensor):
                    self.forward.append(value.device)

        model.register_forward_pre_hook(hook, with_kwargs=True)

    def devices_given(self, site: str) -> list[torch.device]:
        """Return the device arguments recorded for ``site``."""
        return [device for name, device in self.calls if name == site]


# T-17: device "cpu".


def test_t17_device_cpu_runs_and_records_cpu(tiny_config: Path, tmp_path: Path) -> None:
    """Check a cpu run completes, records cpu and keeps score.json's fields."""
    record = _tiny_run(tiny_config, tmp_path / "run")
    assert set(record) == SCORE_FIELDS
    resources = _resources(tmp_path / "run")
    assert (resources["device"], resources["device_requested"]) == ("cpu", "cpu")


# T-18: "auto" with no CUDA.


def test_t18_device_auto_without_cuda_resolves_to_cpu(
    tiny_config: Path,
    tmp_path: Path,
    no_cuda: None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Check auto resolves to cpu, is recorded, and is the first printed line."""
    config = _with_device(tiny_config, "auto")
    _tiny_run(config, tmp_path / "run")
    first = capsys.readouterr().out.splitlines()[0]
    assert first == "device: cpu (requested auto), fp32"
    resources = _resources(tmp_path / "run")
    assert (resources["device"], resources["device_requested"]) == ("cpu", "auto")
    assert first in (tmp_path / "run" / "run.log").read_text(encoding="ascii")


# T-19: "auto" and "cuda" when CUDA is reported; the resolver only.


def test_t19_device_auto_with_cuda_resolves_to_cuda(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Check the resolver gives cuda for auto and cuda; no tensor, no model."""
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    assert train.resolve_device("auto") == torch.device("cuda")
    assert train.resolve_device("cuda") == torch.device("cuda")
    assert train.resolve_device("cpu") == torch.device("cpu")


# T-20: "cuda" with no CUDA is refused with exit 2.


def test_t20_device_cuda_without_cuda_exits_2(
    tiny_config: Path,
    tmp_path: Path,
    no_cuda: None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Check ConfigError, exit 2, a refused line, no --out dir and no fallback."""
    config = _with_device(tiny_config, "cuda")
    with pytest.raises(train.ConfigError, match="CUDA is not available"):
        train.resolve_device("cuda")
    out = tmp_path / "run"
    assert train.main(["--config", str(config), "--out", str(out)]) == 2
    captured = capsys.readouterr()
    assert captured.err.startswith("refused: ")
    assert "device: cpu" not in captured.out
    assert not out.exists()


# T-20b: an unknown device value is refused at load.


def test_t20b_an_unknown_device_value_is_refused(
    tiny_config: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check a [train].device outside auto, cpu and cuda is refused at load.

    The error is one line naming the key; no model is built and no --out dir made.
    """
    config = tiny_config.with_name("gpu.toml")
    text = tiny_config.read_text(encoding="ascii")
    config.write_text(text.replace('device = "cpu"', 'device = "gpu"'), "ascii")
    with pytest.raises(train.ConfigError, match="train.device must be one of") as err:
        train.load_config(config)
    assert "\n" not in str(err.value)
    built: list[object] = []

    def never_build(cfg: dict[str, Any]) -> Any:
        built.append(cfg)
        raise AssertionError("a model was built")

    out = tmp_path / "run"
    with pytest.raises(train.ConfigError, match="train.device"):
        train.run(config, out, model_factory=never_build)
    assert not built and not out.exists()
    assert train.main(["--config", str(config), "--out", str(out)]) == 2
    assert capsys.readouterr().err.startswith("refused: train.device must be one of")
    assert not out.exists()


# T-21 (_targets, used in the loss): the device argument.


def test_t21_targets_take_and_honour_the_device(
    tiny_config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check _targets builds on the device given, and train_loop passes it."""
    rows = synthetic.generate(7, 9)
    device = torch.device("cpu")
    result = train._targets(rows, device)
    assert result.device == device
    assert tuple(result.shape) == (9, len(LABELS))
    expected = torch.tensor([data.multi_hot(r["labels"]) for r in rows])
    assert result.dtype == expected.dtype
    assert torch.equal(result, expected)
    config, model, tokenize = _tiny(tiny_config)
    spy = DeviceSpy(monkeypatch)
    losses = train.train_loop(model, tokenize, rows, config["train"], device)
    given = spy.devices_given("targets")
    assert len(given) == len(losses) >= 1
    assert all(d is device for d in given)


# T-22: train inputs, targets and loss share the model's device.


def test_t22_train_inputs_and_targets_share_the_model_device(
    tiny_config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check every forward input and both loss inputs are on the resolved device."""
    config, model, tokenize = _tiny(tiny_config)
    device = train.resolve_device(config["train"]["device"])
    model.to(device)
    spy = DeviceSpy(monkeypatch)
    spy.watch(model)
    rows = synthetic.generate(config["data"]["seed"], 9)
    train.train_loop(model, tokenize, rows, config["train"], device)
    assert spy.forward and spy.loss
    assert all(d.type == device.type for d in spy.forward)
    assert all(a.type == b.type == device.type for a, b in spy.loss)
    assert all(p.device.type == device.type for p in model.parameters())


# Spy check: the forward pre-hook sees every tensor and
# leaves the model as it was, so save_pretrained sees the same class.


def test_fspy_hook_sees_every_input_and_keeps_the_model_class(
    tiny_config: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check watch() records each tensor passed to forward and changes no class."""
    config, model, tokenize = _tiny(tiny_config)
    kind = type(model)
    spy = DeviceSpy(monkeypatch)
    spy.watch(model)
    rows = synthetic.generate(config["data"]["seed"], 4)
    inputs = tokenize([r["text"] for r in rows], 16)
    tensors = [v for v in inputs.values() if isinstance(v, torch.Tensor)]
    model(**inputs)
    assert spy.forward == [v.device for v in tensors]
    assert type(model) is kind
    model.save_pretrained(tmp_path / "checkpoint")
    assert any((tmp_path / "checkpoint").iterdir())


# T-23: predict inputs and plain floats.


def test_t23_predict_inputs_follow_the_device_and_output_is_plain_floats(
    tiny_config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check the mover gets the device on each batch and predict returns floats."""
    config, model, tokenize = _tiny(tiny_config)
    device = torch.device("cpu")
    spy = DeviceSpy(monkeypatch)
    spy.watch(model)
    rows = synthetic.generate(config["data"]["seed"], 9)
    probs = train.predict(model, tokenize, rows, 4, 16, device)
    given = spy.devices_given("move")
    assert len(given) == 3  # batches of 4, 4 and 1
    assert all(d is device for d in given)
    assert spy.forward and all(d.type == device.type for d in spy.forward)
    assert isinstance(probs, list) and len(probs) == 9
    assert all(type(p) is float for row in probs for p in row)


# T-24: the input mover.


def test_t24_the_input_mover_takes_and_honours_the_device(
    tiny_config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check the mover keeps every tensor equal and puts it on the device given.

    Both train_loop and predict call it with the device they are given.
    """
    config, model, tokenize = _tiny(tiny_config)
    rows = synthetic.generate(config["data"]["seed"], 9)
    inputs = tokenize([r["text"] for r in rows], 16)
    device = torch.device("cpu")
    moved = train._move_inputs(inputs, device)
    assert set(moved) == set(inputs)
    for key, value in moved.items():
        assert value.device == device
        assert torch.equal(value, inputs[key])
    spy = DeviceSpy(monkeypatch)
    train.train_loop(model, tokenize, rows, config["train"], device)
    trained = len(spy.devices_given("move"))
    train.predict(model, tokenize, rows, 9, 16, device)
    given = spy.devices_given("move")
    assert trained >= 1 and len(given) == trained + 1
    assert all(d is device for d in given)


# T-25: fp16 is off on the CPU.


def test_t25_fp16_is_off_on_cpu(
    tiny_config: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check fp16 on the CPU asks for no autocast, builds no scaler, changes nothing."""
    plain = _tiny_run(tiny_config, tmp_path / "fp32")
    asked: list[bool] = []
    autocast = train._autocast

    def spy_autocast(fp16: bool) -> Any:
        asked.append(fp16)
        return autocast(fp16)

    def refuse_scaler(*args: object, **kwargs: object) -> Any:
        raise AssertionError("GradScaler built on the CPU")

    # The spy is on train.py's own helper, not torch.autocast: the model's own
    # code may open autocast contexts of its own (not read).
    monkeypatch.setattr(train, "_autocast", spy_autocast)
    monkeypatch.setattr(torch.amp, "GradScaler", refuse_scaler)
    config = _with_device(tiny_config, "cpu", fp16=True)
    record = _tiny_run(config, tmp_path / "fp16")
    assert asked and not any(asked)
    assert _resources(tmp_path / "fp16")["precision"] == "fp32"
    tolerance = train.REPEAT_TOLERANCE
    assert score.compare(plain["metrics"], record["metrics"], tolerance) == []


# T-25b: the _autocast spy sees every train step and every
# predict batch, so T-25's "no fp16 asked" covers both call sites.


def test_t25b_the_autocast_spy_sees_every_call_site(
    tiny_config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check train_loop and predict each call _autocast once per batch."""
    config, model, tokenize = _tiny(tiny_config)
    asked: list[bool] = []
    autocast = train._autocast

    def spy_autocast(fp16: bool) -> Any:
        asked.append(fp16)
        return autocast(fp16)

    monkeypatch.setattr(train, "_autocast", spy_autocast)
    rows = synthetic.generate(config["data"]["seed"], 9)
    losses = train.train_loop(model, tokenize, rows, config["train"], train.CPU)
    assert len(asked) == len(losses) >= 1
    train.predict(model, tokenize, rows, 4, 16, train.CPU)
    assert len(asked) == len(losses) + 3  # predict batches of 4, 4 and 1
    assert not any(asked)


# T-26: resources.json.

RESOURCE_FIELDS = {
    "device",
    "device_requested",
    "precision",
    "torch",
    "rows",
    "peak_vram_bytes",
}


def test_t26_resources_json_fields(tiny_config: Path, tmp_path: Path) -> None:
    """Check resources.json's fields and counts; no id, no eval_ids, no text."""
    rows = synthetic.generate(7, 26)
    record = _tiny_run(tiny_config, tmp_path / "run")
    path = tmp_path / "run" / "resources.json"
    resources = _resources(tmp_path / "run")
    assert set(resources) == RESOURCE_FIELDS
    assert resources["precision"] == "fp32"
    assert resources["torch"] == record["versions"]["torch"]
    assert resources["peak_vram_bytes"] is None
    counts = resources["rows"]
    assert counts["train"] == record["train_rows"]
    assert counts["eval"] == len(record["eval_ids"])
    assert counts["read"] == counts["train"] + counts["eval"] == 26
    raw = path.read_text(encoding="ascii")
    assert '"id"' not in raw and "eval_ids" not in raw
    assert not any(row["id"] in raw for row in rows)
    assert not any(row["text"] in raw for row in rows)


# T-27: the shipped configs carry the device key.

LABEL_CONFIGS = tuple(TRAINING_DIR / f"config_labels_{n}.toml" for n in (1, 2, 3))
SHIPPED_CONFIGS = (
    SHIPPED_CONFIG,
    TRAINING_DIR / "config_dryrun.toml",
    *LABEL_CONFIGS,
)


@pytest.mark.parametrize("path", SHIPPED_CONFIGS, ids=lambda p: p.name)
def test_t27_shipped_configs_carry_the_device_key(path: Path) -> None:
    """Check each shipped config loads, with a [train].device value the run accepts."""
    config, _ = train.load_config(path)
    assert config["train"]["device"] in train.DEVICES
    assert isinstance(config["train"]["fp16"], bool)
    assert "device" in train.SCHEMA["train"] and "fp16" in train.SCHEMA["train"]


# T-28: each shipped config's keys match SCHEMA (load_config doesn't check extra keys).

# Keys in the shipped configs that the run does not read; each is named here so
# a new unread key fails the test.
UNREAD_KEYS = {("data", "generator")}


@pytest.mark.parametrize("path", SHIPPED_CONFIGS, ids=lambda p: p.name)
def test_t28_config_key_sets_match_schema_exactly(path: Path) -> None:
    """Check the config has every SCHEMA key, and no other key but UNREAD_KEYS."""
    train.load_config(path)
    with open(path, "rb") as file:
        config = tomllib.load(file)
    assert set(config) == set(train.SCHEMA)
    found = {(section, key) for section in config for key in config[section]}
    schema = train.SCHEMA
    wanted = {(section, key) for section in schema for key in schema[section]}
    assert found - wanted <= UNREAD_KEYS
    assert wanted <= found


# T-29: the settings for the reviewed labels.


def test_t29_label_configs_differ_only_in_epochs_and_lr() -> None:
    """Check the three files are alike but for epochs and lr, and pin those."""
    configs = [train.load_config(path)[0] for path in LABEL_CONFIGS]
    changed = [(c["train"].pop("epochs"), c["train"].pop("lr")) for c in configs]
    assert changed == [(10, 5.0e-5), (5, 5.0e-5), (10, 2.0e-5)]
    assert configs[0] == configs[1] == configs[2]
    assert configs[0]["data"]["eval_size"] == 40
    assert configs[0]["train"]["device"] == "cpu"


# T-30: --train-seed.


def test_t30_the_argument_equals_a_file_with_that_seed(
    tiny_config: Path, tmp_path: Path
) -> None:
    """Check the model is that of a config with the seed, on an unchanged split."""
    other = tmp_path / "other.toml"
    old = "[train]\nseed = 7\n"
    assert old in TINY_CONFIG
    other.write_text(TINY_CONFIG.replace(old, "[train]\nseed = 8\n"), encoding="ascii")
    plain = _tiny_run(tiny_config, tmp_path / "plain")
    given = _tiny_run(tiny_config, tmp_path / "given", train_seed=8)
    in_file = _tiny_run(other, tmp_path / "in_file")
    assert [r["seeds"]["seed"] for r in (plain, given, in_file)] == [7, 8, 8]
    assert given["step_losses"] == in_file["step_losses"]
    name = "model.safetensors"
    assert given["checkpoint_files"][name] == in_file["checkpoint_files"][name]
    assert given["checkpoint_files"][name] != plain["checkpoint_files"][name]
    for field in ("config_sha256", "data_digest", "eval_ids"):
        assert given[field] == plain[field]
    assert given["seeds"]["data_seed"] == plain["seeds"]["data_seed"] == 7


def test_t30_a_seed_out_of_range_is_refused(tiny_config: Path, tmp_path: Path) -> None:
    """Check that a negative seed is refused before anything is written."""
    out = tmp_path / "run"
    with pytest.raises(ValueError, match="[Ss]eed"):
        _tiny_run(tiny_config, out, train_seed=-1)
    assert not out.exists()


def test_t30_main_hands_the_seed_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """Check main gives run the seed, and None without the argument."""
    seen: list[int | None] = []

    def fake_run(
        config: Path, out: Path, data_path: Path | None, train_seed: int | None
    ) -> Path:
        """Record the seed in place of a run."""
        seen.append(train_seed)
        return out

    monkeypatch.setattr(train, "run", fake_run)
    argv = ["--config", "x.toml", "--out", "x"]
    assert train.main(argv) == 0
    assert train.main([*argv, "--train-seed", "1117"]) == 0
    assert seen == [None, 1117]


def test_t11_rows_without_a_topic_of_v1_start_no_run(
    tiny_config: Path, tmp_path: Path
) -> None:
    """Check --data rows that use only the nine topics of v0 are refused."""

    def no_model(config: dict) -> None:
        raise AssertionError("a model was built")

    nine = set(LABELS[:9])
    rows = [r for r in synthetic.generate(7, 200) if set(r["labels"]) <= nine]
    path = tmp_path / "rows.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="ascii")
    with pytest.raises(ValueError, match="topics that v1 adds"):
        train.run(tiny_config, tmp_path / "run", path, model_factory=no_model)
    assert not (tmp_path / "run").exists()


# T-31: rows whose texts repeat or nearly repeat stay on one side.


def _split_row(index: int, text: str, label: str) -> dict[str, Any]:
    """Return one made-up row."""
    return {"id": f"syn-{index:03d}", "text": text, "labels": [label]}


@pytest.mark.parametrize("seed", range(5))
def test_t31_repeated_texts_stay_on_one_side(seed: int) -> None:
    """Check no text has rows on both sides when only its number changes."""
    texts = [
        (f"{label} {part} hearing", label)
        for label in LABELS
        for part in ("first", "second")
        for _ in range(3)
    ]
    rows = [
        _split_row(i, f"{text} {2020 + i}", label)
        for i, (text, label) in enumerate(texts)
    ]
    size = 3 * len(LABELS)
    train_rows, held = data.split(rows, seed, size)
    assert (len(train_rows), len(held)) == (len(rows) - size, size)
    sides = [{r["text"].rsplit(" ", 1)[0] for r in side} for side in (train_rows, held)]
    assert not sides[0] & sides[1]
    assert {label for r in held for label in r["labels"]} == set(LABELS)


@pytest.mark.parametrize(
    ("other", "together"),
    [
        ("BILL 12/8 ON PARKS.", True),
        ("Bill, May 5, 2026, on parks", True),
        ("Bill 3 on park", True),
        ("Bill 3 on perks", True),
        ("Bill 3rd on parks", True),
        ("Bill 3 on pork", False),
        ("Bill 3 on the parks", False),
    ],
)
def test_t31_a_number_a_date_or_one_letter_does_not_part_texts(
    other: str, together: bool
) -> None:
    """Check which texts count as a repeat of one title."""
    rows = [_split_row(0, "Bill 3 on parks", "housing"), _split_row(1, other, "taxes")]
    assert data.text_groups(rows) == ([[0, 1], [0, 1]] if together else [[0], [1]])


def test_t31_texts_of_numbers_only_or_signs_only() -> None:
    """Check numbers of one form go together, and two equal texts of signs."""
    texts = ["12-7", "13/8", "...", "?!", "..."]
    rows = [_split_row(i, text, "housing") for i, text in enumerate(texts)]
    assert data.text_groups(rows) == [[0, 1], [0, 1], [2, 4], [3], [2, 4]]
    assert data.near_key("June 1st") == data.near_key("June 2nd")
    assert not data.near(data.near_key("June 1st"), data.near_key("May 1st"))


def test_t31_two_texts_go_together_by_way_of_a_third() -> None:
    """Check a chain of near repeats makes one group for all its rows."""
    texts = ["Bill on parks", "Bill on perk", "Bill on perks"]
    rows = [_split_row(i, text, "housing") for i, text in enumerate(texts)]
    assert [sorted(group) for group in data.text_groups(rows)] == [[0, 1, 2]] * 3


@pytest.mark.parametrize("seed", range(5))
def test_t31_with_no_repeated_text_the_draw_goes_row_by_row(seed: int) -> None:
    """Check the eval rows are those of a draw by position, as before T-31."""
    rows = synthetic.generate(1116, 90)
    assert all(len(group) == 1 for group in data.text_groups(rows))
    order = list(range(90))
    random.Random(seed).shuffle(order)
    held: list[int] = []
    for label in LABELS:
        if not any(label in rows[i]["labels"] for i in held):
            held.append(next(i for i in order if label in rows[i]["labels"]))
    held += [i for i in order if i not in held][: 18 - len(held)]
    expected = [row for i, row in enumerate(rows) if i in held]
    assert data.split(rows, seed, 18)[1] == expected


@pytest.mark.parametrize(
    ("label", "message"), [("taxes", "no room"), ("housing", "only 1 of 2")]
)
def test_t31_a_group_that_does_not_fit_is_refused(label: str, message: str) -> None:
    """Check three rows with one text are not parted to fill two places."""
    rows = [_split_row(i, f"notice {i}", label) for i in range(3)]
    rows.append(_split_row(3, "a shelter opens", "housing"))
    with pytest.raises(ValueError, match=message):
        data.split(rows, 1116, 2)


def test_t31_a_group_with_two_labels_takes_both_places() -> None:
    """Check no place is kept for a label that the group itself brings."""
    rows = [_split_row(i, f"notice {i}", "housing") for i in range(2)]
    for row in rows:
        row["labels"] = list(data.LABEL_IDS[:2])
    rows.append(_split_row(2, "a shelter opens", data.LABEL_IDS[1]))
    assert data.text_groups(rows) == [[0, 1], [0, 1], [2]]
    assert data.split(rows, 1116, 2) == (rows[2:], rows[:2])


# T-32: --split-only and its counts.


def test_t32_split_only_prints_counts_and_writes_nothing(
    tiny_config: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check --split-only prints the counts, no id and no text, and makes no folder."""
    size = len(LABELS)
    rows = [_split_row(i, f"{label} opens", label) for i, label in enumerate(LABELS)]
    rows += [_split_row(size + i, f"notice {i}", "housing") for i in range(3)]
    path, out = tmp_path / "rows.jsonl", tmp_path / "run"
    synthetic.write_jsonl(rows, path)
    argv = ["--config", str(tiny_config), "--data", str(path), "--out", str(out)]
    assert train.main([*argv, "--split-only"]) == 0
    printed = capsys.readouterr().out
    assert json.loads(printed) == {
        "train": 3,
        "eval": size,
        "rows_with_an_exact_repeat": 0,
        "rows_with_a_near_repeat": 3,
        "largest_group": 3,
        "eval_texts": size,
        "eval_rows_exact_in_train": 0,
        "eval_rows_near_in_train": 0,
        "topics_without_a_train_row": size - 1,
    }
    assert not out.exists()
    assert "syn-" not in printed and "notice" not in printed
    assert train.split_only(tiny_config)["eval"] == size


def test_t32_a_topic_with_a_training_row_is_not_counted(
    tiny_config: Path, tmp_path: Path
) -> None:
    """Check the count is 0 if each topic has one row for each side."""
    rows = [
        _split_row(2 * i + j, f"{label} {word}", label)
        for i, label in enumerate(LABELS)
        for j, word in enumerate(("opens", "closes"))
    ]
    path = tmp_path / "rows.jsonl"
    synthetic.write_jsonl(rows, path)
    assert train.split_only(tiny_config, path)["topics_without_a_train_row"] == 0


def test_t32_the_counts_see_a_text_on_both_sides() -> None:
    """Check a split that parts one text is counted as such."""
    texts = ["notice 1", "a shelter opens", "notice 1", "notice 2"]
    rows = [_split_row(i, text, "housing") for i, text in enumerate(texts)]
    assert data.split_counts(rows[:2], rows[2:]) == {
        "train": 2,
        "eval": 2,
        "rows_with_an_exact_repeat": 2,
        "rows_with_a_near_repeat": 3,
        "largest_group": 3,
        "eval_texts": 1,
        "eval_rows_exact_in_train": 1,
        "eval_rows_near_in_train": 2,
    }


# T-33: --show-sample.

SAMPLE_FIELDS = {
    "text",
    "label",
    "confidence",
    "probabilities",
    "threshold",
    "topics",
    "model_sha256",
}


def _sample_argv(config: Path, out: Path) -> list[str]:
    """Return the call that shows the sample record of the run in ``out``."""
    return ["--config", str(config), "--out", str(out), "--show-sample"]


def _score_file(out: Path, config: Path) -> None:
    """Write the one value of a run's score.json that --show-sample reads."""
    record = {"config_sha256": train.load_config(config)[1]}
    (out / "score.json").write_text(json.dumps(record), encoding="ascii")


def _tree(folder: Path) -> tuple[list[str], dict[str, str]]:
    """Return every name under ``folder`` and the hash of each file."""
    names = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*"))
    return names, train.file_hashes(folder)


def test_t33_a_finished_run_shows_the_sample_record(
    tiny_config: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check one JSON line from the run's checkpoint, the same twice, and no write."""
    out, other = tmp_path / "run", tmp_path / "other"
    record = _tiny_run(tiny_config, out)
    _tiny_run(tiny_config, other, train_seed=8)
    before = _tree(out)
    capsys.readouterr()
    lines = []
    for folder in (out, out, other):
        assert train.main(_sample_argv(tiny_config, folder)) == 0
        lines.append(capsys.readouterr().out)
    assert lines[0] == lines[1]
    assert lines[0].count("\n") == 1
    shown = json.loads(lines[0])
    assert set(shown) == SAMPLE_FIELDS
    assert shown["text"] == synthetic.SAMPLE_TEXT
    probabilities = shown["probabilities"]
    assert set(probabilities) == set(LABELS) and len(probabilities) == 13
    assert all(0.0 <= p <= 1.0 for p in probabilities.values())
    assert probabilities[shown["label"]] == max(probabilities.values())
    assert shown["confidence"] == probabilities[shown["label"]]
    assert shown["threshold"] == 0.5
    assert shown["topics"] == [t for t in LABELS if probabilities[t] >= 0.5]
    assert shown["model_sha256"] == record["checkpoint_files"]["model.safetensors"]
    assert json.loads(lines[2])["probabilities"] != probabilities
    assert _tree(out) == before


def test_t33_a_tie_goes_to_the_first_topic(
    tiny_config: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check a tie names the first topic, and a label stands with no topic reached."""
    checkpoint = tmp_path / "checkpoint"
    checkpoint.mkdir()
    (checkpoint / "model.safetensors").write_bytes(b"")
    _score_file(tmp_path, tiny_config)
    probs = [0.1] * len(LABELS)
    probs[2] = probs[5] = 0.4

    def no_weights(config: dict, folder: Path) -> tuple[torch.nn.Module, None]:
        return torch.nn.Identity(), None

    monkeypatch.setattr(train, "checkpoint_model", no_weights)
    monkeypatch.setattr(train, "predict", lambda *args: [probs])
    shown = train.show_sample(tiny_config, tmp_path)
    assert (shown["label"], shown["confidence"]) == (LABELS[2], 0.4)
    assert shown["topics"] == []


@pytest.mark.parametrize("made", [False, True], ids=["no_folder", "no_checkpoint"])
def test_t33_a_folder_without_a_checkpoint_is_refused(
    tiny_config: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], made: bool
) -> None:
    """Check exit 2 and one line, and nothing written, with no model to load."""
    out = tmp_path / "run"
    if made:
        out.mkdir()
    assert train.main(_sample_argv(tiny_config, out)) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("refused: no checkpoint model file: ")
    assert captured.err.count("\n") == 1
    assert out.exists() == made
    assert not made or not list(out.iterdir())


@pytest.mark.parametrize(
    "names",
    [(LABELS[1], LABELS[0], *LABELS[2:]), LABELS[:9]],
    ids=["two_swapped", "the_nine_of_v0"],
)
def test_t33_a_checkpoint_with_other_labels_is_refused(
    tiny_config: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    names: tuple[str, ...],
) -> None:
    """Check label ids that are not LABEL_IDS, in that order, are refused."""
    out = tmp_path / "run"
    _tiny_run(tiny_config, out)
    path = out / "checkpoint" / "config.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    saved["id2label"] = {str(i): name for i, name in enumerate(names)}
    saved["label2id"] = {name: i for i, name in enumerate(names)}
    path.write_text(json.dumps(saved), encoding="utf-8")
    capsys.readouterr()
    assert train.main(_sample_argv(tiny_config, out)) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    refusal = "refused: the checkpoint's label ids are not those of LABEL_IDS"
    assert captured.err.endswith(refusal + "\n")


@pytest.mark.parametrize(
    "extra",
    [["--data", "rows.jsonl"], ["--train-seed", "8"], ["--split-only"]],
    ids=["data", "train_seed", "split_only"],
)
def test_t33_show_sample_goes_with_config_and_out_only(
    tiny_config: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    extra: list[str],
) -> None:
    """Check another argument is refused before any file of the run is looked at."""
    out = tmp_path / "run"
    assert train.main([*_sample_argv(tiny_config, out), *extra]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "refused: --show-sample takes only --config and --out\n"
    assert not out.exists()


def test_t33_only_the_settings_file_of_the_run_is_taken(
    tiny_config: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check the run's file is taken with LF and with CRLF, and no other file is."""
    out, other = tmp_path / "run", tmp_path / "other.toml"
    _tiny_run(tiny_config, out)
    unix = tiny_config.read_bytes().replace(b"\r\n", b"\n")
    for same in (unix, unix.replace(b"\n", b"\r\n")):
        other.write_bytes(same)
        assert train.main(_sample_argv(other, out)) == 0
    capsys.readouterr()
    other.write_bytes(unix + b"# one line more\n")
    assert train.main(_sample_argv(other, out)) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "refused: the bytes of the settings file, other.toml, differ from those "
        "this run was trained with\n"
    )


@pytest.mark.parametrize("had", ["lf", "crlf"])
def test_t33_the_settings_are_compared_before_a_model_is_loaded(
    tiny_config: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    had: str,
) -> None:
    """Check the comparison on a made-up run, where no model file is needed."""
    loaded: list[Path] = []

    def no_weights(config: dict, folder: Path) -> tuple[torch.nn.Module, None]:
        loaded.append(folder)
        return torch.nn.Identity(), None

    monkeypatch.setattr(train, "checkpoint_model", no_weights)
    monkeypatch.setattr(train, "predict", lambda *args: [[0.1] * len(LABELS)])
    out = tmp_path / "run"
    (out / "checkpoint").mkdir(parents=True)
    (out / "checkpoint" / "model.safetensors").write_bytes(b"")
    unix = tiny_config.read_bytes().replace(b"\r\n", b"\n")
    crlf = unix.replace(b"\n", b"\r\n")
    trained, given = tmp_path / "trained.toml", tmp_path / "given.toml"
    trained.write_bytes(unix if had == "lf" else crlf)
    _score_file(out, trained)
    for same in (unix, crlf):
        given.write_bytes(same)
        assert train.main(_sample_argv(given, out)) == 0
    assert loaded == [out / "checkpoint"] * 2
    capsys.readouterr()
    given.write_bytes(unix + b"# one line more\n")
    assert train.main(_sample_argv(given, out)) == 2
    assert len(loaded) == 2  # refused before anything was loaded
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "refused: the bytes of the settings file, given.toml, differ from those "
        "this run was trained with\n"
    )


def test_t33_a_run_without_a_score_file_is_refused(
    tiny_config: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check exit 2 if nothing says which settings the run had."""
    out = tmp_path / "run"
    (out / "checkpoint").mkdir(parents=True)
    (out / "checkpoint" / "model.safetensors").write_bytes(b"")
    assert train.main(_sample_argv(tiny_config, out)) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("refused: no score file: ")


@pytest.mark.parametrize(
    "text", ["{}", "[]", "not json"], ids=["no_hash", "no_object", "no_json"]
)
def test_t33_a_score_file_without_the_hash_is_refused(
    tiny_config: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    """Check exit 2 and a message on the score file, not on the settings file."""
    out = tmp_path / "run"
    (out / "checkpoint").mkdir(parents=True)
    (out / "checkpoint" / "model.safetensors").write_bytes(b"")
    (out / "score.json").write_text(text, encoding="ascii")
    assert train.main(_sample_argv(tiny_config, out)) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("refused: no config_sha256 in the score file: ")


# T-34: a call on one element follows the thread count.


class _ModelAskedError(Exception):
    """End a run as soon as it asks for its model."""


@pytest.mark.parametrize("sample", [False, True], ids=["training", "show_sample"])
def test_t34_a_call_on_one_element_comes_before_the_model(
    tiny_config: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    sample: bool,
) -> None:
    """Check torch.exp on one element after the thread count, before any model."""
    calls: list[tuple[str, int]] = []
    set_threads, exp = torch.set_num_threads, torch.exp

    def seen_threads(number: int) -> None:
        calls.append(("threads", number))
        set_threads(number)

    def seen_exp(values: torch.Tensor) -> torch.Tensor:
        calls.append(("exp", values.numel()))
        return exp(values)

    def no_model(*args: object) -> None:
        raise _ModelAskedError

    monkeypatch.setattr(torch, "set_num_threads", seen_threads)
    monkeypatch.setattr(torch, "exp", seen_exp)
    monkeypatch.setattr(train, "checkpoint_model", no_model)
    out = tmp_path / "run"
    if sample:
        (out / "checkpoint").mkdir(parents=True)
        (out / "checkpoint" / "model.safetensors").write_bytes(b"")
        _score_file(out, tiny_config)
    with pytest.raises(_ModelAskedError):
        if sample:
            train.show_sample(tiny_config, out)
        else:
            train.run(tiny_config, out, model_factory=no_model)
    assert calls == [("threads", 1), ("exp", 1)]
