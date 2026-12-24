# Enforcement: ml/training/tests/test_train.py tests this file (T-1, T-5 to T-8b,
# T-10 to T-34); Ruff checks it in the python-checks job of CI.
# T-9, the real fine-tune, is a separate run, not a test. A CUDA device mismatch is
# shown only by the GPU smoke run, not by a CPU test.
"""Scored first fine-tune on the synthetic set.

    python train.py --config config_ft1.toml --out <new dir outside the clone>
    python train.py --config config_ft1.toml --out <dir> --data <rows.jsonl>
    python train.py --config config_ft1.toml --out <dir> --train-seed <n>
    python train.py --config config_ft1.toml --out <dir> --data <rows> --split-only
    python train.py --config config_ft1.toml --out <finished run> --show-sample

A plain torch loop: no Trainer and no accelerate, so the locked training environment
is unchanged. The model loads from the local copy in ``[model].source`` with
``local_files_only=True``; nothing is downloaded. Every write goes under ``--out``,
which must not exist yet and must lie outside the clone.
``--show-sample`` trains and writes nothing: its ``--out`` is the folder of a
finished run, whose ``checkpoint/`` it loads, and its ``--config`` has to be the
settings file of that run.

``[train].device`` is ``"auto"``, ``"cpu"`` or ``"cuda"``. It is resolved once, at
the start of the run, and the resolved device is passed down to every tensor site.
``"cuda"`` with no CUDA available is refused (exit 2); there is never a silent CPU
fallback. The first line the run prints names the resolved device.

Outputs under ``--out``: ``score.json`` (metrics, seeds, config sha256, data digest,
eval ids, model identity, versions, elapsed time, checkpoint size, repeat
tolerance), ``resources.json`` (device, precision, torch version, row counts, peak
VRAM; no id and no text), ``checkpoint/`` and ``run.log``. On the synthetic set the
score proves the loop works, not model quality. It is a validation score: its rows are
split off from the rows that the run is given. ``score.json`` also has the figures to
choose a threshold from, the score of one simple rule and the hash of each checkpoint
file.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import json
import random
import sys
import time
import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import torch
import transformers
from torch.utils.data import DataLoader

TRAINING_DIR = Path(__file__).resolve().parent
ML_DIR = TRAINING_DIR.parent
REPO_ROOT = ML_DIR.parent
# Two same-seed runs must match within this, per metric value.
REPEAT_TOLERANCE = 1e-6
# What the metrics are: the eval rows are split off from the rows the run is given.
SCORE_KIND = "validation"
# The thresholds of threshold_table in score.json.
TABLE_THRESHOLDS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
# The values [train].device may take.
DEVICES = ("auto", "cpu", "cuda")
CPU = torch.device("cpu")


def _load_sibling(name: str) -> ModuleType:
    """Import ml/training/<name>.py by its path (as test_training_env.py does)."""
    spec = importlib.util.spec_from_file_location(name, TRAINING_DIR / f"{name}.py")
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load ml/training/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


data = _load_sibling("data")
score = _load_sibling("score")
synthetic = data.synthetic
LABEL_IDS = data.LABEL_IDS
# The ids that v1 adds to the nine of v0; synthetic.py lists them last.
V1_ADDED = LABEL_IDS[9:]

# Every key the run reads, with its type. A missing key or wrong type is refused.
SCHEMA: dict[str, dict[str, type]] = {
    "model": {"id": str, "source": str, "class": str, "num_labels": int},
    "data": {"seed": int, "size": int, "eval_size": int},
    "train": {
        "seed": int,
        "epochs": int,
        "batch_size": int,
        "lr": float,
        "max_length": int,
        "threads": int,
        "device": str,
        "fp16": bool,
    },
    "score": {"threshold": float},
}

Tokenize = Callable[[list[str], int], dict[str, torch.Tensor]]
# A factory returns the model, a tokenize function, the tokenizer to save (or
# None) and the model identity block.
ModelFactory = Callable[
    [dict[str, Any]], tuple[torch.nn.Module, Tokenize, Any, dict[str, Any]]
]


class ConfigError(ValueError):
    """The config file lacks a key, has a wrong type or a wrong value."""


def _wrong_type(value: object, kind: type) -> bool:
    """Return True if ``value`` is not of ``kind``; a bool passes only for bool."""
    if kind is not bool and isinstance(value, bool):
        return True
    return not isinstance(value, kind)


def load_config(path: Path) -> tuple[dict[str, Any], str]:
    """Return the checked config and the sha256 of its bytes."""
    with open(path, "rb") as file:
        raw = file.read()
    config = tomllib.loads(raw.decode("utf-8"))
    for section, keys in SCHEMA.items():
        table = config.get(section)
        if not isinstance(table, dict):
            raise ConfigError(f"missing section [{section}]")
        for key, kind in keys.items():
            if key not in table:
                raise ConfigError(f"missing key {section}.{key}")
            if _wrong_type(table[key], kind):
                raise ConfigError(f"{section}.{key} must be {kind.__name__}")
    if config["model"]["num_labels"] != len(LABEL_IDS):
        raise ConfigError(f"model.num_labels must be {len(LABEL_IDS)}")
    if config["train"]["device"] not in DEVICES:
        raise ConfigError(f"train.device must be one of {', '.join(DEVICES)}")
    return config, hashlib.sha256(raw).hexdigest()


def resolve_device(name: str) -> torch.device:
    """Return the device for ``[train].device``; refuse cuda when it is missing.

    This is the only place that asks whether CUDA is available. ``"auto"`` picks
    cuda when it is available and the CPU otherwise. ``"cuda"`` with no CUDA raises
    ConfigError, which ``main`` turns into exit 2: never a silent CPU fallback.
    """
    if name not in DEVICES:
        raise ConfigError(f"train.device must be one of {', '.join(DEVICES)}")
    available = torch.cuda.is_available()
    if name == "cuda" and not available:
        raise ConfigError("train.device is cuda but CUDA is not available")
    if name == "cpu" or not available:
        return torch.device("cpu")
    return torch.device("cuda")


def check_out(out: Path) -> Path:
    """Return ``out`` resolved; refuse an existing path or one inside the clone."""
    resolved = out.resolve()
    if resolved.exists():
        raise FileExistsError(f"--out already exists: {resolved}")
    if resolved.is_relative_to(REPO_ROOT):
        raise ValueError("--out must lie outside the clone")
    if not resolved.parent.is_dir():
        raise FileNotFoundError(f"no parent dir for --out: {resolved.parent}")
    return resolved


def fix_seeds(seed: int, threads: int) -> dict[str, Any]:
    """Seed random, transformers and torch; force deterministic kernels."""
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise TypeError("seed must be an int")
    if isinstance(threads, bool) or not isinstance(threads, int) or threads < 1:
        raise ValueError("threads must be an int of 1 or more")
    random.seed(seed)
    transformers.set_seed(seed)
    torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(threads)
    # A call on one element, right after the thread count is set. Measured on one
    # computer: in 40 new processes without it one gave another first loss, in 40
    # with it none did. Which call goes wrong is not known.
    torch.exp(torch.zeros(1))
    return {
        "seed": seed,
        "threads": threads,
        "deterministic_algorithms": torch.are_deterministic_algorithms_enabled(),
    }


def loader_generator(seed: int) -> torch.Generator:
    """Return a torch.Generator for the DataLoader's shuffle, seeded on its own."""
    generator = torch.Generator()
    generator.manual_seed(seed)
    return generator


def file_hashes(root: Path, names: Sequence[str] | None = None) -> dict[str, str]:
    """Return the sha256 of each file under ``root`` (or of ``names``), by rel path."""
    paths = (
        sorted(p for p in root.rglob("*") if p.is_file())
        if names is None
        else [root / name for name in names]
    )
    hashes: dict[str, str] = {}
    for path in paths:
        digest = hashlib.sha256()
        with open(path, "rb") as file:
            for block in iter(lambda: file.read(1 << 20), b""):
                digest.update(block)
        hashes[path.relative_to(root).as_posix()] = digest.hexdigest()
    return hashes


def model_source(config: dict[str, Any]) -> Path:
    """Return ``[model].source`` resolved against ml/, not the working dir."""
    return (ML_DIR / config["model"]["source"]).resolve()


def _padded(tokenizer: Any) -> Tokenize:
    """Return the tokenize function of a run: padded and cut to ``max_length``."""

    def tokenize(texts: list[str], max_length: int) -> dict[str, torch.Tensor]:
        return tokenizer(
            texts,
            padding="max_length",
            truncation=True,
            max_length=max_length,
            return_tensors="pt",
        )

    return tokenize


def local_model(
    config: dict[str, Any],
) -> tuple[torch.nn.Module, Tokenize, Any, dict[str, Any]]:
    """Load tokenizer and model from the local copy; no download."""
    source = model_source(config)
    tokenizer = transformers.AutoTokenizer.from_pretrained(
        source, local_files_only=True
    )
    model_class = getattr(transformers, config["model"]["class"])
    model = model_class.from_pretrained(
        source,
        local_files_only=True,
        num_labels=len(LABEL_IDS),
        problem_type="multi_label_classification",
        id2label=dict(enumerate(LABEL_IDS)),
        label2id={label: i for i, label in enumerate(LABEL_IDS)},
    )

    identity = {
        "id": config["model"]["id"],
        "source_files": file_hashes(source),
        "weights_loaded": True,
    }
    return model, _padded(tokenizer), tokenizer, identity


def _targets(rows: Sequence[dict[str, Any]], device: torch.device) -> torch.Tensor:
    """Return the multi-hot float targets of ``rows``, built on ``device``."""
    return torch.tensor([data.multi_hot(r["labels"]) for r in rows], device=device)


def _move_inputs(
    inputs: dict[str, torch.Tensor], device: torch.device
) -> dict[str, torch.Tensor]:
    """Return the tokenized batch with every tensor on ``device``."""
    return {
        key: value.to(device) if isinstance(value, torch.Tensor) else value
        for key, value in inputs.items()
    }


def _autocast(fp16: bool) -> contextlib.AbstractContextManager[Any]:
    """Return a cuda fp16 autocast when ``fp16`` is set, else a no-op context."""
    if fp16:
        return torch.autocast(device_type="cuda", dtype=torch.float16)
    return contextlib.nullcontext()


def train_loop(
    model: torch.nn.Module,
    tokenize: Tokenize,
    rows: Sequence[dict[str, Any]],
    train_cfg: dict[str, Any],
    device: torch.device = CPU,
    fp16: bool = False,
) -> list[float]:
    """Train with AdamW and BCE-with-logits; return each step's loss.

    The loss is computed here from the logits, so the multi-label objective does
    not rest on the model class's ``problem_type`` handling.
    The inputs and the targets go to ``device``, the device the model is on.
    ``fp16`` (cuda only; the caller decides) turns on autocast and a GradScaler;
    when it is off, neither is built and the step is the plain fp32 step.
    """
    loss_fn = torch.nn.BCEWithLogitsLoss()
    optimizer = torch.optim.AdamW(model.parameters(), lr=train_cfg["lr"])
    scaler = torch.amp.GradScaler("cuda") if fp16 else None
    loader = DataLoader(
        list(range(len(rows))),
        batch_size=train_cfg["batch_size"],
        shuffle=True,
        generator=loader_generator(train_cfg["seed"]),
    )
    model.train()
    losses: list[float] = []
    for _ in range(train_cfg["epochs"]):
        for index_batch in loader:
            batch = [rows[i] for i in index_batch.tolist()]
            inputs = tokenize([r["text"] for r in batch], train_cfg["max_length"])
            inputs = _move_inputs(inputs, device)
            with _autocast(fp16):
                loss = loss_fn(model(**inputs).logits, _targets(batch, device))
            optimizer.zero_grad()
            if scaler is None:
                loss.backward()
                optimizer.step()
            else:
                scaler.scale(loss).backward()
                scaler.step(optimizer)
                scaler.update()
            losses.append(float(loss.detach()))
    return losses


@torch.no_grad()
def predict(
    model: torch.nn.Module,
    tokenize: Tokenize,
    rows: Sequence[dict[str, Any]],
    batch_size: int,
    max_length: int,
    device: torch.device = CPU,
    fp16: bool = False,
) -> list[list[float]]:
    """Return sigmoid probabilities for ``rows`` in input order.

    The inputs go to ``device``; the output comes back to the CPU as float32
    before ``.tolist()``, so the caller always gets plain Python floats.
    """
    model.eval()
    probs: list[list[float]] = []
    for start in range(0, len(rows), batch_size):
        batch = rows[start : start + batch_size]
        inputs = tokenize([r["text"] for r in batch], max_length)
        inputs = _move_inputs(inputs, device)
        with _autocast(fp16):
            logits = model(**inputs).logits
        probs.extend(torch.sigmoid(logits.float()).cpu().tolist())
    return probs


def most_frequent_topic(rows: Sequence[dict[str, Any]]) -> str:
    """Return the topic that most rows have; on a tie, the first one in LABEL_IDS."""
    return max(LABEL_IDS, key=lambda label: sum(label in r["labels"] for r in rows))


def _dir_bytes(path: Path) -> int:
    """Return the total size of the files under ``path``."""
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def _peak_vram(device: torch.device) -> int | None:
    """Return the peak bytes allocated on a cuda device, or None on the CPU."""
    if device.type != "cuda":
        return None
    return int(torch.cuda.max_memory_allocated(device))


def _write_json(path: Path, record: dict[str, Any]) -> None:
    """Write ``record`` to a new file at ``path`` (refusing an existing one)."""
    with open(path, "x", encoding="ascii") as file:
        json.dump(record, file, indent=2, sort_keys=True)
        file.write("\n")


def run(
    config_path: Path,
    out: Path,
    data_path: Path | None = None,
    model_factory: ModelFactory = local_model,
    train_seed: int | None = None,
) -> Path:
    """Run the fine-tune; write score.json, resources.json, checkpoint/ and run.log.

    Returns the path of score.json. ``data_path`` (``--data``) replaces the
    generator. ``model_factory`` is the seam the tests use to pass a tiny randomly
    initialised model (T-8). The device is resolved before any row is read or any
    model is built, so a cuda refusal leaves nothing behind. ``train_seed``
    (``--train-seed``) replaces ``[train].seed``. The split keeps ``[data].seed``, and
    ``config_sha256`` is still the sha256 of the file.
    """
    started = time.monotonic()
    log: list[str] = []
    config, config_sha = load_config(config_path)
    if train_seed is not None:
        config["train"]["seed"] = train_seed
    out_dir = check_out(out)
    requested = config["train"]["device"]
    device = resolve_device(requested)
    fp16 = config["train"]["fp16"] and device.type == "cuda"
    precision = "fp16" if fp16 else "fp32"
    device_line = f"device: {device.type} (requested {requested}), {precision}"
    print(device_line, flush=True)
    log.append(device_line)
    seeds = fix_seeds(config["train"]["seed"], config["train"]["threads"])
    if data_path is None:
        rows = synthetic.generate(config["data"]["seed"], config["data"]["size"])
        log.append(f"data: generator, {len(rows)} rows")
    else:
        rows = data.load_rows(data_path)
        log.append(f"data: --data file, {len(rows)} rows")
        used = {label for row in rows for label in row["labels"]}
        if not used & set(V1_ADDED):
            raise ValueError("--data: no row has one of the four topics that v1 adds")
    train_rows, eval_rows = data.split(
        rows, config["data"]["seed"], config["data"]["eval_size"]
    )
    model, tokenize, tokenizer, identity = model_factory(config)
    model.to(device)
    losses = train_loop(model, tokenize, train_rows, config["train"], device, fp16)
    log.append(f"train: {len(train_rows)} rows, {len(losses)} steps")
    probs = predict(
        model,
        tokenize,
        eval_rows,
        config["train"]["batch_size"],
        config["train"]["max_length"],
        device,
        fp16,
    )
    targets = [data.multi_hot(r["labels"]) for r in eval_rows]
    threshold = config["score"]["threshold"]
    metrics = score.score(targets, probs, threshold, labels=LABEL_IDS)
    # The simple rule beside the model: always the most frequent training topic.
    common = most_frequent_topic(train_rows)
    always_common = [data.multi_hot([common]) for _ in eval_rows]
    baseline = score.score(targets, always_common, threshold, labels=LABEL_IDS)
    log.append(f"eval: {len(eval_rows)} rows, macro_f1 {metrics['macro_f1']:.6f}")
    out_dir.mkdir()
    checkpoint = out_dir / "checkpoint"
    model.save_pretrained(checkpoint)  # type: ignore[operator]
    if tokenizer is not None:
        tokenizer.save_pretrained(checkpoint)
    record = {
        "score_kind": SCORE_KIND,
        "metrics": metrics,
        "threshold_table": score.threshold_table(
            targets, probs, TABLE_THRESHOLDS, labels=LABEL_IDS
        ),
        "baseline": {"always": common, "metrics": baseline},
        "eval_rows_per_topic": {
            label: sum(label in row["labels"] for row in eval_rows)
            for label in LABEL_IDS
        },
        "threshold": config["score"]["threshold"],
        "repeat_tolerance": REPEAT_TOLERANCE,
        "seeds": {**seeds, "data_seed": config["data"]["seed"]},
        "config_sha256": config_sha,
        "data_digest": synthetic.digest(rows),
        "data_source": "generator" if data_path is None else "file",
        "eval_ids": [r["id"] for r in eval_rows],
        "train_rows": len(train_rows),
        "step_losses": losses,
        "model_identity": identity,
        "versions": {
            "python": sys.version.split()[0],
            "torch": torch.__version__,
            "transformers": transformers.__version__,
        },
        "checkpoint_bytes": _dir_bytes(checkpoint),
        "checkpoint_files": file_hashes(checkpoint),
        "elapsed_s": round(time.monotonic() - started, 3),
    }
    score_path = out_dir / "score.json"
    _write_json(score_path, record)
    # Counts and versions only: no record id, no text and no path.
    resources = {
        "device": device.type,
        "device_requested": requested,
        "precision": precision,
        "torch": torch.__version__,
        "rows": {
            "read": len(rows),
            "train": len(train_rows),
            "eval": len(eval_rows),
        },
        "peak_vram_bytes": _peak_vram(device),
    }
    _write_json(out_dir / "resources.json", resources)
    with open(out_dir / "run.log", "x", encoding="ascii") as file:
        file.write("\n".join(log) + "\n")
    return score_path


def split_only(config_path: Path, data_path: Path | None = None) -> dict[str, int]:
    """Return counts on the split that ``run`` would use; train and write nothing."""
    config, _ = load_config(config_path)
    table = config["data"]
    if data_path is None:
        rows = synthetic.generate(table["seed"], table["size"])
    else:
        rows = data.load_rows(data_path)
    train_rows, eval_rows = data.split(rows, table["seed"], table["eval_size"])
    counts = data.split_counts(train_rows, eval_rows)
    # Counted here, not in split_counts: ml/evaluation calls that one with rows that
    # have no labels.
    trained = {label for row in train_rows for label in row["labels"]}
    counts["topics_without_a_train_row"] = len(set(LABEL_IDS) - trained)
    return counts


def checkpoint_model(
    config: dict[str, Any], checkpoint: Path
) -> tuple[torch.nn.Module, Tokenize]:
    """Load model and tokenizer from a run's ``checkpoint/``; no download.

    The label names are the checkpoint's own: they are checked before any weight is
    read, and none is handed in.
    """
    saved = transformers.AutoConfig.from_pretrained(checkpoint, local_files_only=True)
    names = {int(key): value for key, value in saved.id2label.items()}
    if names != dict(enumerate(LABEL_IDS)):
        raise ValueError("the checkpoint's label ids are not those of LABEL_IDS")
    tokenizer = transformers.AutoTokenizer.from_pretrained(
        checkpoint, local_files_only=True
    )
    model_class = getattr(transformers, config["model"]["class"])
    model = model_class.from_pretrained(checkpoint, local_files_only=True)
    return model, _padded(tokenizer)


def settings_of_run(score_file: Path) -> str:
    """Return the ``config_sha256`` of a run's score.json; refuse a file without it."""
    if not score_file.is_file():
        raise FileNotFoundError(f"no score file: {score_file}")
    try:
        record = json.loads(score_file.read_bytes())
    except ValueError:
        record = None
    found = record.get("config_sha256") if isinstance(record, dict) else None
    if not isinstance(found, str):
        raise ValueError(f"no config_sha256 in the score file: {score_file}")
    return found


def same_settings(config_path: Path, wanted: str) -> bool:
    """Return True if ``wanted`` is the file's sha256, also with other line ends.

    ``config_sha256`` is made from the file's bytes, and git may write one committed
    file with LF in one clone and with CRLF in another.
    """
    raw = config_path.read_bytes()
    unix = raw.replace(b"\r\n", b"\n")
    forms = (raw, unix, unix.replace(b"\n", b"\r\n"))
    return wanted in {hashlib.sha256(form).hexdigest() for form in forms}


def show_sample(config_path: Path, out: Path) -> dict[str, Any]:
    """Return what the checkpoint of a finished run says on one made-up record.

    ``out`` is that run's ``--out``, and ``config_path`` has to be its settings file.
    Nothing is trained and nothing is written.
    ``label`` is the topic with the highest probability, on a tie the first one in
    LABEL_IDS, and ``confidence`` is that probability. ``topics`` are those at or
    above the threshold, and there may be none. The result shows that the checkpoint
    works, not how good the model is.
    """
    config, _ = load_config(config_path)
    train_cfg = config["train"]
    checkpoint = out / "checkpoint"
    model_file = checkpoint / "model.safetensors"
    if not model_file.is_file():
        raise FileNotFoundError(f"no checkpoint model file: {model_file}")
    if not same_settings(config_path, settings_of_run(out / "score.json")):
        raise ValueError(
            f"the bytes of the settings file, {config_path.name}, differ from those "
            "this run was trained with"
        )
    device = resolve_device(train_cfg["device"])
    fp16 = train_cfg["fp16"] and device.type == "cuda"
    fix_seeds(train_cfg["seed"], train_cfg["threads"])
    model, tokenize = checkpoint_model(config, checkpoint)
    model.to(device)
    rows = [{"text": synthetic.SAMPLE_TEXT}]
    probs = predict(model, tokenize, rows, 1, train_cfg["max_length"], device, fp16)[0]
    threshold = config["score"]["threshold"]
    by_topic = dict(zip(LABEL_IDS, probs, strict=True))
    top = max(LABEL_IDS, key=by_topic.__getitem__)
    model_sha = file_hashes(checkpoint, [model_file.name])[model_file.name]
    return {
        "text": synthetic.SAMPLE_TEXT,
        "label": top,
        "confidence": by_topic[top],
        "probabilities": by_topic,
        "threshold": threshold,
        "topics": [label for label in LABEL_IDS if by_topic[label] >= threshold],
        "model_sha256": model_sha,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the arguments, run the fine-tune and return the exit code."""
    parser = argparse.ArgumentParser(description="Scored first fine-tune")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--data", type=Path, default=None)
    parser.add_argument("--train-seed", type=int, default=None)
    parser.add_argument("--split-only", action="store_true")
    parser.add_argument("--show-sample", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.show_sample:
            if args.split_only or args.data is not None or args.train_seed is not None:
                raise ValueError("--show-sample takes only --config and --out")
            print(json.dumps(show_sample(args.config, args.out), sort_keys=True))
            return 0
        if args.split_only:
            print(json.dumps(split_only(args.config, args.data), sort_keys=True))
            return 0
        score_path = run(args.config, args.out, args.data, train_seed=args.train_seed)
    except (ConfigError, FileExistsError, FileNotFoundError, ValueError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    print(score_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
