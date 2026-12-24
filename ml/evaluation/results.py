"""The results table: fixed columns, refusals (H-3) and the resume reader."""

import csv
from pathlib import Path

from ml.evaluation.checks import CheckError
from ml.evaluation.provenance import resume_key

COLUMNS = (
    "round_id", "role", "task", "model_id", "model_version", "model_sha256",
    "precision", "seed", "split", "n_items",
    "metric", "value", "ci_low", "ci_high", "ci_method", "threshold",
    "label_err_rate", "label_err_low", "label_err_high", "label_err_n_eff",
    "label_err_method", "labels_basis",
    "labels_sha256", "split_sha256", "corpus_sha256", "owner_file_sha256",
    "settled_file_sha256", "round_sha256", "lane_id",
    "code_commit", "conversion_lock_sha256", "training_lock_sha256",
    "cuda", "driver", "torch_build", "deterministic", "hardware_id", "tier",
    "device_profile_sha256",
    "run_status", "error_text", "started_utc", "seconds",
)  # fmt: skip

LABEL_ERROR_COLUMNS = (
    "label_err_rate",
    "label_err_low",
    "label_err_high",
    "label_err_n_eff",
    "label_err_method",
    "labels_basis",
)
RUN_STATUSES = ("ok", "failed", "skipped")


def validate_row(row: dict) -> None:
    """Refuse a row with a missing or unknown key.

    A held-out ``ok`` row without its label-error interval is refused too (H-3).
    """
    missing = [c for c in COLUMNS if c not in row]
    unknown = [c for c in row if c not in COLUMNS]
    if missing or unknown:
        raise ValueError(f"row keys differ: missing {missing}, unknown {unknown}")
    if row["run_status"] not in RUN_STATUSES:
        raise ValueError(f"run_status must be one of {RUN_STATUSES}")
    if row["split"] == "held_out" and row["run_status"] == "ok":
        empty = [c for c in LABEL_ERROR_COLUMNS if row[c] in ("", None)]
        if empty:
            raise CheckError(
                "H-3", f"held-out figure without its label-error interval: {empty}"
            )


class ResultsWriter:
    """Append rows to ``results.csv``, LF line ends, header written once."""

    def __init__(self, path: str | Path) -> None:
        """Note the results file and whether it already holds its header."""
        self.path = Path(path)
        self._started = self.path.exists() and self.path.stat().st_size > 0

    def write_row(self, row: dict) -> None:
        """Validate one row and append it."""
        validate_row(row)
        with self.path.open("a", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=COLUMNS, lineterminator="\n")
            if not self._started:
                writer.writeheader()
                self._started = True
            writer.writerow({c: row[c] for c in COLUMNS})


def read_rows(path: str | Path) -> list[dict]:
    """Read ``results.csv`` back; an absent file is an empty table."""
    if not Path(path).exists():
        return []
    with Path(path).open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def completed_keys(path: str | Path) -> set[str]:
    """Resume keys of rows whose run finished ``ok``; the harness resumes nothing."""
    return {resume_key(r) for r in read_rows(path) if r["run_status"] == "ok"}
