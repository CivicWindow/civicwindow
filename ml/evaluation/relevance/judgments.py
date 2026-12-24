"""The judgment file format, its checker and the seeded sample. Standard library only.

One JSON object per line, one pair per line, one judge per file. The interest fields are
PROVISIONAL until the interest-profile contract exists.

    python -m ml.evaluation.relevance.judgments PRIMARY [--second FILE] [--review FILE]
        [--min-pairs 150] [--min-near-match 30] [--sample-share 0.2 --seed 1]
"""

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

from ml.corpus.build_corpus import clean_title

LABELS = ("relevant", "near_match", "irrelevant")
NEAR_MATCH_REASONS = ("wrong_place", "wrong_time", "wrong_body")
TEXT_FIELDS = (
    "pair_id",
    "interest_id",
    "interest_text",
    "municipality",
    "source_id",
    "source_link",
    "record_text",
    "label",
    "judge_id",
    "prompt_sha256",
)
FIELDS = (*TEXT_FIELDS, "near_match_reason")
# rank.py embeds these as they stand, so each must already be as clean_title leaves it.
EMBEDDED_FIELDS = ("interest_text", "record_text")
# What a second or reviewing judge must have been shown unchanged.
SHOWN_FIELDS = (
    "interest_id",
    "interest_text",
    "municipality",
    "source_id",
    "source_link",
    "record_text",
)
# The sha256 of the frozen judging prompt, in lowercase hex.
PROMPT_SHA256 = re.compile(r"[0-9a-f]{64}")


def record_key(pair: dict) -> tuple[str, str]:
    """Return the record's name: its municipality and source id."""
    return pair["municipality"], pair["source_id"]


def _is_scalar_text(text: str) -> bool:
    return not any(0xD800 <= ord(char) <= 0xDFFF for char in text)


def _line_errors(number: int, pair: object) -> list[str]:
    if not isinstance(pair, dict):
        return [f"line {number}: not a JSON object"]
    errors = []
    missing = [name for name in FIELDS if name not in pair]
    unknown = sorted(set(pair) - set(FIELDS))
    if missing:
        errors.append(f"line {number}: missing field {', '.join(missing)}")
    if unknown:
        errors.append(f"line {number}: unknown field {', '.join(unknown)}")
    for name in TEXT_FIELDS:
        value = pair.get(name)
        if name in pair and (not isinstance(value, str) or not value.strip()):
            errors.append(f"line {number}: {name} must be a non-empty string")
        elif name in pair and not _is_scalar_text(value):
            # A lone surrogate cannot be encoded for the seeded hash.
            errors.append(f"line {number}: {name} text_not_scalar")
        elif name in EMBEDDED_FIELDS and name in pair and clean_title(value) != value:
            errors.append(f"line {number}: {name} has whitespace that must be cleaned")
    if errors:
        return errors
    label, reason = pair["label"], pair["near_match_reason"]
    if label not in LABELS:
        errors.append(f"line {number}: label is not one of {', '.join(LABELS)}")
    elif label == "near_match" and reason not in NEAR_MATCH_REASONS:
        errors.append(f"line {number}: a near_match needs a near_match_reason")
    elif label != "near_match" and reason is not None:
        errors.append(f"line {number}: only a near_match has a near_match_reason")
    if not pair["source_link"].startswith(("https://", "http://")):
        errors.append(f"line {number}: source_link is not an http(s) link")
    if not PROMPT_SHA256.fullmatch(pair["prompt_sha256"]):
        errors.append(f"line {number}: prompt_sha256 is not 64 lowercase hex digits")
    return errors


def parse(text: str) -> tuple[list[dict], list[str]]:
    """Return the pairs and every error found. Pairs with a line error are left out."""
    pairs, errors = [], []
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    for number, line in enumerate(lines, start=1):
        try:
            pair = json.loads(line)
        except json.JSONDecodeError:
            errors.append(f"line {number}: not valid JSON")
            continue
        found = _line_errors(number, pair)
        errors.extend(found)
        if not found:
            pairs.append(pair)
    if not lines:
        errors.append("the file has no pair")
    errors.extend(_file_errors(pairs))
    return pairs, errors


def _file_errors(pairs: list[dict]) -> list[str]:
    errors = []
    ids, couples, interests, records = set(), set(), {}, {}
    for pair in pairs:
        name = pair["pair_id"]
        couple = (pair["interest_id"], *record_key(pair))
        if name in ids:
            errors.append(f"{name}: duplicate pair_id")
        if couple in couples:
            errors.append(f"{name}: this interest and record are already paired")
        ids.add(name)
        couples.add(couple)
        text = interests.setdefault(pair["interest_id"], pair["interest_text"])
        if text != pair["interest_text"]:
            errors.append(f"{name}: interest_text differs for one interest_id")
        shown = (pair["source_link"], pair["record_text"])
        if records.setdefault(record_key(pair), shown) != shown:
            errors.append(f"{name}: one record has two links or texts")
    if len({pair["judge_id"] for pair in pairs}) > 1:
        errors.append("the file has more than one judge_id")
    if len({pair["prompt_sha256"] for pair in pairs}) > 1:
        errors.append("the file has more than one prompt_sha256")
    return errors


def load(path: str | Path) -> list[dict]:
    """Read a judgment file; raise ``ValueError`` naming every error."""
    pairs, errors = parse(Path(path).read_text(encoding="utf-8"))
    if errors:
        raise ValueError(f"{Path(path).name}: " + "; ".join(errors))
    return pairs


def overlap_errors(primary: list[dict], other: list[dict]) -> list[str]:
    """Return the errors of a second-judge or review file against the primary file."""
    by_id = {pair["pair_id"]: pair for pair in primary}
    errors = []
    for pair in other:
        base = by_id.get(pair["pair_id"])
        if base is None:
            errors.append(f"{pair['pair_id']}: not in the primary file")
            continue
        if any(base[name] != pair[name] for name in SHOWN_FIELDS):
            errors.append(f"{pair['pair_id']}: the judge was shown something else")
        if base["judge_id"] == pair["judge_id"]:
            errors.append(f"{pair['pair_id']}: the same judge as the primary file")
    return errors


def second_errors(primary: list[dict], second: list[dict]) -> list[str]:
    """Return the overlap errors, and refuse another prompt or a pair left out.

    The second judge labels every pair of the primary file with the same frozen
    prompt. A row that carries a primary label field is already refused by ``parse``
    as an unknown field.
    """
    errors = overlap_errors(primary, second)
    prompts = {pair["prompt_sha256"] for pair in primary}
    for pair in second:
        if pair["prompt_sha256"] not in prompts:
            errors.append(f"{pair['pair_id']}: another prompt than the primary")
    given = {pair["pair_id"] for pair in second}
    left_out = [pair["pair_id"] for pair in primary if pair["pair_id"] not in given]
    if left_out:
        errors.append(
            f"{len(left_out)} of {len(primary)} pairs are not in the second file, "
            f"the first is {left_out[0]}"
        )
    return errors


def count_errors(pairs: list[dict], min_pairs: int, min_near_match: int) -> list[str]:
    """Return errors when the file is smaller than the completion criteria ask."""
    errors = []
    near = sum(1 for pair in pairs if pair["label"] == "near_match")
    if len(pairs) < min_pairs:
        errors.append(f"{len(pairs)} pairs, at least {min_pairs} needed")
    if near < min_near_match:
        errors.append(f"{near} near-match pairs, at least {min_near_match} needed")
    return errors


def seeded_key(seed: int, *parts: str) -> str:
    """Return a stable key that does not depend on labels, scores or input order."""
    return hashlib.sha256("|".join((str(seed), *parts)).encode("utf-8")).hexdigest()


def draw_ids(
    pairs: list[dict], size: int, seed: int, least: int | None = None
) -> list[str]:
    """Return the ids of a seeded draw of ``size`` pairs, in the order of the ids.

    With ``least``, the draw is stratified by label: each label gets its share of
    ``size`` and at least ``least`` pairs, or all that it has. A ``size`` too small
    for that gives every label the same number first.
    """
    if not 0 < size <= len(pairs):
        raise ValueError(f"cannot draw {size} of {len(pairs)} pairs")
    strata: dict[str | None, list[str]] = {}
    for pair in sorted(pairs, key=lambda p: seeded_key(seed, p["pair_id"])):
        stratum = None if least is None else pair["label"]
        strata.setdefault(stratum, []).append(pair["pair_id"])
    floor = min(least or 0, size // len(strata))
    count = {label: min(floor, len(ids)) for label, ids in strata.items()}
    while sum(count.values()) < size:
        label = min(
            (name for name in strata if count[name] < len(strata[name])),
            key=lambda name: ((count[name] + 0.5) / len(strata[name]), name),
        )
        count[label] += 1
    return sorted(i for label, ids in strata.items() for i in ids[: count[label]])


def sample_ids(pairs: list[dict], share: float, seed: int) -> list[str]:
    """Return the ids of a seeded sample of ``share`` of the pairs, rounded up."""
    if not 0 < share <= 1:
        raise ValueError("share must be above 0 and at most 1")
    return draw_ids(pairs, math.ceil(share * len(pairs) - 1e-9), seed)


def given_path(value: str) -> str:
    """Return the path of an option; refuse an empty one, as an unset variable gives."""
    if not value:
        raise argparse.ArgumentTypeError("the path is empty")
    return value


def main(argv: list[str] | None = None) -> int:
    """Check the files. Exit 0 when clean, 1 with one line per error."""
    parser = argparse.ArgumentParser(description="Check relevance judgment files.")
    parser.add_argument("primary")
    parser.add_argument("--second", type=given_path)
    parser.add_argument("--review", type=given_path)
    parser.add_argument("--min-pairs", type=int, default=0)
    parser.add_argument("--min-near-match", type=int, default=0)
    parser.add_argument("--sample-share", type=float)
    parser.add_argument("--seed", type=int)
    args = parser.parse_args(argv)
    if args.sample_share is not None and args.seed is None:
        parser.error("--sample-share needs --seed")
    try:
        primary = load(args.primary)
        errors = count_errors(primary, args.min_pairs, args.min_near_match)
        if args.second:
            errors.extend(second_errors(primary, load(args.second)))
        if args.review:
            errors.extend(overlap_errors(primary, load(args.review)))
    except (OSError, ValueError) as error:
        errors = [str(error)]
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    if args.sample_share is not None:
        print("\n".join(sample_ids(primary, args.sample_share, args.seed)))
    else:
        print(f"OK: {len(primary)} pairs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
