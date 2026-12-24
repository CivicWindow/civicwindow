"""The harness command on made-up records, with a fake in place of the model.

No model and no network. Each refusal of a held-out score has its own test, which fails
without that check: the run would exit 0 or 3, or print another message.
"""

import csv
import errno
import json
import os
import re
from pathlib import Path

import pytest

from ml.evaluation import config, harness, inputs, lanes, provenance, stoprules
from ml.labelling import build_rows as br

TOPICS = ["housing", "taxes", "schools"]
HELD = 100
# The line beside the figures and the threshold, for 4 label errors of 100
NOTE = (
    "Label error, measured on the held-out records: 4 of 100, rate 0.0400, "
    "95% Wilson interval [0.0157, 0.0984]."
)
LANE = """gpu = "none"
cpu_socket = 0
memory_cap_gb = 32
start_utc = "2026-12-02T00:00:00Z"
hard_time_limit_min = 60

[stop_rule]
gpu_temp_c = 83
min_free_gb = 0

[run_plan]
path = "made-up/plan.md"
sha256 = "{digest}"
"""


def write_text(path, text) -> None:
    """Write UTF-8 text with LF line ends."""
    path.write_text(text, encoding="utf-8", newline="\n")


def json_lines(rows) -> str:
    """Return the rows as JSON Lines."""
    return "".join(json.dumps(row) + "\n" for row in rows)


def record_rows() -> list[dict]:
    """Return 120 made-up records: the first 100 held out, the rest for training."""
    rows = []
    for number in range(120):
        labels = [] if number % 10 == 9 else [TOPICS[number % 3]]
        about = labels[0] if labels else "nothing"
        rows.append(
            {
                "client": f"client{number % 2}",
                "id": f"rec-{number:03d}",
                "side": "held_out" if number < HELD else "train",
                "labels": labels,
                "title": f"made-up notice {number} about {about}",
            }
        )
    return rows


def owner_row(record: dict) -> dict:
    """Return the owner's row for a record: both reviews agree with the label file."""
    return {
        "client": record["client"],
        "id": record["id"],
        "blind_labels": list(record["labels"]),
        "settled_labels": list(record["labels"]),
        "reviewed_at": "2026-12-23T20:00:00Z",
        "differed": False,
    }


def differ(*rows: dict) -> None:
    """Mark owner's rows as differing from the label file before the settling."""
    for row in rows:
        row["differed"] = True


def label_row(record: dict) -> dict:
    """Return the label file's row for a record."""
    return {
        "id": record["id"],
        "client": record["client"],
        "labels": record["labels"],
        "label_source": "reviewed",
        "decision": "confirm" if record["labels"] else "none_fits",
        "reason_code": "",
    }


class Round:
    """A made-up round in a folder: change its parts, ``write()``, then ``run()``."""

    def __init__(self, folder) -> None:
        """Start from a round that passes every check."""
        self.folder = folder
        self.rows = record_rows()
        self.owner = [owner_row(r) for r in self.rows[:HELD]]
        # The rows of the settled file; None lists each record marked as differed.
        self.settled: list[dict] | None = None
        self.unlabelled = ""
        # The labels' header: keys that replace the right ones, or the file's text.
        self.header: dict | str = {}
        self.checkpoints = [self.checkpoint(1)]
        self.validated: list[dict] = []
        self.training = {"max_length": 16, "batch_size": 8, "fp16": False}
        self.score_changes: dict = {}
        self.values = {
            "round_id": "made-up",
            "code_commit": "abc123",
            "evaluate_test": True,
            "threshold": 0.5,
            "topics": TOPICS,
            "precision": "fp32",
            "max_length": 16,
            "batch_size": 8,
            "bootstrap_resamples": 20,
            "bootstrap_seed": 7,
            "result_seed": 1,
            "labels": "labels.jsonl",
            "labels_header": "labels_header.json",
            "split": "split.csv",
            "corpus": "corpus.jsonl",
            "owner_file": "owner.jsonl",
            "settled_file": "settled.csv",
            "training_config": "training.toml",
        }

    def checkpoint(self, seed: int, weights: str = "") -> dict:
        """Make a checkpoint folder and return its table for the round file."""
        folder = self.folder / f"ck{seed}"
        folder.mkdir(exist_ok=True)
        path = folder / "model.safetensors"
        path.write_bytes((weights or f"made-up weights {seed}").encode())
        names = {str(i): topic for i, topic in enumerate(TOPICS)}
        write_text(folder / "config.json", json.dumps({"id2label": names}))
        digest = provenance.sha256_file(path)
        return {"seed": seed, "folder": folder.name, "weights_sha256": digest}

    def validation(self, records: list[dict]) -> None:
        """Name a validation list in the round."""
        self.validated = records
        lines = "".join(f"{r['client']},{r['id']}\n" for r in records)
        write_text(self.folder / "validation.csv", "client,id\n" + lines)
        self.values["validation_records"] = "validation.csv"

    def score(self, table: dict) -> dict:
        """Write score.json of a checkpoint's training run and return its two keys."""
        folder = self.folder / table["folder"]
        score = {
            "seeds": {"seed": table["seed"], "threads": 2},
            "config_sha256": provenance.sha256_file(self.folder / "training.toml"),
            "eval_ids": [r["id"] for r in self.validated],
            "checkpoint_files": {
                p.name: provenance.sha256_file(p) for p in folder.iterdir()
            },
        }
        score.update(self.score_changes)
        name = f"score{table['seed']}.json"
        write_text(self.folder / name, json.dumps(score))
        digest = provenance.sha256_file(self.folder / name)
        return {"score_file": name, "score_file_sha256": digest}

    def write(self) -> "Round":
        """Write every file of the round, with the pins of what was written."""
        labelled = [r for r in self.rows if r["id"] != self.unlabelled]
        write_text(self.folder / "labels.jsonl", json_lines(map(label_row, labelled)))
        header = self.header
        if isinstance(header, dict):
            right = {
                "labels_sha256": provenance.sha256_file(self.folder / "labels.jsonl"),
                "taxonomy_sha256": br.TAXONOMY_V1_SHA256,
            }
            header = json.dumps(right | header)
        write_text(self.folder / "labels_header.json", header)
        split = "".join(f"{r['client']},{r['id']},{r['side']},no\n" for r in self.rows)
        split_path = self.folder / self.values["split"]
        split_path.parent.mkdir(exist_ok=True)
        write_text(split_path, "client,id,split,second_review\n" + split)
        corpus = [{k: r[k] for k in ("id", "client", "title")} for r in self.rows]
        write_text(self.folder / "corpus.jsonl", json_lines(corpus))
        write_text(self.folder / "owner.jsonl", json_lines(self.owner))
        settled = self.settled
        if settled is None:
            settled = [r for r in self.owner if r.get("differed")]
        # The harness reads the client and the id of a row, not its labels.
        lines = "".join(f"{r.get('client')},{r.get('id')},none\n" for r in settled)
        write_text(self.folder / "settled.csv", "client,id,labels\n" + lines)
        values = dict(self.values)
        pinned = ("labels", "labels_header", "split", "corpus")
        for key in (*pinned, "owner_file", "settled_file"):
            if values.get(key):
                digest = provenance.sha256_file(self.folder / values[key])
                values.setdefault(f"{key}_sha256", digest)
        lines = [f"{k} = {json.dumps(v)}" for k, v in values.items() if v is not None]
        if not self.checkpoints:
            lines.append("checkpoints = []")
        settings = [f"{k} = {json.dumps(v)}\n" for k, v in self.training.items()]
        write_text(self.folder / "training.toml", "[train]\n" + "".join(settings))
        for table in self.checkpoints:
            lines += ["", "[[checkpoints]]"]
            keys = {**table, **self.score(table)}
            lines += [f"{k} = {json.dumps(v)}" for k, v in keys.items()]
        write_text(self.folder / "round.toml", "\n".join(lines) + "\n")
        write_text(self.folder / "LANE-001.toml", LANE.format(digest="a" * 64))
        return self

    def run(self, out: str = "out") -> int:
        """Run the command on this round."""
        arguments = ["--round", str(self.folder / "round.toml")]
        arguments += ["--lane", str(self.folder / "LANE-001.toml")]
        arguments += ["--out", str(self.folder / out)]
        return harness.main(arguments)

    def results(self, out: str = "out") -> list[dict]:
        """Read the results table that the run wrote."""
        path = self.folder / out / "results.csv"
        with path.open(newline="", encoding="utf-8") as file:
            return list(csv.DictReader(file))

    def summary(self, out: str = "out") -> str:
        """Read the summary that the run wrote."""
        return (self.folder / out / "summary.md").read_text(encoding="utf-8")


def values_of(rows: list[dict], split: str = "held_out", seed: str = "1") -> dict:
    """Return ``{metric: value}`` for one checkpoint on one split."""
    return {
        r["metric"]: float(r["value"])
        for r in rows
        if r["split"] == split and r["seed"] == seed
    }


def fake_predict(folder, texts, settings) -> list[list[float]]:
    """Give 0.9 to each topic that a made-up title names, else 0.1."""
    return [[0.9 if topic in text else 0.1 for topic in TOPICS] for text in texts]


def failing_on(records: list[dict]):
    """Return a fake model that fails on a text of one of ``records``."""
    titles = {r["title"] for r in records}

    def fake(folder, texts, settings):
        if titles & set(texts):
            raise RuntimeError("made-up failure")
        return fake_predict(folder, texts, settings)

    return fake


@pytest.fixture
def seen(monkeypatch) -> list:
    """Put the fake in place of the model and collect the texts it is given."""
    texts_seen: list[str] = []

    def fake(folder, texts, settings):
        texts_seen.extend(texts)
        return fake_predict(folder, texts, settings)

    monkeypatch.setattr(harness.classifier, "predict", fake)
    return texts_seen


@pytest.fixture(autouse=True)
def asked(monkeypatch, tmp_path) -> list:
    """Stand in for torch's settings, and keep the note in the test's folder."""
    threads_asked: list[int] = []

    def prepare(threads):
        threads_asked.append(threads)
        return {"threads": threads, "deterministic": True}

    monkeypatch.setattr(harness, "REPO", tmp_path)
    monkeypatch.setattr(harness, "LOCAL_ROOT", tmp_path)
    monkeypatch.setattr(harness.classifier, "prepare", prepare)
    return threads_asked


def assert_refused(made: Round, seen: list, capsys, words: str) -> None:
    """Check for exit 2 with ``words``, before any held-out text or read record."""
    assert made.run() == 2
    assert words in capsys.readouterr().err
    held = {r["title"] for r in made.rows if r["side"] == "held_out"}
    assert not held & set(seen)
    assert not (made.folder / "test_reads.json").exists()


# A full review: the held-out score is made.


def test_a_full_review_gives_one_held_out_score(tmp_path, seen) -> None:
    """Check the clean round: exit 0, one read on record, label error beside it."""
    made = Round(tmp_path).write()
    assert made.run() == 0
    rows = made.results()
    assert {r["split"] for r in rows} == {"held_out"}
    assert all(r["run_status"] == "ok" and r["label_err_high"] for r in rows)
    values = values_of(rows)
    assert values["macro_f1"] == 1.0
    assert values["precision:taxes"] == 1.0
    assert values["share_below"] == pytest.approx(0.7)
    assert values["rows_without_topic"] == 10
    reads = json.loads((tmp_path / "test_reads.json").read_text(encoding="utf-8"))
    assert [r["round_id"] for r in reads] == ["made-up"]
    path = tmp_path / "out" / "provenance.json"
    prov = json.loads(path.read_text(encoding="utf-8"))
    digest = provenance.sha256_file(tmp_path / "test_reads.json")
    assert prov["test_reads_sha256"] == digest
    assert prov["inputs"]["owner_file_sha256"] != "none"
    assert prov["inputs"]["settled_file_sha256"] != "none"
    summary = made.summary()
    assert "chosen threshold: 0.5" in summary
    assert "records with no topic at or above it: 10 of 100" in summary
    assert "the spread between seeds was not measured" in summary


def test_no_output_names_a_record_or_a_title(tmp_path, seen, capsys) -> None:
    """Check that outputs and messages carry no id and no title."""
    made = Round(tmp_path)
    made.validation(made.rows[HELD:])
    made.owner[0]["blind_labels"] = []  # one record that the settled file names
    differ(made.owner[0])
    made.write()
    assert made.run() == 0
    written = "".join(
        p.read_text(encoding="utf-8") for p in (tmp_path / "out").iterdir()
    )
    written += (tmp_path / "test_reads.json").read_text(encoding="utf-8")
    captured = capsys.readouterr()
    written += captured.out + captured.err
    assert "rec-" not in written
    assert "made-up notice" not in written


# Each refusal of a held-out score.


@pytest.mark.parametrize(
    ("name", "words"),
    [
        ("split.csv", "the split file is not the one the round file pins"),
        ("labels.jsonl", "the labels file is not the one the round file pins"),
        ("owner.jsonl", "the owner's file is not the one the round file pins"),
        ("settled.csv", "the settled file is not the one the round file pins"),
        ("corpus.jsonl", "the corpus file is not the one the round file pins"),
        ("score1.json", "the score file is not the one the round file pins"),
        # An added empty line leaves the header right in all else: only the pin sees it.
        ("labels_header.json", "labels header file is not the one the round file pins"),
    ],
)
def test_a_file_other_than_the_pinned_one_is_refused(
    tmp_path, seen, capsys, name, words
) -> None:
    """Check each pin: one added empty line is enough."""
    made = Round(tmp_path).write()
    path = tmp_path / name
    path.write_bytes(path.read_bytes() + b"\n")
    assert_refused(made, seen, capsys, words)


@pytest.mark.parametrize(
    ("name", "words"),
    [
        ("owner.jsonl", "cannot read the owner's file"),
        ("settled.csv", "cannot read the settled file"),
        ("corpus.jsonl", "cannot read the corpus file"),
        ("score1.json", "cannot read the score file"),
        ("training.toml", "cannot read the training settings file"),
    ],
)
def test_a_missing_pinned_file_is_refused(tmp_path, seen, capsys, name, words) -> None:
    """Check that a pinned file that is not there stops the round."""
    made = Round(tmp_path).write()
    (tmp_path / name).unlink()
    assert_refused(made, seen, capsys, words)


def test_a_split_without_100_held_out_records_is_refused(
    tmp_path, seen, capsys
) -> None:
    """Check that 99 held-out records are refused though all 99 are reviewed."""
    made = Round(tmp_path)
    made.rows[0]["side"] = "train"
    del made.owner[0]
    made.write()
    assert_refused(made, seen, capsys, "holds 99 held-out records, not 100")


def test_a_check_round_refuses_a_split_without_held_out_records(
    tmp_path, seen, capsys
) -> None:
    """Check that the held-out records can't be scored as training ones by mistake."""
    made = Round(tmp_path)
    for row in made.rows[:HELD]:
        row["side"] = "train"
    made.validation(made.rows[:HELD])
    made.values["evaluate_test"] = False
    made.write()
    assert_refused(made, seen, capsys, "holds 0 held-out records, not 100")
    assert seen == []


def test_99_reviewed_pairs_are_refused(tmp_path, seen, capsys) -> None:
    """Check that one record without the owner's review stops the score."""
    made = Round(tmp_path)
    made.owner.pop()
    made.write()
    assert_refused(made, seen, capsys, "1 record(s) missing, 0 not held out")


def test_a_pair_that_is_not_held_out_is_refused(tmp_path, seen, capsys) -> None:
    """Check that a review of a training record is refused."""
    made = Round(tmp_path)
    made.owner.append(owner_row(made.rows[110]))
    made.write()
    assert_refused(made, seen, capsys, "0 record(s) missing, 1 not held out")


def test_a_pair_listed_twice_is_refused(tmp_path, seen, capsys) -> None:
    """Check that the same pair twice is refused."""
    made = Round(tmp_path)
    made.owner.append(dict(made.owner[0]))
    made.write()
    assert_refused(made, seen, capsys, "repeat a pair")


@pytest.mark.parametrize(
    ("key", "value", "words"),
    [
        ("blind_labels", None, "have no blind labels"),
        ("blind_labels", "housing", "have no blind labels"),
        ("settled_labels", None, "have no settled labels"),
        ("reviewed_at", None, "have no review time"),
        ("reviewed_at", "yesterday", "have no review time"),
        ("settled_labels", ["weather"], "a topic the round doesn't list"),
        ("id", None, "lack a client or an id"),
        ("differed", None, 'have no true or false under "differed"'),
        ("differed", "true", 'have no true or false under "differed"'),
        ("differed", 1, 'have no true or false under "differed"'),
    ],
)
def test_an_incomplete_owner_row_is_refused(
    tmp_path, seen, capsys, key, value, words
) -> None:
    """Check each missing or unusable field of one owner row."""
    made = Round(tmp_path)
    made.owner[3][key] = value
    made.write()
    assert_refused(made, seen, capsys, words)


@pytest.mark.parametrize(
    "key", ["blind_labels", "settled_labels", "reviewed_at", "differed"]
)
def test_an_absent_owner_key_is_refused(tmp_path, seen, capsys, key) -> None:
    """Check that an absent key is refused like a null one."""
    made = Round(tmp_path)
    del made.owner[3][key]
    made.write()
    assert_refused(made, seen, capsys, "held-out record(s) have no")


def test_a_held_out_record_without_a_label_row_is_refused(
    tmp_path, seen, capsys
) -> None:
    """Check that every held-out record needs a row in the label file."""
    made = Round(tmp_path)
    made.unlabelled = "rec-003"
    made.write()
    assert_refused(made, seen, capsys, "no row in the label file")


def test_a_record_of_the_split_without_a_title_is_refused(
    tmp_path, seen, capsys
) -> None:
    """Check that a record with a blank title stops the round."""
    made = Round(tmp_path)
    made.rows[3]["title"] = "  "
    made.write()
    assert made.run() == 2
    assert "have no title" in capsys.readouterr().err
    assert seen == []


def test_a_held_out_title_in_training_is_refused(tmp_path, seen, capsys) -> None:
    """Check the leak refusal: a count, no hash and no id."""
    made = Round(tmp_path)
    made.rows[110]["title"] = "  " + made.rows[7]["title"].upper()
    made.write()
    assert made.run() == 2
    err = capsys.readouterr().err
    assert "1 held-out text(s) also in ['train']" in err
    assert not re.search(r"[0-9a-f]{8}", err)
    assert "rec-" not in err
    assert seen == []
    assert not (tmp_path / "test_reads.json").exists()


def test_a_label_error_above_10_percent_stops_nothing(tmp_path, seen) -> None:
    """Check 5 of 100: the read happens, and the files give the figure."""
    made = Round(tmp_path)
    differ(*made.owner[:5])  # settled for the blind answer: the answers are equal now
    made.write()
    assert made.run() == 0
    rows = made.results()
    assert all(float(r["label_err_high"]) > 0.10 for r in rows)
    assert {r["label_err_method"] for r in rows} == {"wilson_95"}
    assert "records that differ: 5 of 100" in made.summary()


def test_each_record_marked_as_differed_is_one_error(tmp_path, seen) -> None:
    """Check that each record marked as differed is one label error."""
    made = Round(tmp_path)
    for row in made.owner[:2]:
        row["blind_labels"] = []
    differ(*made.owner[:4])  # two more were settled for the blind answer
    made.write()
    assert made.run() == 0
    summary = made.summary()
    assert "records that differ: 4 of 100" in summary
    assert "differed from the label file before anything was settled" in summary
    assert "95% Wilson interval [0.0157, 0.0984]" in summary
    assert values_of(made.results())["macro_f1"] == 1.0
    assert {r["label_err_method"] for r in made.results()} == {"wilson_95"}


def test_the_morning_report_lists_every_input_hash(tmp_path, seen) -> None:
    """Check the lane file, the validation list and each of five weight files."""
    made = Round(tmp_path)
    made.validation(made.rows[HELD:])
    made.checkpoints = [made.checkpoint(s) for s in (1, 2, 3, 4, 5)]
    made.write()
    assert made.run() == 0
    report = made.summary().split("## Morning report")[1]
    path = tmp_path / "out" / "provenance.json"
    prov = json.loads(path.read_text(encoding="utf-8"))
    hashed = [prov["round_file_sha256"], prov["lane"]["sha256"]]
    hashed += [*prov["inputs"].values(), *prov["checkpoints"].values()]
    assert [digest for digest in hashed if digest not in report] == []
    header = provenance.sha256_file(tmp_path / "labels_header.json")
    assert prov["inputs"]["labels_header_sha256"] == header


# The label file's header names the topic list that the labels were made with.


def test_the_topic_list_is_the_one_that_build_rows_takes() -> None:
    """Check that the two constants for topic list version 1 are one value."""
    assert inputs.TAXONOMY_V1_SHA256 == br.TAXONOMY_V1_SHA256


@pytest.mark.parametrize(
    "header, words",
    [
        ({"taxonomy_sha256": "b" * 64}, "does not name topic list version 1"),
        ({"taxonomy_sha256": None}, "does not name topic list version 1"),
        ({"labels_sha256": "b" * 64}, "is for another label file"),
        ("[]", "the labels header is not an object"),
        ("{", "the labels header is not JSON"),
    ],
)
def test_labels_without_a_header_of_version_1_are_refused(
    tmp_path, seen, capsys, header, words
) -> None:
    """Check that the header names version 1 and the label file the round pins."""
    made = Round(tmp_path)
    made.header = header
    made.write()
    assert_refused(made, seen, capsys, words)


# Near repeats: titles that training's split keeps together, here on both sides.


def distinct_training_titles(made: Round) -> None:
    """Give each training record a title that is near no other title."""
    for number, row in enumerate(made.rows[HELD:]):
        row["title"] = "training entry " + "xy"[number % 2] * (number + 3)


def near_count(made: Round) -> tuple[int, str]:
    """Run the round; return the count in provenance.json, and the summary."""
    assert made.run() == 0
    path = made.folder / "out" / "provenance.json"
    prov = json.loads(path.read_text(encoding="utf-8"))
    # Not training's name: there a count above 0 is a fault, and here it is not.
    assert "eval_rows_near_in_train" not in prov
    return prov["held_out_rows_near_in_train"], made.summary()


def test_no_near_repeat_is_counted_as_none(tmp_path, seen) -> None:
    """Check that titles far apart give the count 0, in both files."""
    made = Round(tmp_path)
    distinct_training_titles(made)
    made.write()
    count, summary = near_count(made)
    assert count == 0
    assert "near repeat on the training side: 0 of 100" in summary


def test_held_out_records_with_a_near_repeat_are_counted(tmp_path, seen) -> None:
    """Check that records are counted, not pairs, and that nothing is refused."""
    made = Round(tmp_path)
    distinct_training_titles(made)
    # Three training titles that differ from held-out titles by their number only.
    # The third is a validation record, and the only one near its held-out titles.
    made.rows[HELD]["title"] = "made-up notice 7777 about housing"
    made.rows[HELD + 1]["title"] = "made-up notice 8888 about housing"
    made.rows[HELD + 2]["title"] = "made-up notice 9999 about taxes"
    made.validation([made.rows[HELD + 2]])
    made.write()
    count, summary = near_count(made)
    near = (["housing"], ["taxes"])
    wanted = sum(row["labels"] in near for row in made.rows[:HELD])
    assert count == wanted > 1
    assert f"near repeat on the training side: {wanted} of 100" in summary


def test_a_broken_note_of_the_read_is_a_failed_check(tmp_path, seen, capsys) -> None:
    """Check exit 2 and a clear message, with no held-out text read."""
    made = Round(tmp_path).write()
    write_text(tmp_path / "test_reads.json", "[{")
    assert made.run() == 2
    assert "test_reads.json, is broken" in capsys.readouterr().err
    held = {r["title"] for r in made.rows if r["side"] == "held_out"}
    assert not held & set(seen)


def test_a_check_round_needs_the_header_too(tmp_path, seen, capsys) -> None:
    """Check that a round with validation records only is refused the same way."""
    made = Round(tmp_path)
    made.values["evaluate_test"] = False
    made.validation(made.rows[HELD:])
    made.header = {"taxonomy_sha256": "b" * 64}
    made.write()
    assert_refused(made, seen, capsys, "does not name topic list version 1")
    assert seen == []


def test_the_label_error_stands_beside_the_figures_and_the_threshold(
    tmp_path, seen
) -> None:
    """Check the one line in its three places: two headings and the threshold."""
    made = Round(tmp_path)
    made.validation(made.rows[HELD:])
    differ(*made.owner[:4])
    made.write()
    assert made.run() == 0
    summary = made.summary()
    for heading in ("validation (20 records)", "held-out (100 records)"):
        assert f"## Result checkpoint, {heading}\n\n{NOTE}\n" in summary
    assert f"- chosen threshold: 0.5. {NOTE}\n" in summary
    assert summary.count(NOTE) == 3


def test_a_round_without_the_measurement_says_so_in_the_same_places(
    tmp_path, seen
) -> None:
    """Check a validation-only round: it has no held-out figures, so two places."""
    made = Round(tmp_path)
    made.validation(made.rows[HELD:])
    made.values["evaluate_test"] = False
    made.write()
    assert made.run() == 0
    summary = made.summary()
    note = "Label error: not measured in this round."
    assert f"## Result checkpoint, validation (20 records)\n\n{note}\n" in summary
    assert f"- chosen threshold: 0.5. {note}\n" in summary
    assert summary.count(note) == 2
    assert "## Label error" not in summary


@pytest.mark.parametrize(
    ("held_out", "note"),
    [(True, NOTE), (False, "Label error: not measured in this round.")],
)
def test_the_label_error_stands_under_the_headings_of_the_spread(
    tmp_path, seen, held_out, note
) -> None:
    """Check the line under each sub-heading of the spread between five seeds."""
    made = Round(tmp_path)
    made.validation(made.rows[HELD:])
    differ(*made.owner[:4])
    made.values["evaluate_test"] = held_out
    made.checkpoints = [made.checkpoint(s) for s in (1, 2, 3, 4, 5)]
    made.write()
    assert made.run() == 0
    summary = made.summary()
    headings = ["validation", "held-out"] if held_out else ["validation"]
    for heading in headings:
        assert f"### {heading}, 5 checkpoints\n\n{note}\n\n| figure |" in summary


@pytest.mark.parametrize("blind", [[], None], ids=["for-the-file", "for-the-blind"])
def test_a_differing_record_without_a_settled_row_is_refused(
    tmp_path, seen, capsys, blind
) -> None:
    """Check each record marked as differed, whichever answer it was settled for."""
    made = Round(tmp_path)
    if blind is not None:
        made.owner[0]["blind_labels"] = blind
    differ(made.owner[0])
    made.settled = []
    made.write()
    assert_refused(made, seen, capsys, "1 record(s) without a row, 0 row(s) for")


def test_a_settled_row_of_a_record_that_did_not_differ_is_refused(
    tmp_path, seen, capsys
) -> None:
    """Check that a row too many, which would raise the label error, is refused."""
    made = Round(tmp_path)
    made.settled = made.owner[:1]
    made.write()
    words = "0 record(s) without a row, 1 row(s) for a record not marked as differed"
    assert_refused(made, seen, capsys, words)


def test_an_unlike_blind_answer_of_a_record_not_marked_is_refused(
    tmp_path, seen, capsys
) -> None:
    """Check that the mark cannot deny what the two answers show."""
    made = Round(tmp_path)
    made.owner[0]["blind_labels"] = []
    made.settled = made.owner[:1]
    made.write()
    assert_refused(made, seen, capsys, "1 record(s) not marked as differed")


def test_a_settled_row_that_is_not_held_out_is_refused(tmp_path, seen, capsys) -> None:
    """Check that a settled file of other records is refused."""
    made = Round(tmp_path)
    made.settled = [made.rows[110]]
    made.write()
    assert_refused(made, seen, capsys, "1 row(s) not held out")


def test_settled_labels_that_differ_from_the_label_file_are_refused(
    tmp_path, seen, capsys
) -> None:
    """Check that the owner's file and the label file must hold one truth."""
    made = Round(tmp_path)
    made.owner[0]["settled_labels"] = []
    differ(made.owner[0])  # so that the settled file names it
    made.write()
    assert_refused(made, seen, capsys, "settled labels differ from the file")


# The held-out read: for one round file only, which may run again.


def test_a_second_read_of_the_same_records_is_refused(tmp_path, seen, capsys) -> None:
    """Check that another round file gets no read, also with the split rewritten."""
    made = Round(tmp_path).write()
    assert made.run() == 0
    held = {r["title"] for r in made.rows[:HELD]}
    seen.clear()
    made.rows.reverse()
    made.values["threshold"] = 0.4  # one changed value: another round file
    made.write()
    assert made.run("out2") == 2
    assert "by another round file is already on record" in capsys.readouterr().err
    assert not held & set(seen)


def test_another_results_folder_allows_no_second_read(tmp_path, seen, capsys) -> None:
    """Check that the note stands in the project's folder, wherever --out points."""
    made = Round(tmp_path)
    made.values["split"] = "frozen/split.csv"
    made.write()
    assert made.run() == 0
    assert not (tmp_path / "frozen" / "test_reads.json").exists()
    assert (tmp_path / "test_reads.json").exists()
    seen.clear()
    made.values["threshold"] = 0.4  # one changed value: another round file
    made.write()
    assert made.run("elsewhere/out") == 2
    assert "by another round file is already on record" in capsys.readouterr().err
    assert seen == []


def test_the_same_round_file_runs_again_with_the_same_figures(tmp_path, seen) -> None:
    """Check a repeat into a second folder: same figures, and an entry of its own."""
    made = Round(tmp_path).write()
    assert made.run() == 0
    assert made.run("again") == 0
    first, second = made.results(), made.results("again")
    columns = ("metric", "value", "ci_low", "ci_high")
    assert [[r[c] for c in columns] for r in first] == [
        [r[c] for c in columns] for r in second
    ]
    assert "held-out records: read\n" in made.summary()
    note = "held-out records: read again with the same round file\n"
    assert note in made.summary("again")
    note_path = tmp_path / "test_reads.json"
    reads = json.loads(note_path.read_text(encoding="utf-8"))
    assert [r["round_sha256"] for r in reads] == [first[0]["round_sha256"]] * 2
    path = tmp_path / "again" / "provenance.json"
    prov = json.loads(path.read_text(encoding="utf-8"))
    assert prov["test_reads_sha256"] == provenance.sha256_file(note_path)


# The note's places: every handoff/local from the repository up.


def project(tmp_path) -> tuple:
    """Make a clone in a project; return it, the folder above and the nearer one."""
    clone = tmp_path / "project" / "seat" / "clone"
    clone.mkdir(parents=True)
    above = tmp_path / "project" / "handoff" / "local"
    above.mkdir(parents=True)
    return clone, above, clone / "handoff" / "local"


def start_in(monkeypatch, clone) -> None:
    """Set the harness's two places as a new run from ``clone`` would."""
    monkeypatch.setattr(harness, "REPO", clone)
    monkeypatch.setattr(harness, "LOCAL_ROOT", config.find_local_root(clone))


def another_round_file(made: Round) -> None:
    """Change one value of the round, so that it is another round file."""
    made.values["threshold"] = 0.4
    made.write()


@pytest.mark.parametrize("first_in", ["above", "nearer"])
def test_a_read_noted_in_either_folder_refuses_another_round_file(
    tmp_path, seen, capsys, monkeypatch, first_in
) -> None:
    """Check both folders there: the note in one of them, the other one empty."""
    clone, above, nearer = project(tmp_path)
    if first_in == "nearer":
        nearer.mkdir(parents=True)
    start_in(monkeypatch, clone)
    made = Round(tmp_path).write()
    assert made.run() == 0
    nearer.mkdir(parents=True, exist_ok=True)  # for "above": it appears after the read
    start_in(monkeypatch, clone)
    seen.clear()
    another_round_file(made)
    assert made.run("out2") == 2
    assert "by another round file is already on record" in capsys.readouterr().err
    assert seen == []
    noted, empty = (above, nearer) if first_in == "above" else (nearer, above)
    assert (noted / "test_reads.json").exists()
    assert not (empty / "test_reads.json").exists()


def test_a_repeat_past_a_nearer_folder_names_where_it_is_noted(
    tmp_path, seen, capsys, monkeypatch
) -> None:
    """Check the repeat, where the new entry goes, and that no full path is written."""
    clone, above, nearer = project(tmp_path)
    start_in(monkeypatch, clone)
    made = Round(tmp_path).write()
    assert made.run() == 0
    first_said = capsys.readouterr().err
    assert "(H-4) in ../../handoff/local/test_reads.json\n" in first_said
    nearer.mkdir(parents=True)
    start_in(monkeypatch, clone)
    assert made.run("again") == 0
    said = capsys.readouterr().err
    assert "(H-4) in handoff/local/test_reads.json\n" in said
    summary = made.summary("again")
    assert "held-out records: read again with the same round file\n" in summary
    line = "note of the held-out read, from the repository: "
    assert f"- {line}handoff/local/test_reads.json\n" in summary
    assert f"- {line}../../handoff/local/test_reads.json\n" in made.summary()
    for folder in (above, nearer):
        note = json.loads((folder / "test_reads.json").read_text(encoding="utf-8"))
        assert len(note) == 1
    for text in (first_said, said, summary, made.summary()):
        assert str(tmp_path) not in text and tmp_path.as_posix() not in text


@pytest.mark.parametrize(
    ("fault", "words"),
    [
        ("denied", "../../handoff/local can't be looked at (PermissionError)"),
        ("nowhere", "../../handoff/local can't be looked at (FileNotFoundError)"),
        ("a folder", "../../handoff/local/test_reads.json, can't be read"),
        ("broken", "../../handoff/local/test_reads.json, is broken"),
    ],
)
def test_what_cannot_be_read_above_is_no_first_read(
    tmp_path, seen, capsys, monkeypatch, fault, words
) -> None:
    """Check a folder or a note above that can't be read, beside an empty nearer one."""
    clone, above, nearer = project(tmp_path)
    nearer.mkdir(parents=True)
    if fault == "a folder":
        (above / "test_reads.json").mkdir()
    elif fault == "broken":
        write_text(above / "test_reads.json", "[{")
    else:
        # "denied": no right to look. "nowhere": the name is there, what it names not.
        name, code = ("lstat", errno.EACCES)
        if fault == "nowhere":
            name, code = ("stat", errno.ENOENT)
        real = getattr(os, name)

        def refused(path, *args, **kwargs):
            if isinstance(path, str | os.PathLike) and Path(path) == above:
                raise OSError(code, "made-up")
            return real(path, *args, **kwargs)

        monkeypatch.setattr(os, name, refused)
    start_in(monkeypatch, clone)
    made = Round(tmp_path).write()
    assert made.run() == 2
    said = capsys.readouterr().err
    assert "CHECK FAILED H-4" in said and words in said
    assert seen == []
    assert not (nearer / "test_reads.json").exists()


def test_a_run_with_five_checkpoints_notes_one_read(tmp_path, seen) -> None:
    """Check that a run and its repeat add one entry each, not one for a checkpoint."""
    made = Round(tmp_path)
    made.checkpoints = [made.checkpoint(s) for s in (1, 2, 3, 4, 5)]
    made.write()
    assert made.run() == 0
    assert made.run("again") == 0
    reads = json.loads((tmp_path / "test_reads.json").read_text(encoding="utf-8"))
    assert len(reads) == 2


def test_a_stop_after_the_preflight_uses_up_no_read(tmp_path, seen) -> None:
    """Check that a stop between the preflight and the first score notes no read."""
    made = Round(tmp_path).write()
    rules = stoprules.StopRules.from_lane(lanes.load_lane(tmp_path / "LANE-001.toml"))
    rules.min_free_gb = 50.0
    monitor = stoprules.Monitor(
        rules,
        tmp_path,
        0.0,
        lambda: 0.0,
        disk_reader=lambda path: 1.0 if seen else 100.0,  # full once a model has run
    )
    code = harness.run_round(
        tmp_path / "round.toml",
        tmp_path / "LANE-001.toml",
        tmp_path / "out",
        monitor=monitor,
    )
    assert code == 1
    assert set(seen) == {harness.PREFLIGHT_TEXT}
    assert not (tmp_path / "test_reads.json").exists()
    assert "not read: the run stopped" in made.summary()


def test_the_preflight_runs_a_full_batch(tmp_path, seen) -> None:
    """Check that a checkpoint takes a batch of the round's size before the read."""
    made = Round(tmp_path).write()
    assert made.run() == 0
    assert seen.count(harness.PREFLIGHT_TEXT) == made.values["batch_size"]


def test_an_error_after_the_note_still_says_the_read_is_on_record(
    tmp_path, seen, monkeypatch, capsys
) -> None:
    """Check that the operator is told when a failure has already used the read."""

    def broken(writer, row, run):
        raise OSError("made-up")

    monkeypatch.setattr(harness, "_write_run", broken)
    made = Round(tmp_path).write()
    assert made.run() == 3
    err = capsys.readouterr().err
    said = "the held-out read is on record (H-4) in test_reads.json\n"
    assert err == said + "ERROR OSError\n"


def test_a_checkpoint_that_does_not_run_uses_up_no_read(
    tmp_path, monkeypatch, capsys
) -> None:
    """Check that a model that cannot run stops the round before the read."""

    def broken(folder, texts, settings):
        raise OSError("made-up")

    monkeypatch.setattr(harness.classifier, "predict", broken)
    made = Round(tmp_path).write()
    assert made.run() == 2
    assert "a checkpoint does not run: OSError" in capsys.readouterr().err
    assert not (tmp_path / "test_reads.json").exists()


def test_a_failed_held_out_run_is_a_row_and_exits_1(tmp_path, monkeypatch) -> None:
    """Check that a failure after the read gives a failed row and keeps the read."""
    made = Round(tmp_path).write()
    fake = failing_on(made.rows[:HELD])
    monkeypatch.setattr(harness.classifier, "predict", fake)
    assert made.run() == 1
    rows = made.results()
    assert [r["run_status"] for r in rows] == ["failed"]
    assert rows[0]["error_text"] == "RuntimeError"
    assert (tmp_path / "test_reads.json").exists()
    assert "No run of the result checkpoint finished." in made.summary()


def test_a_failed_validation_run_leaves_the_held_out_set_unread(
    tmp_path, monkeypatch
) -> None:
    """Check that the read is not used up when a validation run fails."""
    made = Round(tmp_path)
    made.validation(made.rows[HELD:])
    made.write()
    fake = failing_on(made.rows[HELD:])
    monkeypatch.setattr(harness.classifier, "predict", fake)
    assert made.run() == 1
    assert not (tmp_path / "test_reads.json").exists()
    assert {r["split"] for r in made.results()} == {"validation"}


# The validation set is optional.


def test_a_validation_set_adds_its_own_rows_first(tmp_path, seen) -> None:
    """Check that a named validation list is scored before the held-out records."""
    made = Round(tmp_path)
    made.validation(made.rows[HELD:])
    made.write()
    assert made.run() == 0
    splits = [r["split"] for r in made.results()]
    assert splits.index("validation") < splits.index("held_out")
    assert values_of(made.results(), "validation")["macro_f1"] == 1.0
    assert seen.index(made.rows[HELD]["title"]) < seen.index(made.rows[0]["title"])


def test_a_validation_round_needs_no_owner_or_settled_file(tmp_path, seen) -> None:
    """Check a validation-only round: neither file and no read on record."""
    made = Round(tmp_path)
    made.validation(made.rows[HELD:])
    made.values["evaluate_test"] = False
    made.values["owner_file"] = None
    made.values["settled_file"] = None
    made.write()
    assert made.run() == 0
    assert {r["split"] for r in made.results()} == {"validation"}
    assert not (tmp_path / "test_reads.json").exists()
    held = {r["title"] for r in made.rows[:HELD]}
    assert not held & set(seen)
    assert "held-out records: not asked for" in made.summary()


def test_a_round_with_nothing_to_score_is_refused(tmp_path, seen, capsys) -> None:
    """Check that no validation set and no held-out read is refused."""
    made = Round(tmp_path)
    made.values["evaluate_test"] = False
    made.write()
    assert_refused(made, seen, capsys, "no score")


def test_a_held_out_record_in_the_validation_list_is_refused(
    tmp_path, seen, capsys
) -> None:
    """Check that the validation list stays on the training side."""
    made = Round(tmp_path)
    made.validation([made.rows[0], made.rows[110]])
    made.write()
    assert_refused(made, seen, capsys, "not on the training side")


# The threshold and the other keys that have no default.


@pytest.mark.parametrize(
    "key",
    [
        "threshold",
        "result_seed",
        "topics",
        "max_length",
        "batch_size",
        "owner_file",
        "settled_file",
        "labels_sha256",
        "split_sha256",
        "corpus_sha256",
        "owner_file_sha256",
        "settled_file_sha256",
        "labels_header",
        "labels_header_sha256",
        "training_config",
    ],
)
def test_a_round_without_a_deciding_key_is_refused(tmp_path, seen, capsys, key) -> None:
    """Check that the harness has no default for a key that decides a figure."""
    made = Round(tmp_path)
    made.values[key] = None
    made.write()
    assert_refused(made, seen, capsys, f"lacks {key}\n")


@pytest.mark.parametrize("threshold", [0.0, 1.0, 1, "0.5"])
def test_an_unusable_threshold_is_refused(tmp_path, seen, capsys, threshold) -> None:
    """Check that the threshold is a number inside (0, 1)."""
    made = Round(tmp_path)
    made.values["threshold"] = threshold
    made.write()
    assert_refused(made, seen, capsys, "threshold must be a number between 0 and 1")


def test_the_rounds_threshold_is_the_one_applied(tmp_path, seen) -> None:
    """Check that a higher threshold in the round file changes the figures."""
    made = Round(tmp_path)
    made.values["threshold"] = 0.95
    made.write()
    assert made.run() == 0
    values = values_of(made.results())
    assert values["macro_f1"] == 0.0
    assert values["share_below"] == 1.0
    assert {r["threshold"] for r in made.results()} == {"0.95"}


# One checkpoint, or five.


@pytest.mark.parametrize("count", [0, 2, 3, 4, 6])
def test_another_number_of_checkpoints_is_refused(
    tmp_path, seen, capsys, count
) -> None:
    """Check that only one or five checkpoints run."""
    made = Round(tmp_path)
    made.checkpoints = [made.checkpoint(s) for s in range(1, count + 1)]
    made.write()
    assert_refused(made, seen, capsys, f"{count} checkpoints listed")


def test_the_same_checkpoint_twice_is_refused(tmp_path, seen, capsys) -> None:
    """Check that two folders with the same weights count as one checkpoint."""
    made = Round(tmp_path)
    made.checkpoints = [made.checkpoint(s) for s in (1, 2, 3, 4)]
    made.checkpoints.append(made.checkpoint(5, weights="made-up weights 4"))
    made.write()
    assert_refused(made, seen, capsys, "listed twice")


def test_two_entries_on_one_folder_are_each_checked(tmp_path, seen, capsys) -> None:
    """Check that a false sha256 is found though a second entry has the true one."""
    made = Round(tmp_path)
    made.checkpoints = [made.checkpoint(s) for s in (1, 2, 3, 4)]
    true_entry = made.checkpoints[3]
    made.checkpoints[3] = dict(true_entry, weights_sha256="0" * 64)
    made.checkpoints.append(dict(true_entry, seed=5))
    made.write()
    assert_refused(made, seen, capsys, "sha256 mismatch")


def test_a_changed_weight_file_is_refused(tmp_path, seen, capsys) -> None:
    """Check that a weight file must match its pinned sha256."""
    made = Round(tmp_path).write()
    (tmp_path / "ck1" / "model.safetensors").write_bytes(b"other weights")
    assert_refused(made, seen, capsys, "H-6")


def test_a_checkpoint_with_other_topics_is_refused(tmp_path, seen, capsys) -> None:
    """Check that the checkpoint's outputs must be the round's topics, in order."""
    made = Round(tmp_path).write()
    names = {str(i): topic for i, topic in enumerate(reversed(TOPICS))}
    write_text(tmp_path / "ck1" / "config.json", json.dumps({"id2label": names}))
    assert_refused(made, seen, capsys, "topics differ")


def test_a_result_seed_that_is_not_listed_is_refused(tmp_path, seen, capsys) -> None:
    """Check that the result's checkpoint is one of those listed."""
    made = Round(tmp_path)
    made.values["result_seed"] = 9
    made.write()
    assert_refused(made, seen, capsys, "result_seed names no listed checkpoint")


def test_five_checkpoints_give_one_result_and_a_spread(tmp_path, monkeypatch) -> None:
    """Check that the named checkpoint is the result and the spread is over all five."""

    def fake(folder, texts, settings):
        if folder.endswith(("ck4", "ck5")):  # two checkpoints that find nothing
            return [[0.1] * len(TOPICS) for _ in texts]
        return fake_predict(folder, texts, settings)

    monkeypatch.setattr(harness.classifier, "predict", fake)
    made = Round(tmp_path)
    made.checkpoints = [made.checkpoint(s) for s in (1, 2, 3, 4, 5)]
    made.values["result_seed"] = 3
    made.write()
    assert made.run() == 0
    rows = made.results()
    assert rows[0]["seed"] == "3"
    assert {r["role"] for r in rows if r["seed"] == "3"} == {"result"}
    assert {r["role"] for r in rows if r["seed"] != "3"} == {"spread"}
    assert all(r["ci_low"] for r in rows if r["seed"] == "3")
    assert not any(r["ci_low"] for r in rows if r["seed"] != "3")
    macro = [values_of(rows, seed=str(s))["macro_f1"] for s in (1, 2, 3, 4, 5)]
    assert macro == [1.0, 1.0, 1.0, 0.0, 0.0]
    summary = made.summary()
    assert "5 checkpoints" in summary
    assert "not measured" not in summary
    assert "| macro_f1 | 0.6000 | 0.5477 | 0.0000 | 1.0000 |" in summary
    assert "- overall macro precision: " in summary
    assert "- overall macro recall: " in summary


def test_the_summary_counts_the_records_of_each_topic(tmp_path, seen) -> None:
    """Check the number of held-out records of each topic beside its figures."""
    made = Round(tmp_path)
    made.rows[0]["labels"] = []  # one housing record fewer than of the others
    made.owner[0] = owner_row(made.rows[0])
    made.values["threshold"] = 0.9  # exactly what the fake gives a topic it names
    made.write()
    assert made.run() == 0
    summary = made.summary()
    assert "| topic | records | given | precision | recall | F1 |" in summary
    assert "| housing | 29 | 30 | " in summary  # the title still names the topic
    assert "| taxes | 30 | 30 | " in summary
    assert "| schools | 30 | 30 | " in summary


def test_the_summary_tells_a_topic_never_given_from_one_given_wrongly(
    tmp_path, monkeypatch
) -> None:
    """Check two topics with a precision of 0, on both sets of records."""

    def fake(folder, texts, settings):
        # Never housing, and taxes only for a title about nothing
        return [
            [0.1, 0.9 if "nothing" in text else 0.1, 0.9 if "schools" in text else 0.1]
            for text in texts
        ]

    monkeypatch.setattr(harness.classifier, "predict", fake)
    made = Round(tmp_path)
    made.validation(made.rows[HELD:])
    made.write()
    assert made.run() == 0
    summary = made.summary()
    for line in (
        "| housing | 6 | 0 | 0.0000 ",
        "| taxes | 6 | 2 | 0.0000 ",
        "| housing | 30 | 0 | 0.0000 ",
        "| taxes | 30 | 10 | 0.0000 ",
    ):
        assert line in summary


def test_no_message_and_no_summary_holds_a_local_path(tmp_path, seen, capsys) -> None:
    """Check that file names are given, never the folder that the round ran in."""
    made = Round(tmp_path).write()
    assert made.run() == 0
    assert "harness.py --round round.toml" in made.summary()
    assert tmp_path.name not in made.summary()
    (tmp_path / "ck1" / "model.safetensors").write_bytes(b"other weights")
    assert made.run("out2") == 2
    err = capsys.readouterr().err
    assert "sha256 mismatch for ck1/model.safetensors" in err
    assert tmp_path.name not in err
    (tmp_path / "LANE-001.toml").unlink()
    assert made.run("out3") == 2
    err = capsys.readouterr().err
    assert "lane file not found: LANE-001.toml" in err
    assert tmp_path.name not in err


# The command line and the run's own stops.


def test_an_unforeseen_error_prints_its_class_only(
    tmp_path, seen, monkeypatch, capsys
) -> None:
    """Check with a made-up record: no traceback, no id, no title."""

    def broken(data):
        raise KeyError(("client1", "rec-007", "made-up notice 7 about taxes"))

    monkeypatch.setattr(harness.inputs, "read_titles", broken)
    made = Round(tmp_path).write()
    assert made.run() == 3
    captured = capsys.readouterr()
    assert captured.err == "ERROR KeyError\n"
    assert captured.out == ""


def test_a_second_round_into_the_same_folder_is_refused(tmp_path, seen, capsys) -> None:
    """Check that a results folder is used once."""
    made = Round(tmp_path).write()
    assert made.run() == 0
    assert made.run() == 2
    assert "H-14" in capsys.readouterr().err


def test_a_run_that_stops_itself_reads_no_held_out_record(tmp_path, seen) -> None:
    """Check that low disk stops the run with exit 1 before the read."""
    made = Round(tmp_path).write()
    rules = stoprules.StopRules.from_lane(lanes.load_lane(tmp_path / "LANE-001.toml"))
    rules.min_free_gb = 50.0
    monitor = stoprules.Monitor(
        rules,
        tmp_path,
        0.0,
        lambda: 0.0,
        temp_reader=lambda gpu: 40.0,
        disk_reader=lambda path: 1.0,
    )
    code = harness.run_round(
        tmp_path / "round.toml",
        tmp_path / "LANE-001.toml",
        tmp_path / "out",
        monitor=monitor,
    )
    assert code == 1
    assert seen == []
    assert not (tmp_path / "test_reads.json").exists()
    summary = made.summary()
    assert "not read: the run stopped" in summary
    assert "Morning report" in summary


def test_an_example_round_is_refused(tmp_path, seen, capsys) -> None:
    """Check that ``example = true`` never runs."""
    made = Round(tmp_path)
    made.values["example"] = True
    made.write()
    assert_refused(made, seen, capsys, "is an example and cannot run")


def test_fp16_on_a_cpu_lane_is_refused(tmp_path, seen, capsys) -> None:
    """Check that half precision needs a GPU lane."""
    made = Round(tmp_path)
    made.values["precision"] = "fp16"
    made.write()
    assert_refused(made, seen, capsys, "fp16 needs a GPU lane")


def test_a_missing_lane_file_is_refused(tmp_path, seen, capsys) -> None:
    """Check that a round runs only with a lane file."""
    made = Round(tmp_path).write()
    (tmp_path / "LANE-001.toml").unlink()
    assert_refused(made, seen, capsys, "H-13")


# The training run that a round is held to.


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"eval_ids": ["rec-101"]}, "the validation list is not that of"),
        ({"seeds": {"seed": 2, "threads": 2}}, "seed is not that of its training"),
        ({"config_sha256": "0" * 64}, "settings file, training.toml, differ"),
        ({"checkpoint_files": {}}, "2 file(s) of ck1 are not those of its training"),
        ({"seeds": None}, "cannot use the score file: TypeError"),
    ],
)
def test_a_round_unlike_its_training_run_is_refused(
    tmp_path, seen, capsys, change, words
) -> None:
    """Check each part of score.json that a round is compared with."""
    made = Round(tmp_path)
    made.validation(made.rows[HELD:])
    made.score_changes = change
    made.write()
    assert_refused(made, seen, capsys, words)
    assert seen == []


def trained_with(made: Round, form: str) -> dict:
    """Write the round as if the run read the settings file in ``form``.

    Returns the file's bytes with LF, with CRLF and with both kinds of line end.
    """
    made.write()
    lf = (made.folder / "training.toml").read_bytes().replace(b"\r\n", b"\n")
    crlf = lf.replace(b"\n", b"\r\n")
    forms = {"lf": lf, "crlf": crlf, "mixed": lf.replace(b"\n", b"\r\n", 1)}
    made.score_changes = {"config_sha256": provenance.sha256_bytes(forms[form])}
    made.write()
    return forms


@pytest.mark.parametrize(
    ("trained", "on_disk"),
    [(a, b) for a in ("lf", "crlf") for b in ("lf", "crlf")] + [("mixed", "mixed")],
)
def test_the_settings_file_is_taken_whatever_the_clone_made_of_its_line_ends(
    tmp_path, seen, trained, on_disk
) -> None:
    """Check the file as its bytes are, with LF and with CRLF."""
    made = Round(tmp_path)
    forms = trained_with(made, trained)
    (tmp_path / "training.toml").write_bytes(forms[on_disk])
    assert made.run() == 0


@pytest.mark.parametrize("on_disk", ["lf", "crlf"])
@pytest.mark.parametrize("trained", ["lf", "crlf"])
def test_another_value_in_the_settings_file_is_refused_with_either_line_end(
    tmp_path, seen, capsys, trained, on_disk
) -> None:
    """Check a value that no other check compares."""
    made = Round(tmp_path)
    made.training["epochs"] = 3
    changed = trained_with(made, trained)[on_disk].replace(b"= 3", b"= 4")
    (tmp_path / "training.toml").write_bytes(changed)
    assert_refused(made, seen, capsys, "settings file, training.toml, differ")
    assert seen == []


def test_a_named_validation_list_without_a_record_is_compared_too(
    tmp_path, seen, capsys
) -> None:
    """Check that a list with its header only is held to the training run."""
    made = Round(tmp_path)
    made.validation([])
    made.score_changes = {"eval_ids": [r["id"] for r in made.rows[HELD:]]}
    made.write()
    assert_refused(made, seen, capsys, "the validation list is not that of")
    assert seen == []


def test_one_more_file_in_the_checkpoint_folder_is_refused(
    tmp_path, seen, capsys
) -> None:
    """Check that a tokenizer file that the training didn't write is found."""
    made = Round(tmp_path).write()
    write_text(tmp_path / "ck1" / "tokenizer.json", "{}")
    assert_refused(made, seen, capsys, "1 file(s) of ck1 are not those of its training")


@pytest.mark.parametrize(
    ("key", "value", "name"),
    [
        ("max_length", 32, "max_length"),
        ("batch_size", 4, "batch_size"),
        ("fp16", True, "precision"),
    ],
)
def test_a_setting_unlike_the_training_is_refused(
    tmp_path, seen, capsys, key, value, name
) -> None:
    """Check the three settings that score.json doesn't have."""
    made = Round(tmp_path)
    made.training[key] = value
    made.write()
    assert_refused(made, seen, capsys, f"{name} is not that of the training settings")


def test_the_threads_are_those_of_the_training_run(tmp_path, seen, asked) -> None:
    """Check that torch is set once, and that its own report goes into the files."""
    made = Round(tmp_path)
    made.values["deterministic"] = False  # no longer read
    made.write()
    assert made.run() == 0
    assert asked == [2]
    assert {r["deterministic"] for r in made.results()} == {"true"}
    path = tmp_path / "out" / "provenance.json"
    hardware = json.loads(path.read_text(encoding="utf-8"))["hardware"]
    assert (hardware["threads"], hardware["deterministic"]) == (2, "true")


def test_a_computer_without_the_models_libraries_is_refused(
    tmp_path, seen, monkeypatch, capsys
) -> None:
    """Check the message, and that no results folder is made."""

    def broken(threads):
        raise ImportError("made-up")

    monkeypatch.setattr(harness.classifier, "prepare", broken)
    made = Round(tmp_path).write()
    assert_refused(made, seen, capsys, "libraries do not start: ImportError")
    assert not (tmp_path / "out").exists()


# The held-out read, the round file and the summary.


def test_a_copy_of_the_split_with_one_other_record_gets_no_read(
    tmp_path, seen, capsys
) -> None:
    """Check a second round on 99 of the same records, from another folder."""
    made = Round(tmp_path).write()
    assert made.run() == 0
    seen.clear()
    made.rows[0]["side"], made.rows[110]["side"] = "train", "held_out"
    made.owner[0] = owner_row(made.rows[110])
    made.values["split"] = "copy/split.csv"
    made.write()
    assert made.run("out2") == 2
    assert "a read of 99 of these held-out records" in capsys.readouterr().err
    assert seen == []


def test_other_line_ends_are_the_same_round_file(tmp_path, seen) -> None:
    """Check that a copy of the round file with CRLF may run again."""
    made = Round(tmp_path).write()
    assert made.run() == 0
    path = tmp_path / "round.toml"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert made.run("again") == 0
    assert "read again with the same round file" in made.summary("again")


@pytest.mark.parametrize("value", ["2026-12-24", "nan", "inf"])
def test_a_value_that_json_cannot_write_is_refused(
    tmp_path, seen, capsys, value
) -> None:
    """Check a date, nan and inf: refused at load, not after all scoring."""
    made = Round(tmp_path).write()
    path = tmp_path / "round.toml"
    text = path.read_text(encoding="utf-8")
    write_text(path, text + f"\n[conversion]\nmade_up = {value}\n")
    assert_refused(made, seen, capsys, "a value that JSON can't write")
    assert seen == []


def test_the_summary_names_a_failed_held_out_run_beside_validation_figures(
    tmp_path, monkeypatch
) -> None:
    """Check the line that a reader of summary.md needs."""
    made = Round(tmp_path)
    made.validation(made.rows[HELD:])
    made.write()
    fake = failing_on(made.rows[:HELD])
    monkeypatch.setattr(harness.classifier, "predict", fake)
    assert made.run() == 1
    summary = made.summary()
    assert "## Result checkpoint, validation (20 records)" in summary
    assert "The result checkpoint's run on the held-out records failed." in summary
