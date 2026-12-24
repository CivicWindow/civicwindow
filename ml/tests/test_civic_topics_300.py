"""Check the two files of the 300 labelled records, once they are committed.

The files are ml/datasets/topic_labels/civic_topics_300_v0.jsonl and
ml/datasets/manifests/civic_topics_300_v0.json. Until both exist the test on the
real files is skipped; if only one of them exists it fails. The checks themselves
are plain functions, and the tests below run them on made-up rows first.

The labels file has one row per record, sorted by client and id, with exactly the
keys id, client, labels, split and reviewed_by. It has 300 rows and 100 of them
are held_out. Every mark is the two models in order; 30 held_out rows add
ai-review-data-lead, the mark of the second review. A held_out row may end with
person-review-project-owner, the mark of a person, and then all 100 do. Every
label is a topic of taxonomy v1.

The manifest is one JSON object with exactly these keys:

    sha256            labels, taxonomy, corpus, selection, split: full sha256
                      values. labels and taxonomy are the files in this repo, hashed
                      with CRLF turned into LF. The other three are files that are
                      not in the repo, so only their form is checked.
    seeds             selection, groups, second_review: the seeds of
                      held_out_split.py.
    method            text.
    counts            rows, by_topic, by_client and by_split, counted from the
                      rows. A count of zero may be listed or left out.
    reviewed          by_ai_models (300), second_review (30) and by_person (0 or
                      100, as the marks say).
    ai_reviews        three objects in the order of the marks, each with model,
                      instructions_sha256 and date (YYYY-MM-DD).
    ai_reviews_agreed_on
                      how many of the 300 records the first two reviews agreed on.
    second_review_agreement
                      agreed and of (30): how many of the 30 records have the same
                      labels in the models' final labels and in the second review.
                      labels_shared and labels_total: the same comparison counted
                      in labels, as check_labels.py compare prints it.
    who_reviewed_what text that holds the sentence "Two AI models reviewed all 300
                      records. An AI model of another team reviewed 30 of them
                      again. No person has reviewed them." and neither "by hand"
                      nor "human-reviewed". With the person's mark on 100 rows the
                      last sentence is "A person has reviewed 100 of the 300
                      records." instead.
    review_limits     a list of texts: what limits the reviews. The rules on the words
                      of who_reviewed_what hold for them too.
    source            statement (text) and terms_pointer
                      (docs/ai-ml/source_terms.md).

No text in the manifest names a seat, a ticket or a ledger entry. No test connects
a socket.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import socket
from collections import Counter
from pathlib import Path

import pytest

from ml.labelling import check_labels, held_out_split

ML = Path(__file__).resolve().parents[1]
LABELS_FILE = ML / "datasets" / "topic_labels" / "civic_topics_300_v0.jsonl"
MANIFEST_FILE = ML / "datasets" / "manifests" / "civic_topics_300_v0.json"
TAXONOMY_FILE = ML / "taxonomy" / "civic-topics-v1.md"

ROW_COUNT = 300
HELD_OUT_COUNT = 100
SECOND_COUNT = 30
KEYS = ["id", "client", "labels", "split", "reviewed_by"]
SIDES = ("held_out", "train")
MODELS = ["ai-review-1", "ai-review-2"]
SECOND_REVIEWER = "ai-review-data-lead"
PERSON = "person-review-project-owner"
MANIFEST_KEYS = {
    "sha256",
    "seeds",
    "method",
    "counts",
    "reviewed",
    "ai_reviews",
    "ai_reviews_agreed_on",
    "second_review_agreement",
    "who_reviewed_what",
    "review_limits",
    "source",
}
SHA_KEYS = {"labels", "taxonomy", "corpus", "selection", "split"}
REVIEW_KEYS = {"model", "instructions_sha256", "date"}
AGREEMENT_KEYS = {"agreed", "of", "labels_shared", "labels_total"}
TOPIC_COUNT = 13
AI_WORDS = (
    "Two AI models reviewed all 300 records. "
    "An AI model of another team reviewed 30 of them again. "
)
NO_PERSON = "No person has reviewed them."
PERSON_SAID = re.compile(r"\bA person has reviewed (\d+) of the 300 records\b")
TERMS_POINTER = "docs/ai-ml/source_terms.md"
SHA256 = re.compile(r"^[0-9a-f]{64}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NAMES_A_SEAT = re.compile(
    r"(?i:exec_\d|conductor|auditor|planner)"
    r"|(?<![A-Za-z0-9])(?:(?:E|PG|R|RPT|T|UAI)-\d|A-\d{3})"
    r"|(?<![A-Za-z0-9-])L\d{2,}(?![A-Za-z0-9])"
)

TOPICS = ("housing", "zoning", "transportation")
LABELS_SHA = "1" * 64
TAXONOMY_SHA = "2" * 64


def plain_words(persons):
    """Return the sentences that a manifest needs for this many person's marks."""
    if persons:
        return f"{AI_WORDS}A person has reviewed {persons} of the 300 records."
    return AI_WORDS + NO_PERSON


class NetworkBlockedError(AssertionError):
    """A test tried to open a network connection."""


def _refuse(*args, **kwargs):
    """Raise NetworkBlockedError instead of connecting."""
    raise NetworkBlockedError("a test must not connect a socket")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Refuse every socket connection during a test."""
    monkeypatch.setattr(socket.socket, "connect", _refuse)


# ------------------------------------------------------------------ hashing

# The taxonomy is hashed in two ways on purpose. build_rows.py does not hash the
# taxonomy file: it pins TAXONOMY_V1_SHA256 and compares it with the
# taxonomy_sha256 in the labels header. The raw hash of the file comes from
# check_labels.read_input, which hashes the exact bytes it reads. This test
# needs the content that is committed, and Git may write a Windows working copy
# with CRLF line ends, so it turns CRLF into LF before it hashes. The manifest's
# value is the committed (LF) one. The same holds for the labels file.


def lf_digest(data):
    """Return the sha256 of `data` with every CRLF turned into LF."""
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def lf_sha256(path):
    """Return the sha256 of a file's bytes with every CRLF turned into LF."""
    return lf_digest(Path(path).read_bytes())


def parse_rows(data):
    """Return the rows of a JSONL file's bytes, CRLF counting as LF.

    Raises ValueError for a blank line, a bad line or a missing last line end.
    """
    lines = data.replace(b"\r\n", b"\n").decode("utf-8").split("\n")
    if lines[-1] != "":
        raise ValueError("the file does not end with a line end")
    return [json.loads(line) for line in lines[:-1]]


# --------------------------------------------------------------- the checks


def is_text(value):
    """Return True for a string that is not blank."""
    return isinstance(value, str) and bool(value.strip())


def bad_labels(labels, topics):
    """Return True unless `labels` is a sorted list of topics with no repeat."""
    if not isinstance(labels, list) or not all(map(is_text, labels)):
        return True
    return labels != sorted(set(labels)) or not set(labels) <= set(topics)


def row_problems(rows, topics):
    """Return the faults of the published rows; no text names an id or a title."""
    problems = []
    if len(rows) != ROW_COUNT:
        problems.append(f"{len(rows)} rows, not {ROW_COUNT}")
    seen, held, asked, keys = set(), 0, 0, []
    persons = 0
    for number, row in enumerate(rows, start=1):
        where = f"row {number}"
        if not isinstance(row, dict) or list(row) != KEYS:
            problems.append(f"{where}: the keys are not {KEYS}")
            continue
        if not is_text(row["id"]) or not is_text(row["client"]):
            problems.append(f"{where}: needs an id and a client")
            continue
        if row["id"] in seen:
            problems.append(f"{where}: a repeated id")
        seen.add(row["id"])
        keys.append((row["client"], row["id"]))
        if bad_labels(row["labels"], topics):
            problems.append(f"{where}: labels must be a sorted topic list, no repeat")
        if row["split"] not in SIDES:
            problems.append(f"{where}: split must be held_out or train")
        held += row["split"] == "held_out"
        marks = row["reviewed_by"]
        by_person = isinstance(marks, list) and marks[-1:] == [PERSON]
        rest = marks[:-1] if by_person else marks
        persons += by_person
        if by_person and row["split"] != "held_out":
            problems.append(f"{where}: the person's mark on a training record")
        if rest == [*MODELS, SECOND_REVIEWER]:
            asked += 1
            if row["split"] != "held_out":
                problems.append(f"{where}: the second mark on a training record")
        elif rest != MODELS:
            problems.append(f"{where}: reviewed_by must be the marks in their order")
    if persons not in (0, HELD_OUT_COUNT):
        problems.append(f"{persons} rows with the person's mark, not 0 or 100")
    if held != HELD_OUT_COUNT:
        problems.append(f"{held} held_out rows, not {HELD_OUT_COUNT}")
    if asked != SECOND_COUNT:
        problems.append(f"{asked} rows with the second mark, not {SECOND_COUNT}")
    if keys != sorted(keys):
        problems.append("the rows are not sorted by client and id")
    return problems


def is_count(value, top):
    """Return True for an integer from 0 to `top`; a bool is not one."""
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= top


def sha_problems(shas, labels_sha, taxonomy_sha):
    """Return the faults of the manifest's sha256 object."""
    if not isinstance(shas, dict) or set(shas) != SHA_KEYS:
        return [f"sha256 must hold exactly {sorted(SHA_KEYS)}"]
    problems = [
        f"sha256 {name} is not a sha256"
        for name, value in shas.items()
        if not (isinstance(value, str) and SHA256.match(value))
    ]
    if shas["labels"] != labels_sha:
        problems.append("sha256 labels is not the hash of the labels file")
    if shas["taxonomy"] != taxonomy_sha:
        problems.append("sha256 taxonomy is not the hash of the taxonomy file")
    return problems


def count_problems(counts, rows):
    """Return the faults of the manifest's counts, compared with the rows."""
    expected = {
        "by_topic": dict(Counter(topic for row in rows for topic in row["labels"])),
        "by_client": dict(Counter(row["client"] for row in rows)),
        "by_split": dict(Counter(row["split"] for row in rows)),
    }
    names = {"rows", *expected}
    if not isinstance(counts, dict) or set(counts) != names:
        return [f"counts must hold exactly {sorted(names)}"]
    problems = []
    if counts["rows"] != len(rows):
        problems.append("counts rows is not the number of rows")
    for name, wanted in expected.items():
        given = counts[name]
        if not isinstance(given, dict):
            problems.append(f"counts {name} must be an object")
        elif {key: n for key, n in given.items() if n != 0} != wanted:
            problems.append(f"counts {name} do not match the rows")
    return problems


def review_models(reviews):
    """Return the model of each AI review; None for an entry that is no object."""
    if not isinstance(reviews, list):
        return None
    return [r.get("model") if isinstance(r, dict) else None for r in reviews]


def person_count(rows):
    """Return how many rows have the person's mark."""
    return sum(1 for row in rows if PERSON in row["reviewed_by"])


def agreement_fits(second):
    """Return True if the counts of the second review can stand together.

    A record with the same labels on both sides adds the same number, at least 1,
    to labels_shared and to labels_total. Each other record adds more to
    labels_total than to labels_shared.
    """
    agreed, of = second["agreed"], second["of"]
    shared, total = second["labels_shared"], second["labels_total"]
    if of != SECOND_COUNT or not is_count(agreed, SECOND_COUNT):
        return False
    if not is_count(total, SECOND_COUNT * TOPIC_COUNT) or not is_count(shared, total):
        return False
    if agreed == of:
        return shared == total and shared >= agreed
    return shared >= agreed and total - shared >= of - agreed


def review_problems(manifest, rows):
    """Return the faults of the manifest's review entries."""
    problems = []
    asked = sum(1 for row in rows if SECOND_REVIEWER in row["reviewed_by"])
    persons = person_count(rows)
    counts = {"by_ai_models": len(rows), "second_review": asked, "by_person": persons}
    if manifest["reviewed"] != counts:
        problems.append("reviewed must give the AI, second and person counts")
    reviews = manifest["ai_reviews"]
    if review_models(reviews) != [*MODELS, SECOND_REVIEWER]:
        problems.append("ai_reviews must list the two models, then the second")
    else:
        for review in reviews:
            if set(review) != REVIEW_KEYS:
                problems.append(f"ai_reviews must hold exactly {sorted(REVIEW_KEYS)}")
            elif not SHA256.match(str(review["instructions_sha256"])):
                problems.append("ai_reviews instructions_sha256 is not a sha256")
            elif not DATE.match(str(review["date"])):
                problems.append("ai_reviews date must be YYYY-MM-DD")
    if not is_count(manifest["ai_reviews_agreed_on"], ROW_COUNT):
        problems.append("ai_reviews_agreed_on must be a count of the 300 rows")
    second = manifest["second_review_agreement"]
    if not isinstance(second, dict) or set(second) != AGREEMENT_KEYS:
        names = sorted(AGREEMENT_KEYS)
        problems.append(f"second_review_agreement must hold exactly {names}")
    elif not agreement_fits(second):
        problems.append("second_review_agreement must be counts that fit the 30")
    return problems


def text_problems(manifest, persons):
    """Return the faults of the manifest's plain-words fields."""
    problems = []
    said, wanted = manifest["who_reviewed_what"], plain_words(persons)
    limits = manifest["review_limits"]
    if not isinstance(limits, list) or not limits or not all(map(is_text, limits)):
        problems.append("review_limits must be a list of texts")
        limits = []
    if not isinstance(said, str) or wanted not in said:
        problems.append(f"who_reviewed_what must say: {wanted}")
    else:
        words = " ".join([said, *limits])
        if "by hand" in words.lower() or "human-reviewed" in words.lower():
            problems.append("who_reviewed_what must not say by hand or human-reviewed")
        if PERSON_SAID.findall(words) != ([str(persons)] if persons else []):
            problems.append("who_reviewed_what claims another person's review")
        if persons and NO_PERSON in words:
            problems.append("who_reviewed_what denies the person's review")
    source = manifest["source"]
    if (
        not isinstance(source, dict)
        or set(source) != {"statement", "terms_pointer"}
        or not is_text(source["statement"])
        or source["terms_pointer"] != TERMS_POINTER
    ):
        problems.append("source must hold a statement and the terms pointer")
    if NAMES_A_SEAT.search(json.dumps(manifest)):
        problems.append("the manifest names a seat, a ticket or a ledger entry")
    return problems


def manifest_problems(manifest, rows, labels_sha, taxonomy_sha):
    """Return the faults of the manifest; `rows` already passed row_problems."""
    if not isinstance(manifest, dict) or set(manifest) != MANIFEST_KEYS:
        return [f"the manifest keys must be exactly {sorted(MANIFEST_KEYS)}"]
    problems = sha_problems(manifest["sha256"], labels_sha, taxonomy_sha)
    seeds = {
        "selection": held_out_split.SELECTION_SEED,
        "groups": held_out_split.GROUP_SEED,
        "second_review": held_out_split.SECOND_REVIEW_SEED,
    }
    if manifest["seeds"] != seeds:
        problems.append("seeds are not the seeds of the split")
    if not is_text(manifest["method"]):
        problems.append("method must be text")
    problems += count_problems(manifest["counts"], rows)
    problems += review_problems(manifest, rows)
    return problems + text_problems(manifest, person_count(rows))


# ---------------------------------------------------------- made-up fixtures


def make_pairs():
    """Return 300 made-up (client, id) pairs, sorted: 150, 100 and 50 by client."""
    pairs = []
    for client, count in (("synth_a", 150), ("synth_b", 100), ("synth_c", 50)):
        pairs.extend((client, f"{client}-{n}") for n in range(count))
    return sorted(pairs)


def label_list(index):
    """Return the sorted made-up labels of the record at `index`; some have none."""
    topics = {TOPICS[index % 3]}
    if index % 7 == 0:
        topics.add(TOPICS[(index + 1) % 3])
    if index % 11 == 0:
        topics = set()
    return sorted(topics)


def good_rows(person=False):
    """Return 300 made-up rows that pass every row check.

    With `person`, each held_out row has the person's mark too.
    """
    rows = []
    for index, (client, record_id) in enumerate(make_pairs()):
        held = index < HELD_OUT_COUNT
        asked = held and index % 10 in (0, 4, 8)
        marks = [*MODELS, SECOND_REVIEWER] if asked else list(MODELS)
        if held and person:
            marks.append(PERSON)
        rows.append(
            {
                "id": record_id,
                "client": client,
                "labels": label_list(index),
                "split": "held_out" if held else "train",
                "reviewed_by": marks,
            }
        )
    return rows


def good_manifest(rows):
    """Return a made-up manifest that passes every manifest check."""
    return {
        "sha256": {
            "labels": LABELS_SHA,
            "taxonomy": TAXONOMY_SHA,
            "corpus": "3" * 64,
            "selection": "4" * 64,
            "split": "5" * 64,
        },
        "seeds": {
            "selection": held_out_split.SELECTION_SEED,
            "groups": held_out_split.GROUP_SEED,
            "second_review": held_out_split.SECOND_REVIEW_SEED,
        },
        "method": "a made-up method text",
        "counts": {
            "rows": len(rows),
            "by_topic": dict(Counter(t for row in rows for t in row["labels"])),
            "by_client": dict(Counter(row["client"] for row in rows)),
            "by_split": dict(Counter(row["split"] for row in rows)),
        },
        "reviewed": {
            "by_ai_models": ROW_COUNT,
            "second_review": SECOND_COUNT,
            "by_person": person_count(rows),
        },
        "ai_reviews": [
            {"model": model, "instructions_sha256": "6" * 64, "date": "2026-12-20"}
            for model in [*MODELS, SECOND_REVIEWER]
        ],
        # Made up, by a visible pattern. These are no figures of any review.
        "ai_reviews_agreed_on": 111,
        "second_review_agreement": {
            "agreed": 11,
            "of": SECOND_COUNT,
            "labels_shared": 111,
            "labels_total": 222,
        },
        "who_reviewed_what": plain_words(person_count(rows)),
        "review_limits": ["a made-up limit"],
        "source": {"statement": "made up", "terms_pointer": TERMS_POINTER},
    }


# -------------------------------------------------------- hashing and parsing


def test_lf_and_crlf_copies_hash_alike_and_a_changed_byte_fails(tmp_path):
    """Check that LF, CRLF and mixed copies hash alike and one changed byte fails."""
    text = b"one\ntwo\nthree\n"
    accepted = hashlib.sha256(text).hexdigest()
    copies = {
        "lf": text,
        "crlf": b"one\r\ntwo\r\nthree\r\n",
        "mixed": b"one\r\ntwo\nthree\r\n",
    }
    for name, data in copies.items():
        path = tmp_path / f"{name}.txt"
        path.write_bytes(data)
        assert lf_sha256(path) == accepted
    changed = tmp_path / "changed.txt"
    changed.write_bytes(b"one\ntwo\nthrew\n")
    assert lf_sha256(changed) != accepted
    crlf_changed = tmp_path / "crlf_changed.txt"
    crlf_changed.write_bytes(b"one\r\ntwo\r\nthrew\r\n")
    assert lf_sha256(crlf_changed) != accepted
    # The raw hash of the CRLF copy is not the accepted one: the conversion matters.
    assert hashlib.sha256(copies["crlf"]).hexdigest() != accepted


def test_only_crlf_is_changed_not_a_lone_carriage_return():
    """Check that a lone CR still changes the hash, and a CR before a CRLF stays."""
    assert lf_digest(b"a\rb\n") != lf_digest(b"a\nb\n")
    assert lf_digest(b"a\r\r\nb\n") == hashlib.sha256(b"a\r\nb\n").hexdigest()


def test_parse_rows_reads_crlf_like_lf():
    """Check that a CRLF file gives the same rows as its LF copy."""
    rows = good_rows()[:3]
    lf = "".join(json.dumps(row) + "\n" for row in rows).encode("utf-8")
    assert parse_rows(lf) == rows
    assert parse_rows(lf.replace(b"\n", b"\r\n")) == rows


@pytest.mark.parametrize(
    "data",
    [b'{"id": "a"}', b'{"id": "a"}\n\n{"id": "b"}\n', b"not json\n"],
    ids=["no-last-line-end", "blank-line", "not-json"],
)
def test_parse_rows_refuses_a_bad_file(data):
    """Check that a missing last line end, a blank line and a bad line are refused."""
    with pytest.raises(ValueError):
        parse_rows(data)


# --------------------------------------------------------------- row checks


def test_good_rows_pass():
    """Check that the made-up rows have no fault."""
    assert row_problems(good_rows(), TOPICS) == []


def drop_row(rows):
    """Remove one row."""
    del rows[10]


def reverse_keys(rows):
    """Put the keys of one row in another order."""
    rows[0] = {key: rows[0][key] for key in reversed(KEYS)}


def add_title(rows):
    """Add a sixth key to one row."""
    rows[0]["title"] = "zzmark"


def repeat_id(rows):
    """Give two rows the same id."""
    rows[5]["id"] = rows[4]["id"]


def label_outside(rows):
    """Give one row a label that taxonomy v1 does not have."""
    rows[0]["labels"] = ["sewage"]


def labels_unsorted(rows):
    """Put the labels of one row out of order."""
    rows[1]["labels"] = ["zoning", "housing"]


def label_repeated(rows):
    """Repeat a label inside one row."""
    rows[1]["labels"] = ["housing", "housing"]


def bad_split(rows):
    """Give one row a split that is neither held_out nor train."""
    rows[0]["split"] = "test"


def held_out_short(rows):
    """Move one held_out row without the second mark to train."""
    rows[1]["split"] = "train"


def held_out_more(rows):
    """Move one train row to held_out."""
    rows[150]["split"] = "held_out"


def second_short(rows):
    """Take the second mark from one row."""
    rows[0]["reviewed_by"] = list(MODELS)


def second_more(rows):
    """Add the second mark to one more held_out row."""
    rows[1]["reviewed_by"] = [*MODELS, SECOND_REVIEWER]


def second_on_train(rows):
    """Put the second mark on a train row."""
    rows[150]["reviewed_by"] = [*MODELS, SECOND_REVIEWER]


def models_reversed(rows):
    """List the two models in the other order."""
    rows[2]["reviewed_by"] = list(reversed(MODELS))


def one_model(rows):
    """List only one model."""
    rows[2]["reviewed_by"] = [MODELS[0]]


def other_reviewer(rows):
    """Name another second reviewer in the mark."""
    rows[0]["reviewed_by"] = [*MODELS, "someone_else"]


def swap_rows(rows):
    """Put two rows out of order."""
    rows[20], rows[21] = rows[21], rows[20]


ROW_FAULTS = {
    "row-missing": (drop_row, "299 rows, not 300"),
    "keys-reversed": (reverse_keys, "the keys are not"),
    "sixth-key": (add_title, "the keys are not"),
    "repeated-id": (repeat_id, "a repeated id"),
    "label-outside": (label_outside, "labels must be a sorted topic list"),
    "labels-unsorted": (labels_unsorted, "labels must be a sorted topic list"),
    "label-repeated": (label_repeated, "labels must be a sorted topic list"),
    "bad-split": (bad_split, "split must be held_out or train"),
    "held-out-99": (held_out_short, "99 held_out rows, not 100"),
    "held-out-101": (held_out_more, "101 held_out rows, not 100"),
    "second-29": (second_short, "29 rows with the second mark, not 30"),
    "second-31": (second_more, "31 rows with the second mark, not 30"),
    "second-on-train": (second_on_train, "on a training record"),
    "models-reversed": (models_reversed, "reviewed_by must be"),
    "one-model": (one_model, "reviewed_by must be"),
    "other-reviewer": (other_reviewer, "reviewed_by must be"),
    "rows-unsorted": (swap_rows, "not sorted by client and id"),
}


@pytest.mark.parametrize("name", sorted(ROW_FAULTS))
def test_each_row_fault_is_found(name):
    """Check that each fault of the rows is reported."""
    fault, fragment = ROW_FAULTS[name]
    rows = good_rows()
    fault(rows)
    problems = row_problems(rows, TOPICS)
    assert any(fragment in problem for problem in problems), problems


# ----------------------------------------------------------- manifest checks


def check_good(manifest, rows):
    """Return the manifest's faults against the made-up hashes."""
    return manifest_problems(manifest, rows, LABELS_SHA, TAXONOMY_SHA)


def test_a_good_manifest_passes():
    """Check that the made-up manifest has no fault."""
    rows = good_rows()
    assert check_good(good_manifest(rows), rows) == []


def test_a_topic_with_no_row_may_be_listed_with_zero_or_left_out():
    """Check that a zero count is accepted whether it is listed or not."""
    rows = good_rows()
    for row in rows:
        row["labels"] = [topic for topic in row["labels"] if topic != "transportation"]
    manifest = good_manifest(rows)
    assert "transportation" not in manifest["counts"]["by_topic"]
    assert check_good(manifest, rows) == []
    manifest["counts"]["by_topic"]["transportation"] = 0
    assert check_good(manifest, rows) == []


def add_key(manifest):
    """Add a key the manifest does not have."""
    manifest["title"] = "zzmark"


def drop_source(manifest):
    """Remove the source."""
    del manifest["source"]


def short_sha(manifest):
    """Give the corpus a value that is not a sha256."""
    manifest["sha256"]["corpus"] = "abc"


def other_labels_sha(manifest):
    """Give the labels a hash that is not the file's."""
    manifest["sha256"]["labels"] = "0" * 64


def other_taxonomy_sha(manifest):
    """Give the taxonomy a hash that is not the file's."""
    manifest["sha256"]["taxonomy"] = "0" * 64


def other_seed(manifest):
    """Change the selection seed."""
    manifest["seeds"]["selection"] += 1


def empty_method(manifest):
    """Blank the method."""
    manifest["method"] = " "


def count_rows(manifest):
    """Change the row count."""
    manifest["counts"]["rows"] = 299


def count_topic(manifest):
    """Change one topic count."""
    manifest["counts"]["by_topic"]["housing"] += 1


def count_client(manifest):
    """Change one client count."""
    manifest["counts"]["by_client"]["synth_a"] -= 1


def count_split(manifest):
    """Change one split count."""
    manifest["counts"]["by_split"]["held_out"] = 99


def person_claimed(manifest):
    """Say that a person reviewed 30 records."""
    manifest["reviewed"]["by_person"] = 30


def reviews_reversed(manifest):
    """List the AI reviews in the other order."""
    manifest["ai_reviews"].reverse()


def review_sha(manifest):
    """Give one review a bad instructions hash."""
    manifest["ai_reviews"][0]["instructions_sha256"] = "x"


def review_date(manifest):
    """Give one review a bad date."""
    manifest["ai_reviews"][1]["date"] = "20 December 2026"


def agreed_too_many(manifest):
    """Give the two AI reviews more agreements than there are records."""
    manifest["ai_reviews_agreed_on"] = 301


def second_agreed_too_many(manifest):
    """Give the second review more agreements than the 30."""
    manifest["second_review_agreement"]["agreed"] = 31


def second_of_wrong(manifest):
    """Change the 30 of the second review."""
    manifest["second_review_agreement"]["of"] = 29


def second_without_labels(manifest):
    """Leave out one of the two counts in labels."""
    del manifest["second_review_agreement"]["labels_total"]


def second_shared_more(manifest):
    """Share more labels than there are."""
    second = manifest["second_review_agreement"]
    second["labels_shared"] = second["labels_total"] + 1


def second_shared_few(manifest):
    """Share fewer labels than there are records with the same set."""
    second = manifest["second_review_agreement"]
    second["labels_shared"] = second["agreed"] - 1


def second_all_agreed(manifest):
    """Say that all 30 agree while the labels differ."""
    manifest["second_review_agreement"]["agreed"] = 30


def second_few_differences(manifest):
    """Let only one label differ while many records do."""
    second = manifest["second_review_agreement"]
    second["labels_total"] = second["labels_shared"] + 1


def words_by_hand(manifest):
    """Say the set was reviewed by hand."""
    manifest["who_reviewed_what"] = f"{plain_words(0)} All of it was reviewed by hand."


def words_missing(manifest):
    """Leave out the plain sentence."""
    manifest["who_reviewed_what"] = "Reviewed."


def limits_as_text(manifest):
    """Give the limits as one text."""
    manifest["review_limits"] = "a made-up limit"


def limits_empty(manifest):
    """Give no limit."""
    manifest["review_limits"] = []


def limit_claims_person(manifest):
    """Claim a person's review in a limit."""
    claim = "A person has reviewed 100 of the 300 records."
    manifest["review_limits"].append(claim)


def other_pointer(manifest):
    """Point the source at another file."""
    manifest["source"]["terms_pointer"] = "docs/other.md"


def names_a_seat(manifest):
    """Name a seat in the method."""
    manifest["method"] = "drawn by exec_0"


def names_a_ticket(manifest):
    """Name a ticket in the source statement."""
    manifest["source"]["statement"] = "see T-000"


MANIFEST_FAULTS = {
    "extra-key": (add_key, "the manifest keys must be exactly"),
    "missing-key": (drop_source, "the manifest keys must be exactly"),
    "sha-form": (short_sha, "sha256 corpus is not a sha256"),
    "labels-hash": (other_labels_sha, "sha256 labels is not the hash"),
    "taxonomy-hash": (other_taxonomy_sha, "sha256 taxonomy is not the hash"),
    "seed": (other_seed, "seeds are not the seeds of the split"),
    "method": (empty_method, "method must be text"),
    "count-rows": (count_rows, "counts rows is not"),
    "count-topic": (count_topic, "counts by_topic do not match"),
    "count-client": (count_client, "counts by_client do not match"),
    "count-split": (count_split, "counts by_split do not match"),
    "reviewed": (person_claimed, "reviewed must give"),
    "reviews-reversed": (reviews_reversed, "ai_reviews must list the two models"),
    "review-sha": (review_sha, "instructions_sha256 is not a sha256"),
    "review-date": (review_date, "ai_reviews date must be"),
    "agreed-301": (agreed_too_many, "ai_reviews_agreed_on must be"),
    "second-agreed-31": (second_agreed_too_many, "second_review_agreement must be"),
    "second-of-29": (second_of_wrong, "second_review_agreement must be"),
    "second-no-labels": (second_without_labels, "must hold exactly"),
    "second-shared-more": (second_shared_more, "second_review_agreement must be"),
    "second-shared-few": (second_shared_few, "second_review_agreement must be"),
    "second-all-agreed": (second_all_agreed, "second_review_agreement must be"),
    "second-few": (second_few_differences, "second_review_agreement must be"),
    "by-hand": (words_by_hand, "must not say by hand"),
    "plain-words-missing": (words_missing, "who_reviewed_what must say"),
    "limits-text": (limits_as_text, "review_limits must be a list"),
    "limits-empty": (limits_empty, "review_limits must be a list"),
    "limit-claims-person": (limit_claims_person, "claims another person's review"),
    "terms-pointer": (other_pointer, "source must hold"),
    "names-a-seat": (names_a_seat, "names a seat, a ticket"),
    "names-a-ticket": (names_a_ticket, "names a seat, a ticket"),
}


@pytest.mark.parametrize("name", sorted(MANIFEST_FAULTS))
def test_each_manifest_fault_is_found(name):
    """Check that each fault of the manifest is reported."""
    fault, fragment = MANIFEST_FAULTS[name]
    rows = good_rows()
    manifest = copy.deepcopy(good_manifest(rows))
    fault(manifest)
    problems = check_good(manifest, rows)
    assert any(fragment in problem for problem in problems), problems


@pytest.mark.parametrize(
    "word",
    ["L00", "L000", "E-0", "PG-000", "R-000", "RPT-000", "UAI-000", "T-000br"],
)
def test_an_issue_or_record_id_in_the_manifest_is_found(word):
    """Check that a made-up id of each form is reported."""
    rows = good_rows()
    manifest = good_manifest(rows)
    manifest["source"]["statement"] = f"see {word}"
    problems = check_good(manifest, rows)
    assert any("names a seat, a ticket" in problem for problem in problems), problems


@pytest.mark.parametrize(
    "word",
    [
        "0123456789abcdef" * 4,
        "2026-12-20",
        "all-MiniLM-L12-v2",
        "Apache-2.0",
        "CC-BY-4.0",
        "SHA-256",
        "synth_l10",
        held_out_split.METHOD,
    ],
)
def test_words_that_a_manifest_needs_are_not_read_as_ids(word):
    """Check that a hash, a date, a model, a license or a client name passes."""
    rows = good_rows()
    manifest = good_manifest(rows)
    manifest["source"]["statement"] = f"made up: {word}"
    assert check_good(manifest, rows) == []


# ------------------------------------------------------- the person's review


def person_short(rows):
    """Take the person's mark from one held_out row."""
    rows[1]["reviewed_by"].remove(PERSON)


def person_on_train(rows):
    """Put the person's mark on a train row."""
    rows[150]["reviewed_by"].append(PERSON)


def person_before_second(rows):
    """Put the person's mark before the second reviewer's."""
    rows[0]["reviewed_by"] = [*MODELS, PERSON, SECOND_REVIEWER]


PERSON_FAULTS = {
    "person-99": (person_short, "99 rows with the person's mark"),
    "person-on-train": (person_on_train, "the person's mark on a training record"),
    "person-before-second": (person_before_second, "reviewed_by must be"),
}


@pytest.mark.parametrize("name", sorted(PERSON_FAULTS))
def test_each_fault_of_the_persons_mark_is_found(name):
    """Check a missing mark, one on the wrong side and one in the wrong place."""
    fault, fragment = PERSON_FAULTS[name]
    rows = good_rows(person=True)
    fault(rows)
    problems = row_problems(rows, TOPICS)
    assert any(fragment in problem for problem in problems), problems


def test_rows_and_manifest_with_the_persons_review_pass():
    """Check the mark on the 100, beside the second reviewer's on 30 of them."""
    rows = good_rows(person=True)
    assert row_problems(rows, TOPICS) == []
    assert rows[0]["reviewed_by"] == [*MODELS, SECOND_REVIEWER, PERSON]
    manifest = good_manifest(rows)
    assert manifest["reviewed"]["by_person"] == HELD_OUT_COUNT
    manifest["who_reviewed_what"] += " No person has reviewed the other 200."
    assert check_good(manifest, rows) == []


@pytest.mark.parametrize(
    ("person", "count"), [(False, 100), (True, 0), (True, 30), (True, 99)]
)
def test_a_wrong_count_of_the_persons_review_is_found(person, count):
    """Check that by_person has to be the number of marks."""
    rows = good_rows(person)
    manifest = good_manifest(rows)
    manifest["reviewed"]["by_person"] = count
    problems = check_good(manifest, rows)
    assert "reviewed must give the AI, second and person counts" in problems


@pytest.mark.parametrize(
    ("person", "said"),
    [
        (False, plain_words(100)),
        (False, f"{plain_words(0)} A person has reviewed 100 of the 300 records."),
        (True, plain_words(0)),
        (True, f"{plain_words(100)} {NO_PERSON}"),
        (True, plain_words(30)),
    ],
    ids=["claims", "claims-too", "denies", "denies-too", "other-number"],
)
def test_a_sentence_that_does_not_fit_the_marks_is_found(person, said):
    """Check a claimed, a denied and a wrongly counted person's review."""
    rows = good_rows(person)
    manifest = good_manifest(rows)
    manifest["who_reviewed_what"] = said
    problems = check_good(manifest, rows)
    assert any("who_reviewed_what" in problem for problem in problems), problems


# -------------------------------------- the two files, once they are committed


def test_the_committed_files_pass():
    """Check the real labels file and manifest once they are committed."""
    present = [LABELS_FILE.is_file(), MANIFEST_FILE.is_file()]
    if not any(present):
        pytest.skip("the labels file and its manifest are not committed yet")
    assert all(present), "only one of the labels file and the manifest exists"
    rows = parse_rows(LABELS_FILE.read_bytes())
    topics, _ = check_labels.read_taxonomy(TAXONOMY_FILE)
    assert row_problems(rows, topics) == []
    manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    labels_sha, taxonomy_sha = lf_sha256(LABELS_FILE), lf_sha256(TAXONOMY_FILE)
    assert manifest_problems(manifest, rows, labels_sha, taxonomy_sha) == []
