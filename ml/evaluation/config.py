"""Loading and validating a round file. Standard library only.

A round file is the pre-registration. The files it pins that a run reads are checked
against their SHA-256 before a model runs. The training settings file and the
validation list have no pin of their own: the harness holds the first, with either
line end, and the record ids of the second to the pinned score file of each
checkpoint. No key that decides a figure has a default.
"""

import json
import os
import stat
import tomllib
from pathlib import Path

from ml.evaluation.checks import CheckError
from ml.evaluation.provenance import sha256_bytes

ROUND_REQUIRED = (
    "round_id",
    "code_commit",
    "evaluate_test",
    "threshold",
    "topics",
    "precision",
    "max_length",
    "batch_size",
    "labels",
    "labels_sha256",
    "labels_header",
    "labels_header_sha256",
    "split",
    "split_sha256",
    "corpus",
    "corpus_sha256",
    "bootstrap_resamples",
    "bootstrap_seed",
    "result_seed",
    "training_config",
    "checkpoints",
)
HELD_OUT_REQUIRED = (
    "owner_file",
    "owner_file_sha256",
    "settled_file",
    "settled_file_sha256",
)
CHECKPOINT_REQUIRED = (
    "seed",
    "folder",
    "weights_sha256",
    "score_file",
    "score_file_sha256",
)
PRECISIONS = ("fp32", "fp16")


def _require(table: dict, names: tuple, where: str) -> None:
    for name in names:
        if name not in table or table[name] == "":
            raise CheckError("H-9", f"{where} lacks {name}")


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_values(config: dict) -> None:
    threshold = config["threshold"]
    if not isinstance(threshold, float) or not 0.0 < threshold < 1.0:
        raise CheckError("H-9", "threshold must be a number between 0 and 1, exclusive")
    topics = config["topics"]
    if (
        not isinstance(topics, list)
        or not topics
        or not all(isinstance(t, str) and t for t in topics)
        or len(set(topics)) != len(topics)
    ):
        raise CheckError("H-9", "topics must be a list of different topic names")
    if config["precision"] not in PRECISIONS:
        raise CheckError("H-9", "precision must be fp32 or fp16")
    for key in ("max_length", "batch_size", "bootstrap_resamples"):
        if not _is_int(config[key]) or config[key] <= 0:
            raise CheckError("H-9", f"{key} must be a positive whole number")
    for key in ("bootstrap_seed", "result_seed"):
        if not _is_int(config[key]):
            raise CheckError("H-9", f"{key} must be a whole number")
    checkpoints = config["checkpoints"]
    if not isinstance(checkpoints, list) or not all(
        isinstance(c, dict) for c in checkpoints
    ):
        raise CheckError("H-9", "checkpoints must be a list of tables")
    for entry in checkpoints:
        _require(entry, CHECKPOINT_REQUIRED, "a checkpoint")
        if not _is_int(entry["seed"]):
            raise CheckError("H-9", "a checkpoint's seed must be a whole number")


def load_round(path: str | Path) -> dict:
    """Load a round file and refuse one that is an example or incomplete (H-9)."""
    round_path = Path(path)
    try:
        data = round_path.read_bytes()
        config = tomllib.loads(data.decode("utf-8"))
    except (OSError, ValueError) as error:
        kind = type(error).__name__
        raise CheckError("H-9", f"cannot read the round file: {kind}") from None
    if config.get("example"):
        raise CheckError("H-9", f"{round_path.name} is an example and cannot run")
    _require(config, ROUND_REQUIRED, round_path.name)
    if not isinstance(config["evaluate_test"], bool):
        raise CheckError("H-9", "evaluate_test must be true or false")
    if config["evaluate_test"]:
        _require(config, HELD_OUT_REQUIRED, round_path.name)
    _check_values(config)
    try:
        json.dumps(config, allow_nan=False)
    except (TypeError, ValueError):
        raise CheckError(
            "H-9", "the round file has a value that JSON can't write, such as a date"
        ) from None
    # With LF line ends, so a copy with CRLF is the same round file (H-4)
    config["round_sha256"] = sha256_bytes(data.replace(b"\r\n", b"\n"))
    config["_dir"] = str(round_path.parent)
    return config


def find_local_root(repo: Path) -> Path:
    """Return the project's ``handoff/local/``: in ``repo``, or the nearest above it.

    As ``find_local_root`` in ``ml/labelling/join_items.py``. If none is there, the
    path in ``repo`` is returned, which git ignores.
    """
    for folder in (repo, *repo.parents):
        root = folder / "handoff" / "local"
        if os.path.isdir(root):  # no error here: find_local_roots refuses on one
            return root
    return repo / "handoff" / "local"


def find_local_roots(repo: Path) -> list[Path]:
    """Return every ``handoff/local/`` in ``repo`` and above it, nearest first.

    An earlier read of the held-out set is looked for in each of them. A ``handoff``
    or a ``handoff/local`` that is there and can't be looked at fails H-4, as does a
    link that leads nowhere: a note behind it can't be ruled out.
    """
    roots = []
    for up, folder in enumerate((repo, *repo.parents)):
        root = folder / "handoff" / "local"
        try:
            if _is_folder(root.parent) and _is_folder(root):
                roots.append(root)
        except OSError as error:
            kind = type(error).__name__
            raise CheckError(
                "H-4",
                f"{'../' * up}handoff/local can't be looked at ({kind}), so an earlier "
                "read can't be ruled out",
            ) from None
    return roots


def _is_folder(path: Path) -> bool:
    """Say whether ``path`` is a folder; raise ``OSError`` if that can't be told."""
    try:
        os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return False  # nothing has this name
    return stat.S_ISDIR(os.stat(path).st_mode)  # a link that leads nowhere raises


def resolve(round_config: dict, value: str) -> Path:
    """Resolve a path from the round file against the round file's folder."""
    path = Path(value)
    return path if path.is_absolute() else Path(round_config["_dir"]) / path
