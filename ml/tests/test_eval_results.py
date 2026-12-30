"""The results table: columns, refusals and the resume key."""

import csv

import pytest

from ml.evaluation import provenance, results
from ml.evaluation.checks import CheckError


def full_row(**changes) -> dict:
    """Return a complete validation row with ``changes`` applied."""
    row = {c: "" for c in results.COLUMNS}
    row.update(
        role="result",
        split="validation",
        run_status="ok",
        seed=1,
        round_sha256="c" * 64,
        code_commit="abc123",
        conversion_lock_sha256="none",
        training_lock_sha256="1" * 64,
        labels_sha256="d" * 64,
        metric="macro_f1",
        value="0.5",
    )
    row.update(changes)
    return row


def held_out_row(**changes) -> dict:
    """Return a complete held-out row with its label-error interval."""
    row = full_row(
        split="held_out",
        label_err_rate="0.010000",
        label_err_low="0.000000",
        label_err_high="0.054000",
        label_err_n_eff="100.00",
        label_err_method="wilson_95",
        labels_basis="label_file",
    )
    row.update(changes)
    return row


def test_the_column_list_starts_and_ends_as_expected() -> None:
    """Check that the columns are there, in order and without repeats."""
    cols = results.COLUMNS
    assert cols[0] == "round_id"
    assert cols[-4:] == ("run_status", "error_text", "started_utc", "seconds")
    pins = ("corpus_sha256", "owner_file_sha256", "settled_file_sha256")
    for needed in ("threshold", "model_sha256", "lane_id", *pins):
        assert needed in cols
    assert len(set(cols)) == len(cols)


def test_a_row_with_a_missing_or_unknown_key_is_refused() -> None:
    """Check that a wrong set of keys or an unknown status is refused."""
    row = full_row()
    del row["value"]
    with pytest.raises(ValueError, match="missing"):
        results.validate_row(row)
    row = full_row()
    row["surprise"] = 1
    with pytest.raises(ValueError, match="unknown"):
        results.validate_row(row)
    with pytest.raises(ValueError, match="run_status"):
        results.validate_row(full_row(run_status="maybe"))


def test_a_held_out_figure_needs_its_label_error_interval() -> None:
    """Check H-3; a failed held-out row needs none."""
    results.validate_row(held_out_row())
    with pytest.raises(CheckError, match="H-3"):
        results.validate_row(held_out_row(label_err_high=""))
    results.validate_row(held_out_row(label_err_high="", run_status="failed"))


def test_the_writer_writes_the_header_once_with_lf_line_ends(tmp_path) -> None:
    """Check that the header is written once and lines end with LF."""
    path = tmp_path / "results.csv"
    writer = results.ResultsWriter(path)
    writer.write_row(full_row())
    writer.write_row(full_row(seed=2))
    raw = path.read_bytes()
    assert b"\r" not in raw
    again = results.ResultsWriter(path)
    again.write_row(full_row(seed=3))
    with path.open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    assert [r["seed"] for r in rows] == ["1", "2", "3"]
    assert path.read_text(encoding="utf-8").count("round_id") == 1


def test_resume_skips_a_matching_key_and_reruns_when_an_input_changes(
    tmp_path,
) -> None:
    """Check that only a finished run with the same key is skipped."""
    path = tmp_path / "results.csv"
    writer = results.ResultsWriter(path)
    writer.write_row(full_row())
    writer.write_row(full_row(seed=2, run_status="failed"))
    done = results.completed_keys(path)
    assert provenance.resume_key(full_row()) in done
    # a failed run is run again
    assert provenance.resume_key(full_row(seed=2)) not in done
    assert provenance.resume_key(full_row(code_commit="def456")) not in done
    assert provenance.resume_key(full_row(training_lock_sha256="9" * 64)) not in done
    assert provenance.resume_key(full_row(labels_sha256="e" * 64)) not in done
    assert provenance.resume_key(full_row(owner_file_sha256="f" * 64)) not in done


def test_an_absent_results_file_reads_as_empty(tmp_path) -> None:
    """Check that a missing results file reads as an empty table."""
    assert results.read_rows(tmp_path / "none.csv") == []


def test_json_is_written_sorted_with_lf_and_hashed(tmp_path) -> None:
    """Check that JSON is written sorted, LF-only, with the file's hash returned."""
    path = tmp_path / "p.json"
    digest = provenance.write_json(path, {"b": 1, "a": 2})
    assert path.read_bytes() == b'{\n  "a": 2,\n  "b": 1\n}\n'
    assert digest == provenance.sha256_file(path)


def test_provenance_needs_every_key() -> None:
    """Check that a provenance record with a missing key is refused."""
    with pytest.raises(ValueError, match="missing"):
        provenance.build_provenance(topics=[])
