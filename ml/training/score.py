# Enforcement: ml/training/tests/test_train.py tests this file (T-4, T-8b) under
# form F-T3; Ruff checks it in the python-checks job of CI.
"""Pure-Python multi-label scores for the scored fine-tune.

No scikit-learn, so the lock stays as it was pinned. ``score`` gives per-topic
precision, recall and F1, micro F1 and macro F1 for one set of rows.
``threshold_table`` gives the figures that a threshold is chosen from. ``compare``
checks two metrics blocks against the repeat tolerance.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any


def _ratio(numerator: int, denominator: int) -> float:
    """Return numerator / denominator, or 0.0 when the denominator is 0."""
    return 0.0 if denominator == 0 else numerator / denominator


def score(
    y_true: Sequence[Sequence[float]],
    y_prob: Sequence[Sequence[float]],
    threshold: float,
    labels: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Score multi-label predictions against 0/1 targets.

    A probability at or above ``threshold`` counts as a positive. Each value whose
    denominator is 0 is 0.0: precision with no predicted positive, recall with no
    true positive in the targets, F1 with neither. Macro F1 is the mean of the
    per-topic F1 over every topic, including one scored 0.0 this way.

    ``labels`` names the topics (default "0", "1", ...). Returns ``per_topic``
    (precision, recall, f1 per topic), ``micro_f1``, ``macro_f1`` and ``eval_rows``.
    A shape mismatch, an empty input, a target not 0 or 1, or a threshold outside
    (0, 1) raises ValueError.
    """
    if not 0.0 < threshold < 1.0:
        raise ValueError("threshold must be between 0 and 1, exclusive")
    if not y_true or len(y_true) != len(y_prob):
        raise ValueError("y_true and y_prob must be non-empty and of equal length")
    width = len(y_true[0])
    names = [str(j) for j in range(width)] if labels is None else list(labels)
    if len(names) != width:
        raise ValueError("labels must name every column")
    tp = [0] * width
    fp = [0] * width
    fn = [0] * width
    for row_t, row_p in zip(y_true, y_prob, strict=True):
        if len(row_t) != width or len(row_p) != width:
            raise ValueError("every row must have one value per topic")
        for j in range(width):
            if row_t[j] not in (0, 1):
                raise ValueError("targets must be 0 or 1")
            truth = int(row_t[j])
            guess = 1 if row_p[j] >= threshold else 0
            tp[j] += truth & guess
            fp[j] += (1 - truth) & guess
            fn[j] += truth & (1 - guess)
    per_topic = {
        names[j]: {
            "precision": _ratio(tp[j], tp[j] + fp[j]),
            "recall": _ratio(tp[j], tp[j] + fn[j]),
            "f1": _ratio(2 * tp[j], 2 * tp[j] + fp[j] + fn[j]),
        }
        for j in range(width)
    }
    return {
        "per_topic": per_topic,
        "micro_f1": _ratio(2 * sum(tp), 2 * sum(tp) + sum(fp) + sum(fn)),
        "macro_f1": sum(t["f1"] for t in per_topic.values()) / width,
        "eval_rows": len(y_true),
    }


def threshold_table(
    y_true: Sequence[Sequence[float]],
    y_prob: Sequence[Sequence[float]],
    thresholds: Sequence[float],
    labels: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Return the figures that a threshold is chosen from, one entry for each.

    An entry has the metrics of ``score`` at its threshold. A result is one row with
    one topic. Over all results an entry also has ``micro_precision``,
    ``micro_recall`` and ``share_below``, the share with a probability below the
    threshold. ``rows_without_topic`` counts the rows with every topic below it.
    """
    table: list[dict[str, Any]] = []
    for threshold in thresholds:
        metrics = score(y_true, y_prob, threshold, labels)
        results = [
            (int(truth), prob >= threshold)
            for row_t, row_p in zip(y_true, y_prob, strict=True)
            for truth, prob in zip(row_t, row_p, strict=True)
        ]
        shown = sum(above for _, above in results)
        hits = sum(truth for truth, above in results if above)
        table.append(
            {
                "threshold": threshold,
                "metrics": metrics,
                "micro_precision": _ratio(hits, shown),
                "micro_recall": _ratio(hits, sum(truth for truth, _ in results)),
                "share_below": _ratio(len(results) - shown, len(results)),
                "rows_without_topic": sum(max(row) < threshold for row in y_prob),
            }
        )
    return table


def _flatten(block: Mapping[str, Any], prefix: str = "") -> dict[str, float]:
    """Return every number in a nested metrics block, keyed by its dotted path."""
    flat: dict[str, float] = {}
    for key, value in block.items():
        path = f"{prefix}{key}"
        if isinstance(value, Mapping):
            flat.update(_flatten(value, f"{path}."))
        else:
            flat[path] = float(value)
    return flat


def compare(
    first: Mapping[str, Any], second: Mapping[str, Any], tolerance: float
) -> list[str]:
    """Return each value that differs by more than ``tolerance`` (absolute), or []."""
    a, b = _flatten(first), _flatten(second)
    if a.keys() != b.keys():
        return [f"keys differ: {sorted(a.keys() ^ b.keys())}"]
    return [
        f"{key}: {a[key]!r} vs {b[key]!r}"
        for key in sorted(a)
        if abs(a[key] - b[key]) > tolerance
    ]
