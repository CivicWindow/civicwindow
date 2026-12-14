"""Tests that weak_labels.py parses and hashes the same bytes, on synthetic data.

The records are parsed from the bytes verify_copy checked, without listing the
copy again, so a matters file changed or removed after the check changes nothing.
The header's sums_sha256, rules_sha256 and taxonomy_sha256 are the hashes of the
bytes that were used. The last test is a guard that passes before the fix too.
The rules, taxonomy, copy and sums file are all written here, so no shipped file
is read or changed. No test connects a socket.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

SOURCE_FILE = Path(__file__).resolve().parents[1] / "labelling" / "weak_labels.py"


def _load(name, path):
    # ml/ has no package setting for pytest, so the module is loaded from its path.
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


weak_labels = _load("civicwindow_ml_labelling_weak_labels_same_bytes", SOURCE_FILE)

RULES = json.dumps(
    {
        "rules": [
            {
                "rule_id": "k_housing",
                "kind": "keyword",
                "field": "MatterTitle",
                "match": ["housing"],
                "labels": ["housing"],
                "taxonomy_version": "v0",
            }
        ]
    },
    sort_keys=True,
).encode()
TAXONOMY = "".join(
    f"| `{topic}` | synthetic |\n" for topic in weak_labels.TAXONOMY_V0_IDS
).encode()
MATTERS = b"".join(
    json.dumps({"MatterId": number, "MatterTitle": title}).encode() + b"\n"
    for number, title in ((1, "Synthetic housing item"), (2, "Synthetic other item"))
)
EXTRA = json.dumps({"MatterId": 3, "MatterTitle": "Synthetic late item"}).encode()


def sha256(data):
    """Return the sha256 of `data` as hex."""
    return hashlib.sha256(data).hexdigest()


def make_inputs(root):
    """Write the synthetic rules, taxonomy, copy and sums file; return their paths."""
    rules, taxonomy = root / "rules.json", root / "taxonomy.md"
    rules.write_bytes(RULES)
    taxonomy.write_bytes(TAXONOMY)
    copy = root / "copy"
    (copy / "synthalpha").mkdir(parents=True)
    matters = copy / "synthalpha" / "matters.jsonl"
    matters.write_bytes(MATTERS)
    sums = root / "SHA256SUMS"
    sums.write_bytes(f"{sha256(MATTERS)}  synthalpha/matters.jsonl\n".encode())
    return {
        "rules": rules,
        "taxonomy": taxonomy,
        "copy": copy,
        "matters": matters,
        "sums": sums,
    }


def run(paths, out):
    """Run the labelling on `paths`; return the header."""
    return weak_labels.run(
        paths["copy"],
        paths["sums"],
        out,
        rules_path=paths["rules"],
        taxonomy_path=paths["taxonomy"],
    )


# Fails before the change: read_records reads the matters file again after the check.
def test_records_are_read_from_the_verified_bytes(tmp_path, monkeypatch):
    """Check that a matters file changed after verify_copy is not labelled."""
    paths = make_inputs(tmp_path)
    real_verify = weak_labels.verify_copy

    def verify_then_change(*args, **kwargs):
        """Verify as usual, then add a record to the matters file (the race)."""
        result = real_verify(*args, **kwargs)
        paths["matters"].write_bytes(MATTERS + EXTRA + b"\n")
        return result

    monkeypatch.setattr(weak_labels, "verify_copy", verify_then_change)
    out = tmp_path / "out"
    header = run(paths, out)
    assert header["record_count"] == 2
    lines = (out / "weak_labels.jsonl").read_text("utf-8").splitlines()
    assert [json.loads(line)["id"] for line in lines] == [
        "synthalpha-1",
        "synthalpha-2",
    ]


# Fails before the change: build_header hashes the rules and sums with a second read.
def test_the_header_hashes_the_rules_and_sums_that_were_used(tmp_path, monkeypatch):
    """Check that rules and sums changed after their read don't change the header."""
    paths = make_inputs(tmp_path)
    real_label = weak_labels.label_record

    def change_then_label(*args, **kwargs):
        """Change the rules, sums and taxonomy files on disk (the race), then label."""
        for name in ("rules", "sums", "taxonomy"):
            path = paths[name]
            path.write_bytes(path.read_bytes() + b"\n")
        return real_label(*args, **kwargs)

    monkeypatch.setattr(weak_labels, "label_record", change_then_label)
    header = run(paths, tmp_path / "out")
    assert header["rules_sha256"] == sha256(RULES)
    assert header["sums_sha256"] == sha256(
        f"{sha256(MATTERS)}  synthalpha/matters.jsonl\n".encode()
    )
    # The taxonomy is hashed at check_taxonomy before this race; this pins it too.
    assert header["taxonomy_sha256"] == sha256(TAXONOMY)


BETA = b"".join(
    json.dumps({"MatterId": number, "MatterTitle": title}).encode() + b"\n"
    for number, title in ((1, "Synthetic beta housing"), (2, "Synthetic beta item"))
)


def add_second_client(paths):
    """Add a second client to the copy, list both files, and return its path."""
    beta = paths["copy"] / "synthbeta" / "matters.jsonl"
    beta.parent.mkdir()
    beta.write_bytes(BETA)
    paths["sums"].write_bytes(
        f"{sha256(MATTERS)}  synthalpha/matters.jsonl\n"
        f"{sha256(BETA)}  synthbeta/matters.jsonl\n".encode()
    )
    return beta


# Fails before the change: read_records lists the copy again with glob.
def test_records_are_read_without_listing_the_copy_again(tmp_path, monkeypatch):
    """Check that nothing lists the copy after verify_copy has checked it."""
    paths = make_inputs(tmp_path)
    real_verify = weak_labels.verify_copy

    def no_glob(self, pattern, *args, **kwargs):
        """Fail the test: the copy is being listed a second time."""
        raise AssertionError(f"the copy was listed again ({pattern})")

    def verify_then_forbid(*args, **kwargs):
        """Verify as usual, then make any later glob fail the test."""
        result = real_verify(*args, **kwargs)
        monkeypatch.setattr(weak_labels.Path, "glob", no_glob)
        return result

    monkeypatch.setattr(weak_labels, "verify_copy", verify_then_forbid)
    header = run(paths, tmp_path / "out")
    assert header["record_count"] == 2


# Fails before the change: the second listing misses the file and skips it.
def test_a_matters_file_removed_after_the_check_is_still_labelled(
    tmp_path, monkeypatch
):
    """Check that a file removed after verify_copy is labelled from its bytes."""
    paths = make_inputs(tmp_path)
    beta = add_second_client(paths)
    real_verify = weak_labels.verify_copy

    def verify_then_remove(*args, **kwargs):
        """Verify as usual, then remove one checked matters file (the race)."""
        result = real_verify(*args, **kwargs)
        beta.unlink()
        return result

    monkeypatch.setattr(weak_labels, "verify_copy", verify_then_remove)
    out = tmp_path / "out"
    header = run(paths, out)
    assert header["counts_per_client"] == {"synthalpha": 2, "synthbeta": 2}
    lines = (out / "weak_labels.jsonl").read_text("utf-8").splitlines()
    assert [json.loads(line)["id"] for line in lines] == [
        "synthalpha-1",
        "synthalpha-2",
        "synthbeta-1",
        "synthbeta-2",
    ]


def change_at_first_match(pattern, path):
    """Return a stand-in for TAXONOMY_ROW that changes ``path`` at its first match."""
    state = {"changed": False}

    def match(line):
        """Change the file once (the race), then match as ``pattern`` does."""
        if not state["changed"]:
            state["changed"] = True
            path.write_bytes(path.read_bytes() + b"\n")
        return pattern.match(line)

    return SimpleNamespace(match=match, state=state)


# Fails before the change: check_taxonomy hashes the file with a second read.
def test_the_taxonomy_hash_is_of_the_bytes_that_were_checked(tmp_path, monkeypatch):
    """Check that a taxonomy file changed after its read doesn't change its hash."""
    paths = make_inputs(tmp_path)
    stand_in = change_at_first_match(weak_labels.TAXONOMY_ROW, paths["taxonomy"])
    monkeypatch.setattr(weak_labels, "TAXONOMY_ROW", stand_in)
    header = run(paths, tmp_path / "out")
    assert stand_in.state["changed"]
    assert header["taxonomy_sha256"] == sha256(TAXONOMY)


# Guard, passes before the fix too: the success bytes and hashes are unchanged.
def test_an_untouched_run_is_byte_identical_and_hashes_the_files(tmp_path):
    """Check that two runs give the same bytes and the header hashes the files."""
    paths = make_inputs(tmp_path)
    outs = [tmp_path / "out1", tmp_path / "out2"]
    for out in outs:
        run(paths, out)
    for name in weak_labels.OUTPUT_FILES:
        assert (outs[0] / name).read_bytes() == (outs[1] / name).read_bytes()
    header = json.loads((outs[0] / "weak_labels_header.json").read_text("utf-8"))
    assert header["rules_sha256"] == sha256(paths["rules"].read_bytes())
    assert header["sums_sha256"] == sha256(paths["sums"].read_bytes())
    assert header["taxonomy_sha256"] == sha256(paths["taxonomy"].read_bytes())
    assert header["record_count"] == 2
