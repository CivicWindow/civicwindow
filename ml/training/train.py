# Enforcement: ml/training/tests/test_train.py tests this file (T-1, T-5 to T-8b,
# T-10, T-11) under form F-T3; Ruff checks it in the python-checks job of CI. T-9,
# the real fine-tune, is a phase C run, not a test.
"""L116 scored first fine-tune on the synthetic set.

    python train.py --config config_ft1.toml --out <new dir outside the clone>
    python train.py --config config_ft1.toml --out <dir> --data <rows.jsonl>

A plain torch loop: no Trainer and no accelerate, so the L116a lock is unchanged.
The model loads from the local copy in ``[model].source`` with
``local_files_only=True``; nothing is downloaded. Every write goes under ``--out``,
which must not exist yet and must lie outside the clone.

Outputs under ``--out``: ``score.json`` (metrics, seeds, config sha256, data digest,
eval ids, model identity, versions, elapsed time, checkpoint size, repeat
tolerance), ``checkpoint/`` and ``run.log``. On the synthetic set the score proves
the loop works, not model quality.
"""

from __future__ import annotations

import argparse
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
# AC 2: two same-seed runs must match within this, per metric value.
REPEAT_TOLERANCE = 1e-6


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

# P-7: every key the run reads, with its type. A missing key or wrong type is refused.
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
    },
    "score": {"threshold": float},
}

Tokenize = Callable[[list[str], int], dict[str, torch.Tensor]]
# A factory returns the model, a tokenize function, the tokenizer to save (or
# None) and the model identity block (AC 3).
ModelFactory = Callable[
    [dict[str, Any]], tuple[torch.nn.Module, Tokenize, Any, dict[str, Any]]
]


class ConfigError(ValueError):
    """The config file lacks a key, has a wrong type or a wrong value."""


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
            value = table[key]
            if isinstance(value, bool) or not isinstance(value, kind):
                raise ConfigError(f"{section}.{key} must be {kind.__name__}")
    if config["model"]["num_labels"] != len(LABEL_IDS):
        raise ConfigError(f"model.num_labels must be {len(LABEL_IDS)}")
    return config, hashlib.sha256(raw).hexdigest()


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
    """Seed random, transformers and torch; force deterministic kernels (P-5)."""
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise TypeError("seed must be an int")
    if isinstance(threads, bool) or not isinstance(threads, int) or threads < 1:
        raise ValueError("threads must be an int of 1 or more")
    random.seed(seed)
    transformers.set_seed(seed)
    torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(threads)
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
    """Return ``[model].source`` resolved against ml/, not the working dir (N-1)."""
    return (ML_DIR / config["model"]["source"]).resolve()


def local_model(
    config: dict[str, Any],
) -> tuple[torch.nn.Module, Tokenize, Any, dict[str, Any]]:
    """Load tokenizer and model from the local copy; no download (P-2)."""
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

    def tokenize(texts: list[str], max_length: int) -> dict[str, torch.Tensor]:
        return tokenizer(
            texts,
            padding="max_length",
            truncation=True,
            max_length=max_length,
            return_tensors="pt",
        )

    identity = {
        "id": config["model"]["id"],
        "source_files": file_hashes(source),
        "weights_loaded": True,
    }
    return model, tokenize, tokenizer, identity


def _targets(rows: Sequence[dict[str, Any]]) -> torch.Tensor:
    """Return the multi-hot float targets of ``rows`` (P-2)."""
    return torch.tensor([data.multi_hot(r["labels"]) for r in rows])


def train_loop(
    model: torch.nn.Module,
    tokenize: Tokenize,
    rows: Sequence[dict[str, Any]],
    train_cfg: dict[str, Any],
) -> list[float]:
    """Train with AdamW and BCE-with-logits; return each step's loss (P-1, P-2).

    The loss is computed here from the logits, so the multi-label objective does
    not rest on the model class's ``problem_type`` handling (R-7, unread lock).
    """
    loss_fn = torch.nn.BCEWithLogitsLoss()
    optimizer = torch.optim.AdamW(model.parameters(), lr=train_cfg["lr"])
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
            loss = loss_fn(model(**inputs).logits, _targets(batch))
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            losses.append(float(loss.detach()))
    return losses


@torch.no_grad()
def predict(
    model: torch.nn.Module,
    tokenize: Tokenize,
    rows: Sequence[dict[str, Any]],
    batch_size: int,
    max_length: int,
) -> list[list[float]]:
    """Return sigmoid probabilities for ``rows`` in input order."""
    model.eval()
    probs: list[list[float]] = []
    for start in range(0, len(rows), batch_size):
        batch = rows[start : start + batch_size]
        inputs = tokenize([r["text"] for r in batch], max_length)
        probs.extend(torch.sigmoid(model(**inputs).logits).tolist())
    return probs


def _dir_bytes(path: Path) -> int:
    """Return the total size of the files under ``path``."""
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def run(
    config_path: Path,
    out: Path,
    data_path: Path | None = None,
    model_factory: ModelFactory = local_model,
) -> Path:
    """Run the fine-tune; write score.json, checkpoint/ and run.log; return score.json.

    ``data_path`` (``--data``) replaces the generator. ``model_factory`` is the seam
    the tests use to pass a tiny randomly initialised model (T-8).
    """
    started = time.monotonic()
    log: list[str] = []
    config, config_sha = load_config(config_path)
    out_dir = check_out(out)
    seeds = fix_seeds(config["train"]["seed"], config["train"]["threads"])
    if data_path is None:
        rows = synthetic.generate(config["data"]["seed"], config["data"]["size"])
        log.append(f"data: generator, {len(rows)} rows")
    else:
        rows = data.load_rows(data_path)
        log.append(f"data: --data file, {len(rows)} rows")
    train_rows, eval_rows = data.split(
        rows, config["data"]["seed"], config["data"]["eval_size"]
    )
    model, tokenize, tokenizer, identity = model_factory(config)
    losses = train_loop(model, tokenize, train_rows, config["train"])
    log.append(f"train: {len(train_rows)} rows, {len(losses)} steps")
    probs = predict(
        model,
        tokenize,
        eval_rows,
        config["train"]["batch_size"],
        config["train"]["max_length"],
    )
    metrics = score.score(
        [data.multi_hot(r["labels"]) for r in eval_rows],
        probs,
        config["score"]["threshold"],
        labels=LABEL_IDS,
    )
    log.append(f"eval: {len(eval_rows)} rows, macro_f1 {metrics['macro_f1']:.6f}")
    out_dir.mkdir()
    checkpoint = out_dir / "checkpoint"
    model.save_pretrained(checkpoint)  # type: ignore[operator]
    if tokenizer is not None:
        tokenizer.save_pretrained(checkpoint)
    record = {
        "metrics": metrics,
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
        "elapsed_s": round(time.monotonic() - started, 3),
    }
    score_path = out_dir / "score.json"
    with open(score_path, "x", encoding="ascii") as file:
        json.dump(record, file, indent=2, sort_keys=True)
        file.write("\n")
    with open(out_dir / "run.log", "x", encoding="ascii") as file:
        file.write("\n".join(log) + "\n")
    return score_path


def main(argv: Sequence[str] | None = None) -> int:
    """Parse ``--config`` and ``--out`` (both required) and ``--data``, then run."""
    parser = argparse.ArgumentParser(description="L116 scored first fine-tune")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--data", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        score_path = run(args.config, args.out, args.data)
    except (ConfigError, FileExistsError, FileNotFoundError, ValueError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    print(score_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
