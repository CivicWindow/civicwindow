"""The harness command, run from the folder ``ml/training``.

``uv run --locked --offline python ../evaluation/harness.py --round R --lane L --out D``

A round scores one classifier: one checkpoint, or one for each of five training seeds,
to show the spread between seeds. Its validation set is optional. The held-out records
are read for one round file only, which may run again, and only with the owner's review
of exactly the 100 of the split. The read is noted in the project's ``handoff/local/``,
with one hash for each record, and a note in any ``handoff/local/`` from the repository
up counts. Exit codes: 0 complete, 1 a run failed or the run stopped itself, 2 a check
failed, 3 any other error, of which only the class is printed.
Offline only: nothing here opens a socket, downloads, changes a lock or pushes.
"""

import argparse
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

if __package__ in (None, ""):  # a script under -I: the repo root is not on sys.path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # noqa: E402

from ml.evaluation import (  # noqa: E402
    checks,
    config,
    inputs,
    lanes,
    provenance,
    results,
    stats,
    stoprules,
    summary,
)
from ml.evaluation.checks import CheckError  # noqa: E402
from ml.evaluation.constants import HELD_OUT_SIZE  # noqa: E402
from ml.evaluation.models import classifier  # noqa: E402
from ml.training import data as training_data  # noqa: E402
from ml.training import score as scoring  # noqa: E402

# One made-up line: each checkpoint runs a full batch of it before the held-out read.
PREFLIGHT_TEXT = "a made-up line for the run before the held-out read"
# This file is ml/evaluation/harness.py, so the repository is two folders up. The note
# of the held-out read stands here: the round file does not choose its place (H-4).
REPO = Path(__file__).resolve().parents[2]
LOCAL_ROOT = config.find_local_root(REPO)  # the note of the held-out read goes here
READS = "test_reads.json"


def overall(truth: list, probs: list, threshold: float) -> dict[str, float]:
    """Return four figures over all results.

    A result is one record with one topic. It is uncertain when its probability is
    below the threshold. The names and definitions are those of
    ``score.threshold_table``, so a chosen threshold means the same in both.
    """
    results = [
        (target, prob >= threshold)
        for row_t, row_p in zip(truth, probs, strict=True)
        for target, prob in zip(row_t, row_p, strict=True)
    ]
    shown = sum(above for _, above in results)
    hits = sum(target for target, above in results if above)
    positives = sum(target for target, _ in results)
    return {
        "micro_precision": hits / shown if shown else 0.0,
        "micro_recall": hits / positives if positives else 0.0,
        "share_below": (len(results) - shown) / len(results),
        "rows_without_topic": sum(max(row) < threshold for row in probs),
    }


def figures(truth: list, probs: list, threshold: float, topics: list) -> dict:
    """Return every figure of one set of records.

    They are those of ``score()`` and the four of ``overall``. Macro precision and
    macro recall are means over every topic, also one scored 0.0, as macro F1 is.
    """
    scored = scoring.score(truth, probs, threshold, labels=topics)
    per_topic = scored["per_topic"]
    flat = {"macro_f1": scored["macro_f1"], "micro_f1": scored["micro_f1"]}
    for name in ("precision", "recall"):
        total = sum(values[name] for values in per_topic.values())
        flat[f"macro_{name}"] = total / len(per_topic)
    for topic, values in per_topic.items():
        for name, value in values.items():
            flat[f"{name}:{topic}"] = value
    flat.update(overall(truth, probs, threshold))
    return flat


def _predict(folder: Path, texts: list[str], width: int, settings: dict) -> list:
    probs = classifier.predict(str(folder), texts, settings)
    if len(probs) != len(texts) or any(len(row) != width for row in probs):
        raise ValueError("the classifier returned the wrong shape")
    if not all(0.0 <= p <= 1.0 for row in probs for p in row):
        raise ValueError("the classifier returned a value outside 0 to 1")
    return probs


def _score_run(truth: list, probs: list, rnd: dict, with_intervals: bool) -> dict:
    def of(indices) -> dict[str, float]:
        return figures(
            [truth[i] for i in indices],
            [probs[i] for i in indices],
            rnd["threshold"],
            rnd["topics"],
        )

    run = {"n": len(truth), "figures": of(range(len(truth))), "intervals": {}}
    run["cases"] = {
        topic: sum(row[place] for row in truth)
        for place, topic in enumerate(rnd["topics"])
    }
    run["given"] = {
        topic: sum(row[place] >= rnd["threshold"] for row in probs)
        for place, topic in enumerate(rnd["topics"])
    }
    if with_intervals:
        run["intervals"] = stats.record_bootstrap(
            len(truth), of, rnd["bootstrap_resamples"], rnd["bootstrap_seed"]
        )
    return run


def _line_end_hashes(data: bytes) -> set[str]:
    """Return the sha256 of a text file as it is, with LF and with CRLF line ends.

    Git writes a committed text file with the line ends of the clone, so one settings
    file has other bytes in another clone than in the one that trained.
    """
    lf = data.replace(b"\r\n", b"\n")
    forms = (data, lf, lf.replace(b"\n", b"\r\n"))
    return {provenance.sha256_bytes(form) for form in forms}


def _hold_to_training(rnd: dict, entries: list[dict]) -> None:
    """Refuse a round that differs from the training runs it scores (H-6, H-7, H-9).

    ``score.json`` has the seed, the threads, the validation ids and the hash of every
    file of the checkpoint. It has no text length, batch size or precision, but it has
    the hash of the settings file, which has them.
    """
    settings_path = config.resolve(rnd, rnd["training_config"])
    settings_data = inputs.read_bytes(settings_path, "training settings")
    settings_hashes = _line_end_hashes(settings_data)
    for key, value in inputs.read_training_settings(settings_data).items():
        if rnd[key] != value:
            raise CheckError("H-9", f"{key} is not that of the training settings")
    for entry in entries:
        path = config.resolve(rnd, entry["score_file"])
        data = inputs.pinned_bytes(path, entry["score_file_sha256"], "score")
        score = inputs.read_score(data)
        if score["config_sha256"] not in settings_hashes:
            raise CheckError(
                "H-9",
                f"the training settings file, {settings_path.name}, differs from the "
                "one a checkpoint was trained with, line ends aside",
            )
        if score["seed"] != entry["seed"]:
            raise CheckError("H-7", "a checkpoint's seed is not that of its training")
        checks.h6_checkpoint_files(entry["folder"], score["files"])
        entry.update(eval_ids=score["eval_ids"], threads=score["threads"])


def _checkpoints(rnd: dict) -> list[dict]:
    entries = [
        dict(entry, folder=config.resolve(rnd, entry["folder"]))
        for entry in rnd["checkpoints"]
    ]
    checks.h7_checkpoints(entries, rnd["result_seed"])
    for entry in entries:  # one at a time: two entries may name one folder
        weights = str(entry["folder"] / checks.WEIGHTS_FILE)
        checks.h6_weight_hashes({weights: entry["weights_sha256"]})
        checks.h7_checkpoint_topics(entry["folder"], rnd["topics"])
    _hold_to_training(rnd, entries)
    return sorted(entries, key=lambda e: e["seed"] != rnd["result_seed"])


def _pinned(rnd: dict, key: str, what: str) -> bytes:
    path = config.resolve(rnd, rnd[key])
    return inputs.pinned_bytes(path, rnd[f"{key}_sha256"], what)


def _prepare(rnd: dict, entries: list[dict]) -> dict:
    """Read the round's data files and run the H-1 and H-2 checks on them."""
    topics = rnd["topics"]
    labels_data = _pinned(rnd, "labels", "labels")
    header_data = _pinned(rnd, "labels_header", "labels header")
    inputs.check_labels_header(header_data, rnd["labels_sha256"])
    split_data = _pinned(rnd, "split", "split")
    corpus_data = _pinned(rnd, "corpus", "corpus")
    labels = inputs.read_labels(labels_data, topics)
    sides = inputs.read_split(split_data)
    titles = inputs.read_titles(corpus_data)
    held_out = sorted(pair for pair, side in sides.items() if side == "held_out")
    if len(held_out) != HELD_OUT_SIZE:  # a check round too: no gate runs in it
        raise CheckError(
            "H-2",
            f"the split holds {len(held_out)} held-out records, not {HELD_OUT_SIZE}",
        )
    train = sorted(pair for pair, side in sides.items() if side == "train")
    validation = []
    validation_sha256 = "none"
    if rnd.get("validation_records"):
        path = config.resolve(rnd, rnd["validation_records"])
        validation_data = inputs.read_bytes(path, "validation")
        validation_sha256 = provenance.sha256_bytes(validation_data)
        validation = inputs.read_record_list(validation_data)
    outside = sum(1 for pair in validation if sides.get(pair) != "train")
    if outside:
        raise CheckError(
            "H-2", f"{outside} validation record(s) are not on the training side"
        )
    ids = sorted(record_id for _, record_id in validation)
    if rnd.get("validation_records") and any(ids != e["eval_ids"] for e in entries):
        raise CheckError(
            "H-2", "the validation list is not that of a checkpoint's training run"
        )
    if not validation and not rnd["evaluate_test"]:
        raise CheckError("H-9", "no validation record and no held-out read: no score")
    untitled = sum(1 for pair in sides if pair not in titles)
    if untitled:
        raise CheckError("H-1", f"{untitled} record(s) of the split have no title")
    exclusion = checks.h1_hash_exclusion(  # H-1
        [checks.text_sha256(titles[pair]) for pair in held_out],
        {"train": [checks.text_sha256(titles[pair]) for pair in train]},
    )
    # Counted as training's split calls two texts near. It refuses nothing.
    near_in_train = training_data.split_counts(
        [{"text": titles[pair]} for pair in train],
        [{"text": titles[pair]} for pair in held_out],
    )["eval_rows_near_in_train"]
    shas = {
        "labels_sha256": rnd["labels_sha256"],
        "split_sha256": rnd["split_sha256"],
        "corpus_sha256": rnd["corpus_sha256"],
        "owner_file_sha256": "none",
        "settled_file_sha256": "none",
    }
    records = None
    if rnd["evaluate_test"]:
        owner_data = _pinned(rnd, "owner_file", "owner's")
        shas["owner_file_sha256"] = rnd["owner_file_sha256"]
        rows = inputs.read_owner_rows(owner_data)
        records = checks.h2_held_out_gate(held_out, rows, topics)
        settled_data = _pinned(rnd, "settled_file", "settled")
        shas["settled_file_sha256"] = rnd["settled_file_sha256"]
        settled = inputs.read_settled(settled_data)
        checks.h2_settled_rows(records, settled)
    needed = validation + (held_out if records is not None else [])
    unlabelled = sum(1 for pair in needed if pair not in labels)
    if unlabelled:
        raise CheckError("H-2", f"{unlabelled} record(s) have no row in the label file")
    splits = {}
    if validation:
        splits["validation"] = (validation, [labels[p] for p in validation])
    estimate = None
    if records is not None:
        checks.h2_settled_in_labels(records, labels)
        differed = sum(record["differed"] for record in records.values())
        estimate = checks.h2_label_error(len(records), differed)
        splits["held_out"] = (held_out, [labels[p] for p in held_out])
    return {
        "splits": {
            name: {
                "texts": [titles[p] for p in pairs],
                "truth": [[int(t in names) for t in topics] for names in sets],
            }
            for name, (pairs, sets) in splits.items()
        },
        "held_out": held_out,
        "estimate": estimate,
        "exclusion": exclusion,
        "near_in_train": near_in_train,
        "shas": shas,
        "validation_sha256": validation_sha256,
    }


def _from_repository(path: Path) -> str:
    """Return ``path`` as seen from the repository: no name of a user or a project."""
    return Path(os.path.relpath(path, REPO)).as_posix()


def _other_notes() -> dict[str, Path]:
    """Return the notes of the reads in every ``handoff/local/`` but the own (H-4)."""
    paths = [r / READS for r in config.find_local_roots(REPO) if r != LOCAL_ROOT]
    return {_from_repository(path): path for path in paths}


def _preflight(entries: list[dict], width: int, settings: dict) -> None:
    batch = [PREFLIGHT_TEXT] * settings["batch_size"]
    for entry in entries:
        try:
            _predict(entry["folder"], batch, width, settings)
        except Exception as error:
            kind = type(error).__name__
            raise CheckError("H-6", f"a checkpoint does not run: {kind}") from None


def _label_columns(estimate: dict) -> dict:
    return {
        "label_err_rate": f"{estimate['rate']:.6f}",
        "label_err_low": f"{estimate['low']:.6f}",
        "label_err_high": f"{estimate['upper']:.6f}",
        "label_err_n_eff": f"{estimate['n_eff']:.2f}",
        "label_err_method": "wilson_95",
        "labels_basis": "label_file",
    }


def _write_run(writer: results.ResultsWriter, row: dict, run: dict) -> None:
    for metric, value in run["figures"].items():
        line = dict(row, metric=metric, value=f"{value:.6f}", run_status="ok")
        if metric in run["intervals"]:
            low, high = run["intervals"][metric]
            line.update(ci_low=f"{low:.6f}", ci_high=f"{high:.6f}")
            line["ci_method"] = "record_bootstrap"
        writer.write_row(line)


def run_round(
    round_path: str | Path,
    lane_path: str | Path,
    out_dir: str | Path,
    lanes_dir: str | Path | None = None,
    monitor: stoprules.Monitor | None = None,
) -> int:
    """Run one round and return the exit code (the caller turns CheckError into 2)."""
    started = time.monotonic()
    lane = lanes.load_lane(lane_path)  # H-13
    if lanes_dir:
        lanes.check_clashes(lane, lanes_dir)
    rnd = config.load_round(round_path)  # H-9
    out = Path(out_dir).resolve()
    results_path = out / "results.csv"
    if results_path.exists():
        raise CheckError(
            "H-14",
            "results.csv already exists; a round is all-or-nothing, so start it in a "
            "new folder",
        )
    device = "cpu" if lane["gpu"] == "none" else f"cuda:{lane['gpu']}"
    if rnd["precision"] == "fp16" and device == "cpu":
        raise CheckError("H-9", "fp16 needs a GPU lane")
    entries = _checkpoints(rnd)  # H-6, H-7
    data = _prepare(rnd, entries)  # H-1, H-2
    reads_path = LOCAL_ROOT / READS  # H-4
    if rnd["evaluate_test"]:
        checks.h4_held_out_unread(
            reads_path, data["held_out"], rnd["round_sha256"], _other_notes()
        )
    try:
        # Every checkpoint has the same settings file, so the same thread count
        runtime = classifier.prepare(entries[0]["threads"])
    except Exception as error:
        kind = type(error).__name__
        raise CheckError("H-6", f"the model's libraries do not start: {kind}") from None
    out.mkdir(parents=True, exist_ok=True)
    if monitor is None:
        rules = stoprules.StopRules.from_lane(lane)
        monitor = stoprules.Monitor(rules, out, time.time(), time.time)
    results_path.write_bytes(b"")  # a round stopped before its first run has a file

    topics = rnd["topics"]
    settings = {key: rnd[key] for key in ("precision", "max_length", "batch_size")}
    settings["device"] = device
    base_row = dict.fromkeys(results.COLUMNS, "")
    base_row.update(
        round_id=rnd["round_id"],
        task="classifier",
        model_id=rnd.get("model_id", ""),
        model_version=rnd.get("model_version", ""),
        precision=rnd["precision"],
        threshold=rnd["threshold"],
        ci_method="none",
        round_sha256=rnd["round_sha256"],
        lane_id=lane["lane_id"],
        code_commit=rnd["code_commit"],
        conversion_lock_sha256=rnd.get("conversion_lock_sha256", "none"),
        training_lock_sha256=rnd.get("training_lock_sha256", "none"),
        cuda=rnd.get("cuda", "none"),
        driver=rnd.get("driver", "none"),
        torch_build=rnd.get("torch_build", "none"),
        deterministic=str(runtime["deterministic"]).lower(),
        hardware_id=rnd.get("hardware_id", "unknown"),
        tier=rnd.get("tier", "none"),
        device_profile_sha256=rnd.get("device_profile_sha256", "none"),
        **data["shas"],
    )
    writer = results.ResultsWriter(results_path)
    runs: dict[str, dict[int, dict]] = {}
    failed = False
    result_failed = []  # the splits on which the result checkpoint's run failed
    stop_reason = "none"
    held_out_note = "not asked for"
    if rnd["evaluate_test"]:
        held_out_note = "not read: the run stopped"
    read_on_record = False  # one entry in the note for a run, not one for a checkpoint
    for split, part in data["splits"].items():  # validation comes first
        stop_reason = monitor.reason_to_stop() or "none"  # H-14
        if stop_reason != "none":
            break
        if split == "held_out":
            if failed:
                held_out_note = "not read: a validation run failed"
                break
            _preflight(entries, len(topics), settings)
        for entry in entries:  # the result's checkpoint is first
            stop_reason = monitor.reason_to_stop() or "none"
            if stop_reason != "none":
                break
            is_result = entry["seed"] == rnd["result_seed"]
            row = dict(base_row, split=split, seed=entry["seed"])
            row.update(
                role="result" if is_result else "spread",
                model_sha256=entry["weights_sha256"],
                n_items=len(part["texts"]),
                started_utc=datetime.now(UTC).isoformat(timespec="seconds"),
            )
            if split == "held_out":
                row.update(_label_columns(data["estimate"]))
            if split == "held_out" and not read_on_record:
                # H-4: after the last stop check, directly before the first score
                repeat = checks.h4_record_held_out_read(
                    reads_path,
                    data["held_out"],
                    rnd["round_id"],
                    rnd["round_sha256"],
                    _other_notes(),
                )
                read_on_record = True
                held_out_note = "read"
                if repeat:
                    held_out_note = "read again with the same round file"
                said = "the held-out read is on record (H-4) in "
                print(said + _from_repository(reads_path), file=sys.stderr)
            began = time.monotonic()
            try:
                probs = _predict(entry["folder"], part["texts"], len(topics), settings)
                run = _score_run(part["truth"], probs, rnd, is_result)
            except Exception as error:  # a failed run is a row, never a crash
                failed = True
                if is_result:
                    result_failed.append(split)
                row.update(metric="run", run_status="failed")
                row["error_text"] = type(error).__name__
                row["seconds"] = f"{time.monotonic() - began:.3f}"
                writer.write_row(row)
                continue
            row["seconds"] = f"{time.monotonic() - began:.3f}"
            runs.setdefault(split, {})[entry["seed"]] = run
            _write_run(writer, row, run)
        if stop_reason != "none":
            break

    spread = {}
    for split, by_seed in runs.items():
        if len(entries) > 1 and len(by_seed) == len(entries):
            names = next(iter(by_seed.values()))["figures"]
            spread[split] = {
                name: stats.spread([r["figures"][name] for r in by_seed.values()])
                for name in names
            }
    outputs = {"results.csv": provenance.sha256_file(results_path)}
    reads_sha256 = "none"
    if read_on_record:
        reads_sha256 = provenance.sha256_file(reads_path)
    lane_sha256 = provenance.sha256_file(lane_path)
    input_shas = dict(
        data["shas"],
        validation_sha256=data["validation_sha256"],
        labels_header_sha256=rnd["labels_header_sha256"],
    )
    prov = provenance.build_provenance(
        round_file_sha256=rnd["round_sha256"],
        code={"commit": rnd["code_commit"]},
        lane={"id": lane["lane_id"], "sha256": lane_sha256},
        topics=topics,
        threshold=rnd["threshold"],
        inputs=input_shas,
        held_out_rows_near_in_train=data["near_in_train"],
        checkpoints={str(e["seed"]): e["weights_sha256"] for e in entries},
        result_seed=rnd["result_seed"],
        locks={
            "conversion": base_row["conversion_lock_sha256"],
            "training": base_row["training_lock_sha256"],
        },
        hardware={
            "id": base_row["hardware_id"],
            "cuda": base_row["cuda"],
            "driver": base_row["driver"],
            "torch_build": base_row["torch_build"],
            "deterministic": base_row["deterministic"],
            "threads": runtime["threads"],
        },
        conversion=rnd.get("conversion", {}),
        test_reads_sha256=reads_sha256,
    )
    outputs["provenance.json"] = provenance.write_json(out / "provenance.json", prov)
    exclusion = data["exclusion"]
    gate = "the gate on the held-out read was not run: none was asked for"
    if rnd["evaluate_test"]:
        gate = "pass; the owner's file is the held-out set and the settled file fits it"
    info = {
        "round_id": rnd["round_id"],
        "held_out": held_out_note,
        "read_note": _from_repository(reads_path) if read_on_record else "",
        "near_in_train": (data["near_in_train"], len(data["held_out"])),
        "threshold": rnd["threshold"],
        "topics": topics,
        "result_seed": rnd["result_seed"],
        "result_sha256": entries[0]["weights_sha256"],
        "checkpoints": len(entries),
        "results": {
            split: by_seed[rnd["result_seed"]]
            for split, by_seed in runs.items()
            if rnd["result_seed"] in by_seed
        },
        "result_failed": result_failed,
        "spread": spread,
        "label_error": data["estimate"],
        "checks": [
            (
                "H-1",
                f"pass; {exclusion['test_items']} held-out texts, "
                f"{exclusion['test_repeats']} repeats among them",
            ),
            ("H-2", gate),
            ("H-6", "pass"),
            ("H-7", f"pass; {len(entries)} checkpoint(s)"),
            ("H-13", f"pass; lane {lane['lane_id']}"),
            ("H-14", f"stop reason: {stop_reason}"),
        ],
    }
    hashed = {
        "round file": rnd["round_sha256"],
        "lane file": lane_sha256,
        **input_shas,
        **{f"weights, seed {e['seed']}": e["weights_sha256"] for e in entries},
    }
    info["morning_report"] = stoprules.morning_report(
        lane["lane_id"],
        f"harness.py --round {Path(round_path).name}",
        hashed,
        outputs,
        stop_reason,
        time.monotonic() - started,
    )
    summary.write_summary(out / "summary.md", info)
    return 1 if failed or stop_reason != "none" else 0


def main(argv: list[str] | None = None) -> int:
    """Run the command: print a refusal, or any other error's class only."""
    parser = argparse.ArgumentParser(description="Run one evaluation round (offline).")
    parser.add_argument("--round", required=True, help="the round TOML")
    parser.add_argument("--lane", required=True, help="the lane TOML")
    parser.add_argument("--lanes-dir", default="", help="LANE files, for clashes")
    parser.add_argument("--out", required=True, help="this round's results folder")
    args = parser.parse_args(argv)
    try:
        return run_round(args.round, args.lane, args.out, args.lanes_dir or None)
    except CheckError as failure:
        print(f"CHECK FAILED {failure}", file=sys.stderr)
        return 2
    except BaseException as error:  # no traceback: it could hold an id or a title
        print(f"ERROR {type(error).__name__}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
