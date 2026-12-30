"""The enforced checks. Each raises ``CheckError``; the harness exits 2.

H-1 leak, H-2 the held-out gate and the label error, H-4 the held-out read of one round
file, H-6 the checkpoint weights, H-7 the checkpoints. H-3 lives in ``results.py``, H-9
in ``config.py``, H-13 in ``lanes.py`` and H-14 in ``stoprules.py``. A message gives
counts, never a record id, a title, a record's labels or a title's hash. Standard
library only. ``h2_label_error`` only estimates and stops nothing.
"""

import hashlib
import json
import os
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from ml.evaluation import stats
from ml.evaluation.constants import (
    HELD_OUT_SIZE,
    SEEDED_CHECKPOINTS,
)
from ml.evaluation.provenance import sha256_bytes, sha256_file

NORM_VERSION = "norm_v1"
WEIGHTS_FILE = "model.safetensors"
# The row keys of the owner's file, as ml/labelling/lead_review.py writes them
BLIND_KEY = "blind_labels"
SETTLED_KEY = "settled_labels"
TIME_KEY = "reviewed_at"
DIFFERED_KEY = "differed"


class CheckError(Exception):
    """A harness check failed; ``check_id`` is the H-number."""

    def __init__(self, check_id: str, message: str) -> None:
        """Keep the check's id and its message."""
        super().__init__(f"{check_id}: {message}")
        self.check_id = check_id
        self.message = message


def normalise_text(text: str) -> str:
    """``norm_v1``: NFC, collapse whitespace, strip, casefold."""
    return " ".join(unicodedata.normalize("NFC", text).split()).casefold()


def text_sha256(text: str) -> str:
    """Return the sha256 of the normalised text's UTF-8 bytes."""
    return hashlib.sha256(normalise_text(text).encode("utf-8")).hexdigest()


def h1_hash_exclusion(
    test_hashes: Iterable[str], other_lists: dict[str, Iterable[str]]
) -> dict:
    """Refuse a held-out text that is also in another list (H-1).

    The message gives the number of matching texts and no hash: the hash of a public
    title leads to its record.
    """
    test = list(test_hashes)
    matched: set[str] = set()
    where = []
    for name, hashes in other_lists.items():
        overlap = set(test) & set(hashes)
        if overlap:
            matched |= overlap
            where.append(name)
    if matched:
        raise CheckError(
            "H-1", f"{len(matched)} held-out text(s) also in {sorted(where)}"
        )
    return {"test_items": len(test), "test_repeats": len(test) - len(set(test))}


def _label_list(value: object) -> frozenset[str] | None:
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        return None
    return frozenset(value)


def _review_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def h2_held_out_gate(
    held_out: Sequence[tuple[str, str]],
    owner_rows: Sequence[dict],
    topics: Sequence[str],
) -> dict[tuple[str, str], dict]:
    """Refuse a held-out read without the owner's review of exactly the 100 (H-2).

    Nothing in the owner's file says who filled the sheets: that it was a person rests
    on the record of the review, not on this check.

    ``held_out`` holds the split's held-out (client, id) pairs. ``owner_rows`` are the
    rows of the owner's file. An empty list of labels is the answer "no topic"; a
    missing key or null is no answer. Each row also says, as true or false, whether
    the record differed before anything was settled (see ``h2_settled_rows``). Returns
    ``{pair: {"blind", "settled", "reviewed", "differed"}}``.
    """
    wanted = set(held_out)
    if len(wanted) != HELD_OUT_SIZE or len(held_out) != HELD_OUT_SIZE:
        raise CheckError(
            "H-2",
            f"the split holds {len(wanted)} held-out records, not {HELD_OUT_SIZE}",
        )
    pairs = [(row.get("client"), row.get("id")) for row in owner_rows]
    unnamed = sum(
        1 for pair in pairs if not all(isinstance(part, str) and part for part in pair)
    )
    if unnamed:
        raise CheckError("H-2", f"{unnamed} owner row(s) lack a client or an id")
    repeats = len(pairs) - len(set(pairs))
    if repeats:
        raise CheckError("H-2", f"{repeats} row(s) of the owner's file repeat a pair")
    missing = len(wanted - set(pairs))
    extra = len(set(pairs) - wanted)
    if missing or extra:
        raise CheckError(
            "H-2",
            f"the owner's file is not exactly the held-out set: {missing} record(s) "
            f"missing, {extra} not held out",
        )
    records = {}
    mark = f'true or false under "{DIFFERED_KEY}"'
    lacking = {"blind labels": 0, "settled labels": 0, "review time": 0, mark: 0}
    unlisted = 0
    for pair, row in zip(pairs, owner_rows, strict=True):
        blind = _label_list(row.get(BLIND_KEY))
        settled = _label_list(row.get(SETTLED_KEY))
        reviewed = _review_time(row.get(TIME_KEY))
        differed = row.get(DIFFERED_KEY)
        lacking["blind labels"] += blind is None
        lacking["settled labels"] += settled is None
        lacking["review time"] += reviewed is None
        lacking[mark] += not isinstance(differed, bool)
        given = (blind or frozenset()) | (settled or frozenset())
        unlisted += bool(given - set(topics))
        records[pair] = {
            "blind": blind,
            "settled": settled,
            "reviewed": reviewed,
            "differed": differed,
        }
    for what, count in lacking.items():
        if count:
            raise CheckError("H-2", f"{count} held-out record(s) have no {what}")
    if unlisted:
        raise CheckError(
            "H-2", f"{unlisted} held-out record(s) carry a topic the round doesn't list"
        )
    return records


def h2_settled_in_labels(records: dict, file_labels: dict) -> None:
    """Refuse settled labels that are not those of the label file (H-2).

    The owner's file takes its settled labels from the label file, so that there is one
    truth. A difference means one of the two files is stale.
    """
    stale = sum(1 for p in records if records[p]["settled"] != file_labels[p])
    if stale:
        raise CheckError(
            "H-2", f"{stale} held-out record(s): settled labels differ from the file"
        )


def h2_settled_rows(records: dict, settled: Sequence[tuple[str, str]]) -> None:
    """Refuse a settled file that does not fit the owner's file (H-2).

    A record is marked as differed if its blind answer differed from the label file
    before anything was settled. The settled file is to have a row for each marked
    record and for no other. A record settled for the blind answer has two equal
    answers now, so equal answers say nothing about the mark. Unequal answers do:
    such a record must be marked.
    """
    marked = {pair for pair, record in records.items() if record["differed"]}
    denied = sum(
        1
        for pair, record in records.items()
        if record["blind"] != record["settled"] and pair not in marked
    )
    if denied:
        raise CheckError(
            "H-2",
            f"{denied} record(s) not marked as differed have a blind answer unlike "
            "the settled labels",
        )
    listed = set(settled)
    unlisted = len(marked - listed)
    unmarked = len(listed & (set(records) - marked))
    outside = len(listed - set(records))
    if unlisted or unmarked or outside:
        raise CheckError(
            "H-2",
            f"the settled file does not fit the owner's file: {unlisted} record(s) "
            f"without a row, {unmarked} row(s) for a record not marked as differed, "
            f"{outside} row(s) not held out",
        )


def h2_label_error(total: int, errors: int) -> dict[str, float]:
    """Estimate the label error from the blind review.

    ``errors`` is the number of records marked as differed, which the settled file is
    checked to list (``h2_settled_rows``). The label file now holds the settled
    labels, so the marks are made from the label file as it was before anything was
    settled. No check shows that the file given as that one really is it. It only
    estimates and stops nothing.
    """
    estimate = stats.stratified_error(
        [{"name": "held_out", "n": total, "errors": errors, "share": 1.0}]
    )
    estimate.update(n=total, errors=errors)
    return estimate


def _record_keys(held_out: Iterable[tuple[str, str]]) -> list[str]:
    """Return one sha256 for each held-out record.

    Who has the list of records can match them, so the note stays a local file.
    """
    return sorted(
        sha256_bytes(f"{client}\t{record_id}\n".encode())
        for client, record_id in held_out
    )


def _reads_on_record(path: Path, shown: str = "") -> list[dict]:
    """Return the entries of one note of the reads (H-4).

    Only a name that is not there is no note. One that is there and can't be read,
    or is broken, is a failed check and not a first read.
    """
    name = shown or path.name
    try:
        try:
            os.lstat(path)
        except (FileNotFoundError, NotADirectoryError):
            return []
        reads = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        kind = type(error).__name__
        raise CheckError(
            "H-4", f"the note of the reads, {name}, can't be read ({kind})"
        ) from None
    except ValueError:  # not UTF-8, or not JSON
        reads = None
    if not isinstance(reads, list) or not all(
        isinstance(entry, dict) and isinstance(entry.get("record_sha256"), list)
        for entry in reads
    ):
        raise CheckError("H-4", f"the note of the reads, {name}, is broken")
    return reads


def h4_held_out_unread(
    reads_path: str | Path,
    held_out: Iterable[tuple[str, str]],
    round_sha256: str,
    other_notes: Mapping[str, Path] | None = None,
) -> list[dict]:
    """Return the reads on record; refuse a record that another round file read (H-4).

    The reads are those of the note at ``reads_path``, where a new one is written,
    and of ``other_notes``, each under the name a message gives it.
    The same round file may run again, so that a second run can show the same figures.
    The harness does not check that the code and the device are the same.
    Another round file is refused as soon as it shares one record with a read on
    record, so neither a copy of the split nor a changed record opens a second read.
    """
    reads = _reads_on_record(Path(reads_path))
    for shown, path in (other_notes or {}).items():
        reads += _reads_on_record(path, shown)
    keys = set(_record_keys(held_out))
    shared = max(
        (
            len(keys.intersection(entry["record_sha256"]))
            for entry in reads
            if entry.get("round_sha256") != round_sha256
        ),
        default=0,
    )
    if shared:
        raise CheckError(
            "H-4",
            f"a read of {shared} of these held-out records by another round file is "
            "already on record",
        )
    return reads


def h4_record_held_out_read(
    reads_path: str | Path,
    held_out: Sequence[tuple[str, str]],
    round_id: str,
    round_sha256: str,
    other_notes: Mapping[str, Path] | None = None,
) -> bool:
    """Record the read before any held-out text reaches a model (H-4).

    Return True for a repeat of the same round file, wherever that is on record. A
    repeat adds an entry of its own, to the note at ``reads_path`` only: a note has
    one for each run that reached the held-out read and wrote there.
    """
    found = h4_held_out_unread(reads_path, held_out, round_sha256, other_notes)
    repeat = any(entry.get("round_sha256") == round_sha256 for entry in found)
    reads = _reads_on_record(Path(reads_path))
    reads.append(
        {
            "record_sha256": _record_keys(held_out),
            "round_id": round_id,
            "round_sha256": round_sha256,
            "read_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        }
    )
    text = json.dumps(reads, indent=2) + "\n"
    # Beside the note first, then put in its place: a write that breaks leaves the old
    note = Path(reads_path)
    note.parent.mkdir(parents=True, exist_ok=True)
    part = note.with_name(f".{note.name}.tmp")
    part.write_text(text, encoding="utf-8", newline="\n")
    part.replace(note)
    return repeat


def h6_weight_hashes(expected: dict[str, str]) -> None:
    """H-6: every weight file matches its recorded sha256, before anything loads."""
    for path, wanted in expected.items():
        name = f"{Path(path).parent.name}/{Path(path).name}"  # no local path
        if not Path(path).exists():
            raise CheckError("H-6", f"weight file missing: {name}")
        if sha256_file(path) != wanted:
            raise CheckError("H-6", f"sha256 mismatch for {name}")


def h6_checkpoint_files(folder: str | Path, expected: dict[str, str]) -> None:
    """Refuse a checkpoint folder whose files are not those of its training (H-6).

    ``expected`` is ``checkpoint_files`` of the run's ``score.json``: the sha256 of
    every file by its path in the folder, so the tokenizer's files count too. A file
    more or a file less is a difference.
    """
    root = Path(folder)
    found = {
        path.relative_to(root).as_posix(): sha256_file(path)
        for path in root.rglob("*")
        if path.is_file()
    }
    names = found.keys() | expected.keys()
    count = sum(1 for name in names if found.get(name) != expected.get(name))
    if count:
        raise CheckError(
            "H-6", f"{count} file(s) of {root.name} are not those of its training run"
        )


def h7_checkpoints(checkpoints: Sequence[dict], result_seed: int) -> None:
    """Refuse anything but one checkpoint or five different ones (H-7).

    Each is ``{"seed", "folder", "weights_sha256"}``. Two with the same weights are one
    checkpoint listed twice. ``result_seed`` names the one whose score is the result.
    """
    count = len(checkpoints)
    if count not in (1, SEEDED_CHECKPOINTS):
        raise CheckError(
            "H-7", f"{count} checkpoints listed: give 1, or {SEEDED_CHECKPOINTS}"
        )
    seeds = [c["seed"] for c in checkpoints]
    if len(set(seeds)) != count:
        raise CheckError("H-7", "a seed is listed twice")
    if len({c["weights_sha256"] for c in checkpoints}) != count:
        raise CheckError("H-7", "the same checkpoint is listed twice (equal sha256)")
    if result_seed not in seeds:
        raise CheckError("H-7", "result_seed names no listed checkpoint")


def h7_checkpoint_topics(folder: str | Path, topics: Sequence[str]) -> None:
    """Refuse a checkpoint whose outputs are not the round's topics, in order (H-7)."""
    try:
        config = json.loads((Path(folder) / "config.json").read_text(encoding="utf-8"))
        names = config["id2label"]
        found = [names[str(index)] for index in range(len(names))]
    except (OSError, ValueError, KeyError, TypeError) as error:
        kind = type(error).__name__
        raise CheckError(
            "H-7", f"no topic list in a checkpoint's config.json: {kind}"
        ) from None
    if found != list(topics):
        raise CheckError("H-7", "a checkpoint's topics differ from the round's topics")
