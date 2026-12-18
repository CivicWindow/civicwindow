"""Length in tokens of the titles in a sample corpus file; numbers only.

Command:
  --corpus FILE --tokenizer FILE --limits N [N ...]

The command reads a corpus file (one JSON object per line, as build_corpus.py
writes it) and a tokenizer file from local paths. It counts each title's length
in tokens with the special tokens counted and no cut. It downloads nothing and
never loads a tokenizer by name. No tokenizer and no limit is built in.

Output: one JSON object on stdout, numbers and two hashes only: the count of
titles measured, the count of records without a title, the smallest, median,
90th, 95th and 99th percentile and largest length, for each limit the count of
titles over it (longer than the limit), and the sha256 of the corpus file and of
the tokenizer file. With no title measured, the six length values are null. It
never prints or stores a title or a record id, and it writes no file.

Exit codes: 0 done; 2 a refused input (corpus, tokenizer file, missing package)
or a failed read. A usage error also exits 2.

The tokenizers package is needed and the ml project does not list it; it is
imported inside load_tokenizer only, so the rest of this file runs without it.
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import re
import sys
from pathlib import Path

# How many titles go to the tokenizer in one call.
BATCH = 1024
# Half of a character pair: a JSON escape such as \ud800 with no partner. UTF-8
# cannot hold it, so a title with one cannot be given to the tokenizer. Same
# pattern and same stop as build_corpus.py.
HALF_PAIR = re.compile(r"[\ud800-\udfff]")


class LengthsError(Exception):
    """A refused input. The command exits with `exit_code`."""

    exit_code = 2


def positive_int(text):
    """Return `text` as a whole number of 1 or more, for a --limits value."""
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("a limit must be a whole number") from None
    if value < 1:
        raise argparse.ArgumentTypeError("a limit must be 1 or more")
    return value


def is_null(value):
    """Return True for a value that holds no text."""
    return not isinstance(value, str) or not value.strip()


def read_bytes(path, role):
    """Return a file's bytes; a failure names the role and the error type only."""
    try:
        return Path(path).read_bytes()
    except OSError as err:
        raise LengthsError(f"cannot read the {role}: {type(err).__name__}") from None


def sha256_bytes(data):
    """Return the sha256 of some bytes."""
    return hashlib.sha256(data).hexdigest()


def read_titles(data):
    """Return (titles, count of records without a title) from the corpus bytes.

    Only the "title" key of each line is used. A title that is missing, not text
    or blank counts as without a title. A title with half of a character pair is
    refused. A message names the line number only, never a title or an id.
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise LengthsError("the corpus file is not UTF-8") from None
    titles = []
    without_title = 0
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise LengthsError(f"corpus line {number}: not valid JSON") from None
        if not isinstance(row, dict):
            raise LengthsError(f"corpus line {number}: not an object")
        title = row.get("title")
        if is_null(title):
            without_title += 1
            continue
        if HALF_PAIR.search(title):
            raise LengthsError(
                f"corpus line {number}: the title holds half of a character pair"
            )
        titles.append(title)
    return titles, without_title


def load_tokenizer(data):
    """Return a tokenizer made from the bytes of a tokenizer file.

    Any cut or padding that the file sets is switched off, so a length is the
    full length of the title. A failure names the error type only.
    """
    try:
        from tokenizers import Tokenizer
    except ImportError:
        raise LengthsError("the tokenizers package is not installed") from None
    try:
        tokenizer = Tokenizer.from_str(data.decode("utf-8"))
    except Exception as err:
        raise LengthsError(
            f"the tokenizer file is not usable: {type(err).__name__}"
        ) from None
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return tokenizer


def token_lengths(tokenizer, titles):
    """Return the length in tokens of each title, special tokens counted."""
    lengths = []
    for start in range(0, len(titles), BATCH):
        batch = titles[start : start + BATCH]
        try:
            encodings = tokenizer.encode_batch(batch, add_special_tokens=True)
        except Exception as err:
            raise LengthsError(
                f"the tokenizer failed on a batch of titles: {type(err).__name__}"
            ) from None
        lengths += [len(encoding.ids) for encoding in encodings]
    return lengths


def nearest_rank(ordered, percent):
    """Return the value at the nearest rank of `percent` in a sorted list.

    The rank is the percent of the count, rounded up, and at least 1. For an even
    count the median is the lower of the two middle values. An empty list gives
    None.
    """
    if not ordered:
        return None
    rank = max(1, (percent * len(ordered) + 99) // 100)
    return ordered[rank - 1]


def summarize(lengths, without_title, limits, corpus_sha256, tokenizer_sha256):
    """Return the numbers to print: counts, percentiles, limits, two hashes."""
    ordered = sorted(lengths)
    return {
        "titles": len(ordered),
        "without_title": without_title,
        "min": ordered[0] if ordered else None,
        "median": nearest_rank(ordered, 50),
        "p90": nearest_rank(ordered, 90),
        "p95": nearest_rank(ordered, 95),
        "p99": nearest_rank(ordered, 99),
        "max": ordered[-1] if ordered else None,
        "over_limit": [
            {
                "limit": limit,
                "titles_over": len(ordered) - bisect.bisect_right(ordered, limit),
            }
            for limit in limits
        ],
        "corpus_sha256": corpus_sha256,
        "tokenizer_sha256": tokenizer_sha256,
    }


def measure(corpus, tokenizer, limits):
    """Read the two files and return the numbers for the titles in the corpus."""
    corpus_data = read_bytes(corpus, "corpus file")
    tokenizer_data = read_bytes(tokenizer, "tokenizer file")
    titles, without_title = read_titles(corpus_data)
    loaded = load_tokenizer(tokenizer_data)
    lengths = token_lengths(loaded, titles)
    return summarize(
        lengths,
        without_title,
        limits,
        sha256_bytes(corpus_data),
        sha256_bytes(tokenizer_data),
    )


def make_parser():
    """Return the command-line parser."""
    parser = argparse.ArgumentParser(
        prog="title_lengths",
        description="Token lengths of the titles in a corpus file, numbers only.",
    )
    parser.add_argument("--corpus", required=True, help="the corpus file")
    parser.add_argument("--tokenizer", required=True, help="the tokenizer file")
    parser.add_argument(
        "--limits",
        required=True,
        nargs="+",
        type=positive_int,
        help="one or more limits in tokens",
    )
    return parser


def main(argv=None):
    """Run the command; return its exit code."""
    args = make_parser().parse_args(argv)
    try:
        result = measure(args.corpus, args.tokenizer, sorted(set(args.limits)))
    except LengthsError as err:
        print(f"title_lengths: {err}", file=sys.stderr)
        return err.exit_code
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
