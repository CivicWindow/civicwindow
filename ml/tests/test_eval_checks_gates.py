"""H-4, H-6 and H-7: the held-out read of one round file and the checkpoints."""

import hashlib
import json
import re
from pathlib import Path

import pytest

from ml.evaluation import checks, config, harness
from ml.evaluation.checks import CheckError

PAIRS = [("c1", "made-up-1"), ("c2", "made-up-2")]
EVALUATION_DIR = Path(__file__).resolve().parents[1] / "evaluation"
ROUND = "a" * 64  # made-up sha256 values of two round files
OTHER_ROUND = "b" * 64


def test_the_example_round_parses_and_names_every_required_key() -> None:
    """Check that the example is refused as one and lists what a round must give."""
    path = EVALUATION_DIR / "rounds" / "example_round.toml"
    with pytest.raises(CheckError, match="is an example"):
        config.load_round(path)
    text = path.read_text(encoding="utf-8")
    required = (*config.ROUND_REQUIRED, *config.HELD_OUT_REQUIRED)
    for key in (*required, *config.CHECKPOINT_REQUIRED):
        given = rf"^(?:# )?{key} = |^\[\[{key}\]\]$"  # a line of its own, or a table
        assert re.search(given, text, re.MULTILINE), key


def test_h4_records_a_read_and_refuses_another_round_file(tmp_path) -> None:
    """Check that another round file gets no read, in any order of the pairs."""
    reads = tmp_path / "test_reads.json"
    assert checks.h4_held_out_unread(reads, PAIRS, ROUND) == []
    assert not checks.h4_record_held_out_read(reads, PAIRS, "one", ROUND)
    record = json.loads(reads.read_text(encoding="utf-8"))
    assert record[0]["round_id"] == "one"
    assert record[0]["round_sha256"] == ROUND
    assert record[0]["read_utc"].startswith("20")
    with pytest.raises(CheckError, match="by another round file"):
        checks.h4_held_out_unread(reads, PAIRS[::-1], OTHER_ROUND)
    with pytest.raises(CheckError, match="by another round file"):
        checks.h4_record_held_out_read(reads, PAIRS, "two", OTHER_ROUND)


def test_h4_lets_the_same_round_file_read_again(tmp_path) -> None:
    """Check that a repeat is let through and gets an entry of its own."""
    reads = tmp_path / "test_reads.json"
    checks.h4_record_held_out_read(reads, PAIRS, "one", ROUND)
    assert len(checks.h4_held_out_unread(reads, PAIRS, ROUND)) == 1
    assert checks.h4_record_held_out_read(reads, PAIRS[::-1], "one", ROUND)
    record = json.loads(reads.read_text(encoding="utf-8"))
    assert [entry["round_sha256"] for entry in record] == [ROUND, ROUND]


def test_h4_keeps_another_set_apart_and_stores_no_id(tmp_path) -> None:
    """Check that a read of other records gets its own entry and no id is stored."""
    reads = tmp_path / "test_reads.json"
    checks.h4_record_held_out_read(reads, PAIRS, "one", ROUND)
    others = [("c3", "made-up-3")]
    assert not checks.h4_record_held_out_read(reads, others, "two", OTHER_ROUND)
    text = reads.read_text(encoding="utf-8")
    assert len(json.loads(text)) == 2
    assert "made-up" not in text


def test_h4_refuses_a_round_that_shares_one_record(tmp_path) -> None:
    """Check one shared record of two, and that the note's folder is made."""
    reads = tmp_path / "handoff" / "local" / "test_reads.json"
    checks.h4_record_held_out_read(reads, PAIRS, "one", ROUND)
    shared = [PAIRS[0], ("c3", "made-up-3")]
    with pytest.raises(CheckError, match="a read of 1 of these held-out records"):
        checks.h4_held_out_unread(reads, shared, OTHER_ROUND)


def test_the_note_has_its_place_in_the_project(tmp_path) -> None:
    """Check a clone in a project folder, without and with a handoff/local above it."""
    repo = tmp_path / "project" / "seat" / "clone"
    repo.mkdir(parents=True)
    assert config.find_local_root(repo) == repo / "handoff" / "local"
    above = tmp_path / "project" / "handoff" / "local"
    above.mkdir(parents=True)
    assert config.find_local_root(repo) == above


def test_every_handoff_local_upward_is_looked_in(tmp_path) -> None:
    """Check the nearest first, the one above after it, and a file that is no folder."""
    repo = tmp_path / "project" / "seat" / "clone"
    nearer = repo / "handoff" / "local"
    above = tmp_path / "project" / "handoff" / "local"
    nearer.mkdir(parents=True)
    above.mkdir(parents=True)
    (tmp_path / "project" / "seat" / "handoff").write_text("made-up")
    assert config.find_local_roots(repo)[:2] == [nearer, above]


def test_the_harness_takes_both_places_from_its_own_repository() -> None:
    """Hold REPO and LOCAL_ROOT as the module makes them, neither one replaced."""
    repo = Path(__file__).resolve().parents[2]
    assert harness.REPO == repo
    there = config.find_local_roots(repo)
    assert harness.LOCAL_ROOT == (there[0] if there else repo / "handoff" / "local")


def test_h4_a_write_that_breaks_leaves_the_note_whole(tmp_path, monkeypatch) -> None:
    """Check that half a new note never takes the place of the old one."""
    reads = tmp_path / "test_reads.json"
    checks.h4_record_held_out_read(reads, PAIRS, "one", ROUND)
    assert [path.name for path in tmp_path.iterdir()] == ["test_reads.json"]
    before = reads.read_bytes()
    write_text = Path.write_text

    def half(path, text, **options):
        write_text(path, text[: len(text) // 2], **options)
        raise OSError("made-up: no space left")

    monkeypatch.setattr(Path, "write_text", half)
    with pytest.raises(OSError, match="made-up"):
        checks.h4_record_held_out_read(reads, PAIRS, "one", ROUND)
    assert reads.read_bytes() == before


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"[{",
        b"\xff",
        b"{}",
        b"[1]",
        b'[{"round_id": "one"}]',
        b'[{"record_sha256": "one"}]',
    ],
)
def test_h4_refuses_a_broken_note_and_leaves_it(tmp_path, content) -> None:
    """Check that a note that can't be read is a failed check, not another error."""
    reads = tmp_path / "test_reads.json"
    reads.write_bytes(content)
    with pytest.raises(CheckError, match="test_reads.json, is broken"):
        checks.h4_held_out_unread(reads, PAIRS, ROUND)
    with pytest.raises(CheckError, match="test_reads.json, is broken"):
        checks.h4_record_held_out_read(reads, PAIRS, "one", ROUND)
    assert reads.read_bytes() == content


def test_h6_passes_and_fails_on_a_changed_byte(tmp_path) -> None:
    """Check that one changed byte of a weight file is found."""
    weight = tmp_path / "model.safetensors"
    weight.write_bytes(b"weights")
    digest = hashlib.sha256(b"weights").hexdigest()
    checks.h6_weight_hashes({str(weight): digest})
    weight.write_bytes(b"weightz")
    with pytest.raises(CheckError) as caught:
        checks.h6_weight_hashes({str(weight): digest})
    assert caught.value.check_id == "H-6"


def test_h6_fails_when_the_file_is_missing(tmp_path) -> None:
    """Check that a missing weight file is refused."""
    with pytest.raises(CheckError):
        checks.h6_weight_hashes({str(tmp_path / "absent.bin"): "0" * 64})


def entries(count: int) -> list[dict]:
    """Return ``count`` made-up checkpoints with different seeds and weights."""
    return [{"seed": n, "weights_sha256": str(n) * 64} for n in range(1, count + 1)]


@pytest.mark.parametrize("count", [1, 5])
def test_h7_takes_one_checkpoint_or_five(count) -> None:
    """Check the two allowed numbers."""
    checks.h7_checkpoints(entries(count), 1)


@pytest.mark.parametrize("count", [0, 2, 4, 6])
def test_h7_refuses_another_number(count) -> None:
    """Check that no other number is taken."""
    with pytest.raises(CheckError, match="checkpoints listed"):
        checks.h7_checkpoints(entries(count), 1)


def test_h7_refuses_repeats_and_an_unlisted_result() -> None:
    """Check a repeated seed, repeated weights and a result seed not listed."""
    same_seed = entries(5)
    same_seed[4]["seed"] = 1
    with pytest.raises(CheckError, match="seed is listed twice"):
        checks.h7_checkpoints(same_seed, 1)
    same_weights = entries(5)
    same_weights[4]["weights_sha256"] = same_weights[0]["weights_sha256"]
    with pytest.raises(CheckError, match="same checkpoint is listed twice"):
        checks.h7_checkpoints(same_weights, 1)
    with pytest.raises(CheckError, match="result_seed"):
        checks.h7_checkpoints(entries(5), 9)


def test_h7_compares_the_checkpoints_topics_in_order(tmp_path) -> None:
    """Check the topic list of a checkpoint's config.json."""
    names = {"id2label": {"0": "housing", "1": "taxes"}}
    (tmp_path / "config.json").write_text(json.dumps(names), encoding="utf-8")
    checks.h7_checkpoint_topics(tmp_path, ["housing", "taxes"])
    with pytest.raises(CheckError, match="differ"):
        checks.h7_checkpoint_topics(tmp_path, ["taxes", "housing"])
    with pytest.raises(CheckError, match="no topic list"):
        checks.h7_checkpoint_topics(tmp_path / "absent", ["housing", "taxes"])
