# Enforcement: ml/training/tests/test_dry_run.py tests this file under form F-T3;
# Ruff checks it in the python-checks job of CI. The dry run on real titles is a
# separate, ordered run, not a test.
"""Fine-tune dry run on weak labels.

    python dry_run.py --root=<run folder> --attempt a1 --step rows \
        --items-sha256 <hex> --labels-sha256 <hex>
    python dry_run.py --root=<run folder> --attempt a1 --step run1
    python dry_run.py --root=<run folder> --attempt a1 --step run2
    python dry_run.py --root=<run folder> --attempt a1 --step compare

It proves that the fine-tune path works and repeats exactly. It computes no score
and says nothing about model quality. Every read of a record and every write stays
under ``--root``, which must lie outside the clone. Nothing is overwritten.

``rows`` checks and scans the two input files and joins them. ``run1`` and ``run2``
each train, save the checkpoint, load it again and predict with the reloaded model.
``compare`` checks that both runs had the same lock and versions and gave the same
hashes.

The scan looks for key-like runs and ``token=`` values only. It does not find names.
The terminal output holds counts and hashes: no title and no record id.

Exit codes: 0 done; 1 ``compare`` found a difference; 2 refused.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

import torch
import transformers

TRAINING_DIR = Path(__file__).resolve().parent
CONFIG_PATH = TRAINING_DIR / "config_dryrun.toml"
STEPS = ("rows", "run1", "run2", "compare")
ATTEMPT = re.compile(r"[a-z][a-z0-9]{0,15}")
SHA256 = re.compile(r"[0-9a-f]{64}")
# The two patterns of ml/corpus/build_corpus.py (KEY_SHAPE and TOKEN_PARAM).
SCAN_PATTERNS = (
    re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{40,}(?![A-Za-z0-9_-])"),
    re.compile(r"token=[^\s<'\"{]"),
)
WEIGHT_SUFFIXES = (".safetensors", ".bin")
# The lock of the training environment, recorded in run.json.
LOCK_PATH = TRAINING_DIR / "uv.lock"
# The run.json values that must be equal in both runs, with the versions.
COMPARED = (
    "rows_sha256",
    "config_sha256",
    "lock_sha256",
    "weights_sha256",
    "predictions_sha256",
)


def _load_train() -> ModuleType:
    """Import ml/training/train.py by its path, as train.py loads its siblings."""
    spec = importlib.util.spec_from_file_location("train", TRAINING_DIR / "train.py")
    if spec is None or spec.loader is None:
        raise ImportError("cannot load ml/training/train.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


train = _load_train()
data = train.data


class DryRunError(ValueError):
    """A refused step. The message never holds a title, a record id or a hit."""


@dataclass(frozen=True)
class RunPaths:
    """One run's folder and the three things it holds."""

    folder: Path
    checkpoint: Path
    predictions: Path
    record: Path


@dataclass(frozen=True)
class Layout:
    """Every path the dry run reads records from or writes to, resolved."""

    items: Path
    labels: Path
    rows_dir: Path
    rows: Path
    header: Path
    runs: dict[str, RunPaths]
    compare: Path


# Paths.


def _in_clone(path: Path) -> bool:
    """Return True if a resolved path is the clone or lies in it.

    ``samefile`` also catches a path that differs only in case on a drive that
    ignores case.
    """
    clone = train.REPO_ROOT
    return path.is_relative_to(clone) or any(
        folder.exists() and folder.samefile(clone) for folder in (path, *path.parents)
    )


def make_layout(root: Path, attempt: str) -> Layout:
    """Resolve the root and each path under it; refuse a path that leaves the root."""
    if not ATTEMPT.fullmatch(attempt):
        raise DryRunError("--attempt must be a plain word such as a1")
    base = root.resolve()
    if _in_clone(base):
        raise DryRunError("--root lies inside the clone")
    if not base.is_dir():
        raise DryRunError("--root is not a folder")

    def under(name: str) -> Path:
        path = (base / name).resolve()
        if _in_clone(path):
            raise DryRunError(f"{name} leads inside the clone")
        if not path.is_relative_to(base):
            raise DryRunError(f"{name} leads outside --root")
        return path

    runs = {
        step: RunPaths(
            folder=under(f"{attempt}/{step}"),
            checkpoint=under(f"{attempt}/{step}/checkpoint"),
            predictions=under(f"{attempt}/{step}/predictions.jsonl"),
            record=under(f"{attempt}/{step}/run.json"),
        )
        for step in ("run1", "run2")
    }
    return Layout(
        items=under("input/items.jsonl"),
        labels=under("input/weak_labels.jsonl"),
        rows_dir=under(f"{attempt}/rows"),
        rows=under(f"{attempt}/rows/rows.jsonl"),
        header=under(f"{attempt}/rows/rows_header.json"),
        runs=runs,
        compare=under(f"{attempt}/compare.json"),
    )


def refuse_existing(path: Path) -> None:
    """Refuse a step whose output is already there."""
    if os.path.lexists(path):
        raise DryRunError(f"the output {path.name} already exists")


# Files.


def _sha256(raw: bytes) -> str:
    """Return the sha256 of ``raw``."""
    return hashlib.sha256(raw).hexdigest()


def _write_new(path: Path, raw: bytes) -> None:
    """Write a new file; an existing one raises FileExistsError."""
    with open(path, "xb") as file:
        file.write(raw)


def _json_bytes(record: dict[str, Any]) -> bytes:
    """Encode one JSON record: sorted keys, ASCII, two-space indent."""
    return (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("ascii")


def _read_record(path: Path) -> dict[str, Any]:
    """Read one JSON object that an earlier step wrote."""
    if not path.is_file():
        raise DryRunError(f"{path.parent.name}/{path.name} is missing")
    record = json.loads(path.read_bytes())
    if not isinstance(record, dict):
        raise DryRunError(f"{path.name} is not a JSON object")
    return record


def read_input(path: Path, wanted: str | None, option: str) -> tuple[bytes, str]:
    """Read an input file once; return its bytes and sha256 if it is ``wanted``."""
    if wanted is None or not SHA256.fullmatch(wanted):
        raise DryRunError(f"{option} needs a full lower-case sha256")
    raw = path.read_bytes()
    found = _sha256(raw)
    if found != wanted:
        raise DryRunError(f"{path.name}: sha256 is {found}, not the one given")
    return raw, found


def parse_rows(raw: bytes, name: str) -> list[dict[str, Any]]:
    """Parse JSON Lines bytes into objects; an error names the file and line only."""
    rows: list[dict[str, Any]] = []
    for number, line in enumerate(raw.split(b"\n"), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            raise DryRunError(f"{name} line {number}: not valid JSON") from None
        if not isinstance(row, dict):
            raise DryRunError(f"{name} line {number}: a row must be an object")
        rows.append(row)
    return rows


# The scan.


def _hits(text: str) -> int:
    """Return how many times the scan patterns match in ``text``."""
    return sum(len(pattern.findall(text)) for pattern in SCAN_PATTERNS)


def _strings(value: Any, field: str) -> Iterator[tuple[str, str]]:
    """Yield (field, string) for every string in ``value``, at any depth.

    Keys are strings too. A key that is itself a hit is named ``<key>``, so the
    field name never shows it.
    """
    if isinstance(value, str):
        yield field, value
    elif isinstance(value, list):
        for part in value:
            yield from _strings(part, f"{field}[]")
    elif isinstance(value, dict):
        for key, part in value.items():
            name = "<key>" if _hits(key) else key
            path = f"{field}.{name}" if field else name
            yield path, key
            yield from _strings(part, path)


def scan(rows: Sequence[dict[str, Any]]) -> Counter[str]:
    """Return the number of hits per field over all ``rows``."""
    found: Counter[str] = Counter()
    for row in rows:
        for field, text in _strings(row, ""):
            hits = _hits(text)
            if hits:
                found[field] += hits
    return found


# Step rows.


def _by_id(rows: Sequence[dict[str, Any]], name: str) -> dict[str, dict[str, Any]]:
    """Return the rows by id, in file order; refuse a bad or repeated id."""
    found: dict[str, dict[str, Any]] = {}
    for number, row in enumerate(rows, start=1):
        key = row.get("id")
        if not isinstance(key, str) or not key:
            raise DryRunError(f"{name} row {number}: id must be a non-empty string")
        if key in found:
            raise DryRunError(f"{name} row {number}: the id is repeated")
        found[key] = row
    return found


def join(
    items: Sequence[dict[str, Any]], weak: Sequence[dict[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Join on ``id``; return the labelled rows in item order, and the counts.

    A weak-label row with no item is counted, not refused: the items file leaves
    out every record that has no title.
    """
    items_by_id = _by_id(items, "items.jsonl")
    weak_by_id = _by_id(weak, "weak_labels.jsonl")
    for number, row in enumerate(items, start=1):
        if not isinstance(row.get("text"), str) or not row["text"].strip():
            raise DryRunError(f"items.jsonl row {number}: text must be non-empty")
    for number, row in enumerate(weak, start=1):
        labels = row.get("labels")
        if (
            not isinstance(labels, list)
            or any(label not in data.LABEL_IDS for label in labels)
            or len(set(labels)) != len(labels)
        ):
            raise DryRunError(f"weak_labels.jsonl row {number}: bad labels")
    joined = [key for key in items_by_id if key in weak_by_id]
    kept = [
        {
            "id": key,
            "text": items_by_id[key]["text"],
            "labels": weak_by_id[key]["labels"],
        }
        for key in joined
        if weak_by_id[key]["labels"]
    ]
    counts = {
        "items": len(items),
        "weak_labels": len(weak),
        "joined": len(joined),
        "labels_without_item": len(weak) - len(joined),
        "items_without_label_row": len(items) - len(joined),
        "dropped_no_label": len(joined) - len(kept),
        "kept": len(kept),
    }
    return kept, counts


def step_rows(
    layout: Layout, items_sha256: str | None, labels_sha256: str | None
) -> None:
    """Check, scan and join the two inputs; write rows.jsonl and its header."""
    refuse_existing(layout.rows_dir)
    items_raw, items_sha = read_input(layout.items, items_sha256, "--items-sha256")
    weak_raw, weak_sha = read_input(layout.labels, labels_sha256, "--labels-sha256")
    items = parse_rows(items_raw, layout.items.name)
    weak = parse_rows(weak_raw, layout.labels.name)
    hits = [
        f"{path.name} field {field}: {count} hits"
        for path, rows in ((layout.items, items), (layout.labels, weak))
        for field, count in sorted(scan(rows).items())
    ]
    if hits:
        raise DryRunError("the scan found key-like values: " + "; ".join(hits))
    kept, counts = join(items, weak)
    if not kept:
        raise DryRunError("no labelled row is left")
    raw = train.synthetic.to_jsonl(kept)
    header = {
        "items_sha256": items_sha,
        "weak_labels_sha256": weak_sha,
        "rows_sha256": _sha256(raw),
        "scan": {
            "passed": True,
            "patterns": [pattern.pattern for pattern in SCAN_PATTERNS],
            "rows_scanned": len(items) + len(weak),
        },
        "counts": counts,
    }
    layout.rows_dir.mkdir(parents=True)
    _write_new(layout.rows, raw)
    # The header is last: without it, a run is refused.
    _write_new(layout.header, _json_bytes(header))
    print(f"scan: passed, {len(items) + len(weak)} rows")
    for name, count in counts.items():
        print(f"{name}: {count}")
    print(f"rows_sha256: {header['rows_sha256']}")


# Steps run1 and run2.


def load_scanned_rows(layout: Layout) -> tuple[list[dict[str, Any]], str]:
    """Return the rows and their hash, only if they are the rows that were scanned.

    The file's hash is checked before any row is parsed. ``data.load_rows`` then
    opens the path itself, so the file is hashed again after it. The parsed rows
    are also encoded again and must give the same hash, which holds even if the
    file was changed and put back between the reads.
    """
    header = _read_record(layout.header)
    scan_record = header.get("scan")
    if not isinstance(scan_record, dict) or scan_record.get("passed") is not True:
        raise DryRunError("rows_header.json does not say that the scan passed")
    wanted = header.get("rows_sha256")
    if _sha256(layout.rows.read_bytes()) != wanted:
        raise DryRunError("rows.jsonl is not the file that was scanned")
    rows = data.load_rows(layout.rows)
    if _sha256(layout.rows.read_bytes()) != wanted:
        raise DryRunError("rows.jsonl changed while it was read")
    if train.synthetic.digest(rows) != wanted:
        raise DryRunError("the parsed rows are not the rows that were scanned")
    return rows, wanted


def weights_sha256(files: dict[str, str]) -> str:
    """Return one sha256 over the names and hashes of the weight files."""
    weights = {k: v for k, v in files.items() if k.endswith(WEIGHT_SUFFIXES)}
    if not weights:
        raise DryRunError("the checkpoint holds no weights file")
    return _sha256(json.dumps(weights, sort_keys=True).encode("ascii"))


def reload_model(
    config: dict[str, Any], checkpoint: Path
) -> tuple[torch.nn.Module, Any]:
    """Load the model and tokenizer from the saved checkpoint, locally only.

    ``train.local_model`` joins ``[model].source`` to ml/, and joining an absolute
    path gives that path, so it loads the checkpoint with ``local_files_only=True``.
    """
    saved = {**config["model"], "source": str(checkpoint)}
    model, tokenize, _, _ = train.local_model({**config, "model": saved})
    return model, tokenize


def step_run(layout: Layout, step: str, config_path: Path, model_factory: Any) -> None:
    """Train, save, reload and predict; write predictions.jsonl and run.json."""
    paths = layout.runs[step]
    refuse_existing(paths.folder)
    rows, rows_sha = load_scanned_rows(layout)
    config, config_sha = train.load_config(config_path)
    lock_sha = _sha256(LOCK_PATH.read_bytes())
    settings = config["train"]
    device = train.resolve_device(settings["device"])
    fp16 = settings["fp16"] and device.type == "cuda"
    train_rows, eval_rows = data.split(
        rows, config["data"]["seed"], config["data"]["eval_size"]
    )
    # Before the model is built: its new classification layer is drawn at random.
    seeds = train.fix_seeds(settings["seed"], settings["threads"])
    model, tokenize, tokenizer, _ = model_factory(config)
    model.to(device)
    losses = train.train_loop(model, tokenize, train_rows, settings, device, fp16)
    if not losses:
        raise DryRunError("no training step was made")
    paths.folder.mkdir()
    model.save_pretrained(paths.checkpoint)
    tokenizer.save_pretrained(paths.checkpoint)
    files = train.file_hashes(paths.checkpoint)
    weights_sha = weights_sha256(files)
    del model, tokenize, tokenizer

    reloaded, retokenize = reload_model(config, paths.checkpoint)
    reloaded.to(device)
    probs = train.predict(
        reloaded,
        retokenize,
        eval_rows,
        settings["batch_size"],
        settings["max_length"],
        device,
        fp16,
    )
    lines = [
        json.dumps({"id": row["id"], "probs": p}, sort_keys=True, allow_nan=False)
        for row, p in zip(eval_rows, probs, strict=True)
    ]
    predictions = ("\n".join(lines) + "\n").encode("ascii")
    _write_new(paths.predictions, predictions)
    record = {
        "rows_sha256": rows_sha,
        "config_sha256": config_sha,
        "lock_sha256": lock_sha,
        "weights_sha256": weights_sha,
        "predictions_sha256": _sha256(predictions),
        "checkpoint_files": files,
        "seed": seeds["seed"],
        "data_seed": config["data"]["seed"],
        "threads": seeds["threads"],
        "device": device.type,
        "train_rows": len(train_rows),
        "eval_rows": len(eval_rows),
        "steps": len(losses),
        "versions": {
            "python": sys.version.split()[0],
            "torch": torch.__version__,
            "transformers": transformers.__version__,
        },
    }
    _write_new(paths.record, _json_bytes(record))
    for name in ("train_rows", "eval_rows", "steps", *COMPARED):
        print(f"{name}: {record[name]}")


# Step compare.


def step_compare(layout: Layout) -> int:
    """Return 0 if both runs' hashes and versions match, else 1; write compare.json."""
    refuse_existing(layout.compare)
    records = {step: _read_record(paths.record) for step, paths in layout.runs.items()}
    for step, record in records.items():
        for name in COMPARED:
            value = record.get(name)
            if not isinstance(value, str) or not SHA256.fullmatch(value):
                raise DryRunError(f"{step}/run.json has no valid {name}")
        if not isinstance(record.get("versions"), dict) or not record["versions"]:
            raise DryRunError(f"{step}/run.json has no versions")
    names = (*COMPARED, "versions")
    differ = [n for n in names if records["run1"][n] != records["run2"][n]]
    result = {
        "equal": not differ,
        "differ": differ,
        **{step: {n: record[n] for n in names} for step, record in records.items()},
    }
    _write_new(layout.compare, _json_bytes(result))
    for name in names:
        print(f"{name}: {'differs' if name in differ else 'equal'}")
    return 1 if differ else 0


def main(
    argv: Sequence[str] | None = None,
    config_path: Path = CONFIG_PATH,
    model_factory: Any = train.local_model,
) -> int:
    """Run one step. Tests pass their own config and a tiny model's factory."""
    parser = argparse.ArgumentParser(description="Fine-tune dry run (no score)")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--attempt", required=True)
    parser.add_argument("--step", choices=STEPS, required=True)
    parser.add_argument("--items-sha256", help="step rows only")
    parser.add_argument("--labels-sha256", help="step rows only")
    args = parser.parse_args(argv)
    try:
        layout = make_layout(args.root, args.attempt)
        if args.step == "rows":
            step_rows(layout, args.items_sha256, args.labels_sha256)
        elif args.step == "compare":
            return step_compare(layout)
        else:
            step_run(layout, args.step, config_path, model_factory)
    except (OSError, ValueError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
