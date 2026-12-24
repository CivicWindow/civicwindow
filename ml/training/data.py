# Enforcement: ml/training/tests/test_train.py tests this file (T-2, T-3, T-11, T-31
# and T-32) under form F-T3; Ruff checks it in the python-checks job of CI.
"""Rows, targets and the eval split for the scored fine-tune.

Pure Python, no torch. ``multi_hot`` turns a row's label ids into the float targets
of a multi-label model. ``split`` holds out a seeded eval set that keeps every
label and never parts rows whose texts repeat or nearly repeat; ``split_counts``
checks that. ``load_rows`` reads a ``--data`` JSONL file and checks each row (T-11).
"""

from __future__ import annotations

import importlib.util
import json
import random
import re
import sys
from collections import Counter
from collections.abc import Callable, Sequence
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


def _load_held_out_split() -> ModuleType:
    """Import ml/labelling/held_out_split.py once, by its path, under one name.

    What the held-out split calls equal has to be equal here too.
    """
    name = "ml.labelling.held_out_split"
    if name in sys.modules:
        return sys.modules[name]
    path = TRAINING_DIR.parent / "labelling" / "held_out_split.py"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError("cannot load ml/labelling/held_out_split.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


simplify: Callable[[str], str] = _load_held_out_split().simplify
# A number, also as 1st or 2nd: simplify leaves "0", "0st", "0nd", "0rd" or "0th".
NUMBER = re.compile("0(st|nd|rd|th)?")
# A month, in full or in short: in a text it stands for a date.
MONTH = re.compile(
    "jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?"
    "|sept?(ember)?|oct(ober)?|nov(ember)?|dec(ember)?"
)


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


def near_key(text: str) -> str:
    """Return the simplified text without its numbers and months.

    Texts that differ only in numbers (also as 1st or 2nd) or in the names of months
    have one key. A text of nothing else keeps its months and a 0 for each number,
    and one of signs only stays as it is.
    """
    simple = " ".join("0" if NUMBER.fullmatch(w) else w for w in simplify(text).split())
    words = [w for w in simple.split() if w != "0" and not MONTH.fullmatch(w)]
    return " ".join(words) or simple or text


def near(one: str, two: str) -> bool:
    """Return True if two keys are equal or one letter apart."""
    if len(one) > len(two):
        one, two = two, one
    if len(two) - len(one) > 1:
        return False
    at = 0
    while at < len(one) and one[at] == two[at]:
        at += 1
    rest = at if len(one) < len(two) else at + 1
    return one[rest:] == two[at + 1 :]


def text_groups(rows: Sequence[dict[str, Any]]) -> list[list[int]]:
    """Return for each row the positions of the rows whose texts repeat with it.

    Rows belong together if their keys are ``near``, also by way of a third row.
    Every pair is compared, so this is for some thousand rows at most.
    """
    keys = [near_key(row["text"]) for row in rows]
    groups = [[index] for index in range(len(rows))]
    for two in range(len(rows)):
        for one in range(two):
            if groups[one] is not groups[two] and near(keys[one], keys[two]):
                moved = groups[two]
                groups[one].extend(moved)
                for index in moved:
                    groups[index] = groups[one]
    return groups


def split_counts(
    train: Sequence[dict[str, Any]], eval_rows: Sequence[dict[str, Any]]
) -> dict[str, int]:
    """Return counts on a split, with no id and no text.

    The two counts that end in ``_in_train`` are 0 when no repeated text is parted.
    """
    rows = [*train, *eval_rows]
    seen = Counter(row["text"] for row in rows)
    groups = text_groups(rows)
    texts = {row["text"] for row in train}
    keys = [near_key(row["text"]) for row in train]
    found = [near_key(row["text"]) for row in eval_rows]
    near_rows = sum(any(near(key, other) for other in keys) for key in found)
    return {
        "train": len(train),
        "eval": len(eval_rows),
        "rows_with_an_exact_repeat": sum(seen[row["text"]] > 1 for row in rows),
        "rows_with_a_near_repeat": sum(len(group) > 1 for group in groups),
        "largest_group": max(len(group) for group in groups),
        "eval_texts": len({min(group) for group in groups[len(train) :]}),
        "eval_rows_exact_in_train": sum(row["text"] in texts for row in eval_rows),
        "eval_rows_near_in_train": near_rows,
    }


def split(
    rows: Sequence[dict[str, Any]], seed: int, eval_size: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return ``(train, eval)``: seeded, disjoint, all rows, every label in eval.

    Rows whose texts repeat or nearly repeat (``text_groups``) stay together: they
    join eval as one group or not at all. ``random.Random(seed)`` shuffles the row
    positions. Walking ``LABEL_IDS`` in order, each label not yet in eval takes the
    first shuffled row that carries it and whose group fits, with a place kept for
    each label still missing; then the next shuffled rows bring their groups, if they
    fit, until eval has ``eval_size`` rows. With no repeated text that is a draw row
    by row. Both lists keep the input order. Raises ValueError when ``eval_size`` is
    smaller than the number of labels present, leaves no row for training, or can't
    be met with whole groups.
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
    groups = text_groups(rows)
    held: set[int] = set()
    missing = set(present)
    for label in present:
        if label not in missing:
            continue
        for index in order:
            brings = {name for i in groups[index] for name in rows[i]["labels"]}
            needed = len(held) + len(groups[index]) + len(missing - brings)
            if label in rows[index]["labels"] and needed <= eval_size:
                break
        else:
            raise ValueError(f"eval_size {eval_size} has no room for each label")
        held.update(groups[index])
        missing -= brings
    for index in order:
        if index not in held and len(held) + len(groups[index]) <= eval_size:
            held.update(groups[index])
    if len(held) < eval_size:
        raise ValueError(f"only {len(held)} of {eval_size} eval rows fit")
    train = [row for i, row in enumerate(rows) if i not in held]
    eval_rows = [row for i, row in enumerate(rows) if i in held]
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
