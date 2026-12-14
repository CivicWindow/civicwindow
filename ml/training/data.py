# Enforcement: ml/training/tests/test_train.py tests this file (T-2, T-3, T-11) under
# form F-T3; Ruff checks it in the python-checks job of CI.
"""Rows, targets and the eval split for the L116 scored fine-tune.

Pure Python, no torch. ``multi_hot`` turns a row's label ids into the float targets
of a multi-label model (P-2). ``split`` holds out a seeded eval set that keeps every
label (P-3). ``load_rows`` reads a ``--data`` JSONL file and checks each row (T-11).
"""

from __future__ import annotations

import importlib.util
import json
import random
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

TRAINING_DIR = Path(__file__).resolve().parent
ROW_KEYS = ("id", "text", "labels")


def _load_synthetic() -> ModuleType:
    """Import ml/training/synthetic.py by its path (as test_training_env.py does)."""
    spec = importlib.util.spec_from_file_location(
        "synthetic", TRAINING_DIR / "synthetic.py"
    )
    if spec is None or spec.loader is None:
        raise ImportError("cannot load ml/training/synthetic.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


synthetic = _load_synthetic()
LABEL_IDS: tuple[str, ...] = tuple(synthetic.LABEL_IDS)


def multi_hot(labels: Sequence[str]) -> list[float]:
    """Return a 0.0/1.0 vector over ``LABEL_IDS`` with 1.0 at each of ``labels``.

    An empty list, an unknown id or a repeated id raises ValueError: each would
    train on a wrong target without any error.
    """
    if not labels:
        raise ValueError("a row has no label")
    if len(set(labels)) != len(labels):
        raise ValueError(f"a label is repeated: {list(labels)}")
    unknown = [label for label in labels if label not in LABEL_IDS]
    if unknown:
        raise ValueError(f"unknown label ids: {unknown}")
    wanted = set(labels)
    return [1.0 if label in wanted else 0.0 for label in LABEL_IDS]


def split(
    rows: Sequence[dict[str, Any]], seed: int, eval_size: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return ``(train, eval)``: seeded, disjoint, all rows, every label in eval.

    ``random.Random(seed)`` shuffles the row positions. Walking ``LABEL_IDS`` in
    order, the first shuffled row that carries a label not yet in eval joins eval;
    then the next shuffled rows fill eval up to ``eval_size``. Both lists keep the
    input order. Raises ValueError when ``eval_size`` is smaller than the number of
    labels present or leaves no row for training.
    """
    if isinstance(eval_size, bool) or not isinstance(eval_size, int):
        raise TypeError("eval_size must be an int")
    present = [label for label in LABEL_IDS if any(label in r["labels"] for r in rows)]
    if eval_size < len(present):
        raise ValueError(f"eval_size {eval_size} is below the {len(present)} labels")
    if eval_size >= len(rows):
        raise ValueError("eval_size leaves no row for training")
    order = list(range(len(rows)))
    random.Random(seed).shuffle(order)
    held: list[int] = []
    covered: set[str] = set()
    for label in present:
        if label in covered:
            continue
        pick = next(i for i in order if i not in held and label in rows[i]["labels"])
        held.append(pick)
        covered.update(rows[pick]["labels"])
    for index in order:
        if len(held) >= eval_size:
            break
        if index not in held:
            held.append(index)
    held_set = set(held)
    train = [row for i, row in enumerate(rows) if i not in held_set]
    eval_rows = [row for i, row in enumerate(rows) if i in held_set]
    return train, eval_rows


def load_rows(path: Path) -> list[dict[str, Any]]:
    """Read a JSONL file of ``{"id", "text", "labels"}`` rows and check each row.

    A row that is not an object, lacks a key, or has a wrong type raises ValueError
    naming the line. ``multi_hot`` later refuses unknown labels.
    """
    rows: list[dict[str, Any]] = []
    with open(path, encoding="utf-8") as file:
        for number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"line {number}: a row must be an object")
            missing = [key for key in ROW_KEYS if key not in row]
            if missing:
                raise ValueError(f"line {number}: missing keys {missing}")
            labels = row["labels"]
            if not isinstance(row["id"], str) or not isinstance(row["text"], str):
                raise ValueError(f"line {number}: id and text must be strings")
            if not isinstance(labels, list) or not all(
                isinstance(label, str) for label in labels
            ):
                raise ValueError(f"line {number}: labels must be a list of strings")
            rows.append(row)
    if not rows:
        raise ValueError("the data file holds no row")
    return rows
