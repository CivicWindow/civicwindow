# Enforcement: ml/training/tests/test_training_env.py tests this file and Ruff
# checks it, both in the python-checks job of CI; review is the check until then.
"""Synthetic labelled set for the training environment.

Every text is built from the fixed word lists in this module, so no real record is
read or quoted. The module reads no file. ``generate`` returns rows in memory, and
``write_jsonl`` writes only to the path its caller passes; there is no default path.
The same seed and size give byte-identical output.

Run (in WSL, with --out outside the clone)::

    python training/synthetic.py --seed 1116 --size 90 --out <path outside the clone>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

# The thirteen topic ids of taxonomy v1 (ml/taxonomy/civic-topics-v1.md): the nine of
# v0, then the four that v1 adds. A taxonomy change is a new version of this list.
LABEL_IDS: tuple[str, ...] = (
    "housing",
    "zoning",
    "transportation",
    "utilities",
    "taxes",
    "schools",
    "public_space",
    "development",
    "local_services",
    "government_elections",
    "courts_justice",
    "health",
    "business_work",
)

# Invented cue words, one short list per label. None is taken from a record.
CUE_WORDS: dict[str, tuple[str, ...]] = {
    "housing": ("rent", "tenant", "shelter", "apartment", "homes"),
    "zoning": ("rezoning", "variance", "density", "setback", "land use"),
    "transportation": ("bus", "sidewalk", "bike lane", "parking", "crosswalk"),
    "utilities": ("water main", "sewer", "stormwater", "broadband", "trash pickup"),
    "taxes": ("levy", "assessment", "tax rate", "fee", "bond measure"),
    "schools": ("classroom", "school board", "enrollment", "calendar", "teachers"),
    "public_space": ("park", "plaza", "library", "playground", "mural"),
    "development": ("site plan", "subdivision", "demolition", "tower", "hearing"),
    "local_services": (
        "fire station",
        "animal care",
        "help line",
        "license",
        "ambulance",
    ),
    "government_elections": (
        "ballot",
        "polling place",
        "precinct",
        "recount",
        "charter",
    ),
    "courts_justice": ("courthouse", "judge", "jury", "probation", "public defender"),
    "health": ("clinic", "vaccine", "mental health", "nursing", "disease"),
    "business_work": ("small business", "wages", "vendor", "workforce", "hiring"),
}

FILLER_WORDS: tuple[str, ...] = (
    "the",
    "council",
    "will",
    "review",
    "a",
    "proposal",
    "on",
    "for",
    "next",
    "meeting",
    "about",
    "and",
    "residents",
    "may",
    "comment",
)

SECOND_LABEL_RATE = 0.2
CUES_PER_LABEL = 3
FILLER_PER_TEXT = 6
# One made-up record for train.py --show-sample, in words of the lists above: no real
# record is read or quoted.
SAMPLE_TEXT = "the council will review a proposal on rent and parking"


def generate(seed: int, size: int) -> list[dict[str, object]]:
    """Return ``size`` synthetic rows drawn with ``random.Random(seed)``.

    Row ``i`` always carries label ``LABEL_IDS[i % 13]``, so every label appears once
    ``size`` is 13 or more. One row in five, on average, carries a second label.
    """
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise TypeError("seed must be an int")
    if isinstance(size, bool) or not isinstance(size, int) or size < 0:
        raise ValueError("size must be a non-negative int")
    rng = random.Random(seed)
    rows: list[dict[str, object]] = []
    for index in range(size):
        primary = LABEL_IDS[index % len(LABEL_IDS)]
        labels = [primary]
        if rng.random() < SECOND_LABEL_RATE:
            labels.append(
                rng.choice([label for label in LABEL_IDS if label != primary])
            )
        words = [
            rng.choice(CUE_WORDS[label])
            for label in labels
            for _ in range(CUES_PER_LABEL)
        ]
        words += [rng.choice(FILLER_WORDS) for _ in range(FILLER_PER_TEXT)]
        rng.shuffle(words)
        rows.append(
            {
                "id": f"syn-{index:06d}",
                "text": " ".join(words),
                "labels": sorted(labels),
            }
        )
    return rows


def to_jsonl(rows: list[dict[str, object]]) -> bytes:
    """Encode rows as JSON Lines with sorted keys and ASCII output, one row a line."""
    lines = (
        json.dumps(row, sort_keys=True, ensure_ascii=True, separators=(",", ":")) + "\n"
        for row in rows
    )
    return "".join(lines).encode("ascii")


def digest(rows: list[dict[str, object]]) -> str:
    """Return the sha256 of the rows' JSON Lines bytes."""
    return hashlib.sha256(to_jsonl(rows)).hexdigest()


def write_jsonl(rows: list[dict[str, object]], out: Path) -> str:
    """Write the rows to ``out``, a new file, and return its sha256.

    An existing file is refused (mode ``xb``), so a run never overwrites an earlier one.
    """
    data = to_jsonl(rows)
    with open(out, "xb") as file:
        file.write(data)
    return hashlib.sha256(data).hexdigest()


def main(argv: list[str] | None = None) -> int:
    """Parse ``--seed``, ``--size`` and ``--out`` (all required) and write the set."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, required=True, help="random seed")
    parser.add_argument("--size", type=int, required=True, help="number of rows")
    parser.add_argument("--out", type=Path, required=True, help="a new file to write")
    args = parser.parse_args(argv)
    rows = generate(args.seed, args.size)
    sha = write_jsonl(rows, args.out)
    print(f"wrote {len(rows)} rows to {args.out} sha256 {sha}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
