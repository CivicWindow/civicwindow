"""Hashing, the provenance record and the resume key. Standard library only."""

import hashlib
import json
from pathlib import Path


def sha256_bytes(data: bytes) -> str:
    """Return the sha256 hex digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    """Return the sha256 hex digest of a file, read in chunks."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        for chunk in iter(lambda: file.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resume_key(row: dict) -> str:
    """Key of a run: round file, seed, split, commit, lock hashes and input hashes.

    A row whose code, lock or input changed gets a new key. The harness itself resumes
    nothing: it refuses a folder that already has ``results.csv``.
    """
    names = (
        "round_sha256",
        "seed",
        "split",
        "code_commit",
        "conversion_lock_sha256",
        "training_lock_sha256",
        "labels_sha256",
        "split_sha256",
        "corpus_sha256",
        "owner_file_sha256",
        "settled_file_sha256",
    )
    return sha256_bytes("|".join(str(row[n]) for n in names).encode("utf-8"))


def write_json(path: str | Path, data: dict) -> str:
    """Write sorted, indented, LF-only JSON and return its sha256."""
    text = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    Path(path).write_bytes(text.encode("utf-8"))
    return sha256_bytes(text.encode("utf-8"))


PROVENANCE_KEYS = (
    "round_file_sha256",
    "code",
    "lane",
    "topics",
    "threshold",
    "inputs",
    "held_out_rows_near_in_train",
    "checkpoints",
    "result_seed",
    "locks",
    "hardware",
    "conversion",
    "test_reads_sha256",
)


def build_provenance(**fields: object) -> dict:
    """Build the provenance record; every key in ``PROVENANCE_KEYS`` must be given."""
    missing = [key for key in PROVENANCE_KEYS if key not in fields]
    if missing:
        raise ValueError(f"provenance is missing: {', '.join(missing)}")
    return {key: fields[key] for key in PROVENANCE_KEYS}
