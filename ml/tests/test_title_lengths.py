"""Tests for ml/corpus/title_lengths.py: token lengths of titles, numbers only.

Synthetic fixtures only: every title is made up, and the tokenizer is a small one
made in the test or a stand-in. No test opens a socket, and no test reads a real
corpus, a real record or a real tokenizer. The tests that need the tokenizers
package are skipped where it is not installed.
"""

from __future__ import annotations

import hashlib
import json
import socket
import sys
from pathlib import Path

import pytest

from ml.corpus import title_lengths

PLACEHOLDER = b"synthetic tokenizer bytes"
KEYS = {
    "titles",
    "without_title",
    "min",
    "median",
    "p90",
    "p95",
    "p99",
    "max",
    "over_limit",
    "corpus_sha256",
    "tokenizer_sha256",
}
# Titles of one to five words. The stand-in tokenizer gives each word one token and
# adds two special tokens, so these titles are 3, 4, 5, 6 and 7 tokens long.
WORDS = [
    "alpha",
    "alpha beta",
    "alpha beta gamma",
    "alpha beta gamma delta",
    "alpha beta gamma delta epsilon",
]


class NetworkBlockedError(AssertionError):
    """Raised when a test reaches for the network."""


def _refuse(*args, **kwargs):
    """Stand in for socket.socket.connect: refuse every connection."""
    raise NetworkBlockedError("a test tried to open a connection")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Make any test that opens a connection fail."""
    monkeypatch.setattr(socket.socket, "connect", _refuse)


def row(number, title):
    """Return a corpus record with a made-up id and the given title."""
    return {"id": f"synthalpha-{number}", "client": "synthalpha", "title": title}


def synthetic_rows():
    """Return five records with a title and five without one."""
    rows = [row(n, title) for n, title in enumerate(WORDS, start=1)]
    rows += [
        row(6, None),
        row(7, ""),
        row(8, "   "),
        {"id": "synthalpha-9", "client": "synthalpha"},
        row(10, 12),
    ]
    return rows


def write_files(root, rows, tokenizer_bytes=PLACEHOLDER):
    """Write a corpus file and a tokenizer file; return their paths."""
    corpus = root / "corpus_synthetic.jsonl"
    text = "".join(json.dumps(item) + "\n" for item in rows)
    corpus.write_bytes(text.encode("utf-8"))
    tokenizer = root / "tokenizer_synthetic.json"
    tokenizer.write_bytes(tokenizer_bytes)
    return corpus, tokenizer


def run(corpus, tokenizer, *limits):
    """Run the command on two files and some limits; return its exit code."""
    args = ["--corpus", str(corpus), "--tokenizer", str(tokenizer)]
    return title_lengths.main([*args, "--limits", *map(str, limits)])


class Encoding:
    """Stand in for one encoding: it has a list of ids."""

    def __init__(self, count):
        """Give the encoding `count` ids."""
        self.ids = list(range(count))


class FakeTokenizer:
    """Stand in for a tokenizer: a token for each word, and two special ones."""

    def __init__(self):
        """Start with no recorded call."""
        self.calls = []

    def encode_batch(self, batch, add_special_tokens=True):
        """Record the call and return one encoding for each title."""
        self.calls.append((list(batch), add_special_tokens))
        extra = 2 if add_special_tokens else 0
        return [Encoding(len(title.split()) + extra) for title in batch]


class FailingTokenizer:
    """Stand in for a tokenizer that fails and puts a title in its message."""

    def encode_batch(self, batch, add_special_tokens=True):
        """Raise an error whose text holds a made-up title."""
        raise ValueError("synthetic secret title alpha beta")


@pytest.fixture
def fake(monkeypatch):
    """Use the stand-in tokenizer in place of the tokenizers package."""
    tokenizer = FakeTokenizer()
    monkeypatch.setattr(title_lengths, "load_tokenizer", lambda data: tokenizer)
    return tokenizer


# ---------------------------------------------------------------- the numbers


def test_the_numbers_for_five_titles_and_five_records_without(tmp_path, capsys, fake):
    """Check every number printed, with limits given out of order and twice."""
    corpus, tokenizer = write_files(tmp_path, synthetic_rows())
    assert run(corpus, tokenizer, 6, 4, 4) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out.endswith("}\n")
    assert json.loads(captured.out) == {
        "titles": 5,
        "without_title": 5,
        "min": 3,
        "median": 5,
        "p90": 7,
        "p95": 7,
        "p99": 7,
        "max": 7,
        "over_limit": [
            {"limit": 4, "titles_over": 3},
            {"limit": 6, "titles_over": 1},
        ],
        "corpus_sha256": hashlib.sha256(corpus.read_bytes()).hexdigest(),
        "tokenizer_sha256": hashlib.sha256(PLACEHOLDER).hexdigest(),
    }


def test_nearest_rank_is_whole_number_arithmetic():
    """Check the rank rule: percent of the count rounded up, at least 1."""
    hundred = list(range(1, 101))
    ranks = [title_lengths.nearest_rank(hundred, p) for p in (50, 90, 95, 99)]
    assert ranks == [50, 90, 95, 99]
    ten = list(range(1, 11))
    ranks = [title_lengths.nearest_rank(ten, p) for p in (50, 90, 95, 99)]
    assert ranks == [5, 9, 10, 10]
    assert title_lengths.nearest_rank([1, 2, 3, 4], 50) == 2
    assert title_lengths.nearest_rank([4, 9], 50) == 4
    assert title_lengths.nearest_rank([7], 99) == 7
    assert title_lengths.nearest_rank([], 50) is None


def test_a_title_at_the_limit_is_not_over_it():
    """Check that only a length greater than the limit counts."""
    result = title_lengths.summarize([5, 8, 5, 3], 0, [5, 8, 2], "c", "t")
    assert result["over_limit"] == [
        {"limit": 5, "titles_over": 1},
        {"limit": 8, "titles_over": 0},
        {"limit": 2, "titles_over": 4},
    ]


@pytest.mark.parametrize(
    "rows", [[], [row(1, None), row(2, " ")]], ids=["empty", "blank"]
)
def test_no_title_gives_null_lengths_and_zero_counts(rows, tmp_path, capsys, fake):
    """Check a corpus with no title: six nulls, zero over each limit, no call."""
    corpus, tokenizer = write_files(tmp_path, rows)
    assert run(corpus, tokenizer, 10) == 0
    result = json.loads(capsys.readouterr().out)
    assert (result["titles"], result["without_title"]) == (0, len(rows))
    for key in ("min", "median", "p90", "p95", "p99", "max"):
        assert result[key] is None, key
    assert result["over_limit"] == [{"limit": 10, "titles_over": 0}]
    assert fake.calls == []


def test_the_tokenizer_is_asked_for_special_tokens(tmp_path, fake):
    """Check that the titles are passed as they stand, with the specials on."""
    corpus, tokenizer = write_files(tmp_path, [row(1, "alpha beta")])
    assert run(corpus, tokenizer, 5) == 0
    assert fake.calls == [(["alpha beta"], True)]


def test_titles_go_to_the_tokenizer_in_batches(tmp_path, capsys, fake, monkeypatch):
    """Check that a small batch size changes the calls and not the numbers."""
    monkeypatch.setattr(title_lengths, "BATCH", 2)
    rows = [row(n, title) for n, title in enumerate(WORDS, start=1)]
    corpus, tokenizer = write_files(tmp_path, rows)
    assert run(corpus, tokenizer, 4) == 0
    assert [len(batch) for batch, _ in fake.calls] == [2, 2, 1]
    result = json.loads(capsys.readouterr().out)
    assert (result["min"], result["median"], result["max"]) == (3, 5, 7)


# ------------------------------------------------------- nothing private shown


def test_nothing_from_a_title_or_an_id_is_printed(tmp_path, capsys, fake):
    """Check that the output has the listed keys and none of the made-up text."""
    corpus, tokenizer = write_files(tmp_path, synthetic_rows())
    assert run(corpus, tokenizer, 6) == 0
    captured = capsys.readouterr()
    assert set(json.loads(captured.out)) == KEYS
    for word in ("alpha", "beta", "gamma", "delta", "epsilon", "synthalpha"):
        assert word not in captured.out + captured.err, word


def test_no_file_is_written_and_the_corpus_is_not_changed(tmp_path, fake, monkeypatch):
    """Check the folder holds the same files, and the corpus the same bytes."""
    corpus, tokenizer = write_files(tmp_path, synthetic_rows())
    before_names = sorted(path.name for path in tmp_path.iterdir())
    before_bytes = corpus.read_bytes()
    monkeypatch.chdir(tmp_path)
    assert run(corpus, tokenizer, 6) == 0
    assert sorted(path.name for path in tmp_path.iterdir()) == before_names
    assert corpus.read_bytes() == before_bytes


def test_the_script_has_no_download_and_no_model_name():
    """Check the source for a download call or a name that fetches a model."""
    source = Path(title_lengths.__file__).read_text(encoding="utf-8")
    for word in ("from_pretrained", "urllib", "requests", "http", "socket"):
        assert word not in source, word
    assert "tokenizers" not in vars(title_lengths)
    assert "Tokenizer" not in vars(title_lengths)


# -------------------------------------------------------------------- refusals


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"\xff\xfe", "the corpus file is not UTF-8"),
        (b'{"title": "alpha"}\nnot json\n', "corpus line 2: not valid JSON"),
        (b'{"title": "alpha"}\n[1, 2]\n', "corpus line 2: not an object"),
        (
            b'{"title": "Budget \\ud83c hearing"}\n',
            "corpus line 1: the title holds half of a character pair",
        ),
    ],
    ids=["not-utf-8", "not-json", "not-object", "half-pair"],
)
def test_a_refused_corpus_prints_one_line_and_exits_2(
    content, message, tmp_path, capsys, fake
):
    """Check the message names the line number only, and nothing is printed."""
    corpus = tmp_path / "corpus_synthetic.jsonl"
    corpus.write_bytes(content)
    tokenizer = tmp_path / "tokenizer_synthetic.json"
    tokenizer.write_bytes(PLACEHOLDER)
    assert run(corpus, tokenizer, 5) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"title_lengths: {message}\n"


@pytest.mark.parametrize("missing", ["corpus", "tokenizer"])
def test_a_missing_file_names_its_role_and_the_error_type_only(
    missing, tmp_path, capsys, fake
):
    """Check the message holds no path, for each of the two files."""
    corpus, tokenizer = write_files(tmp_path, [row(1, "alpha")])
    (corpus if missing == "corpus" else tokenizer).unlink()
    assert run(corpus, tokenizer, 5) == 2
    captured = capsys.readouterr()
    role = f"{missing} file"
    assert captured.out == ""
    assert captured.err == f"title_lengths: cannot read the {role}: FileNotFoundError\n"


def test_a_missing_tokenizers_package_is_one_line_and_exit_2(
    tmp_path, capsys, monkeypatch
):
    """Check the stop when the package cannot be imported."""
    monkeypatch.setitem(sys.modules, "tokenizers", None)
    corpus, tokenizer = write_files(tmp_path, [row(1, "alpha")])
    assert run(corpus, tokenizer, 5) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "title_lengths: the tokenizers package is not installed\n"


def test_a_failed_encoding_names_the_error_type_and_not_its_text(
    tmp_path, capsys, monkeypatch
):
    """Check that the error's own text, which may hold a title, is not printed."""
    failing = FailingTokenizer()
    monkeypatch.setattr(title_lengths, "load_tokenizer", lambda data: failing)
    corpus, tokenizer = write_files(tmp_path, [row(1, "alpha beta")])
    assert run(corpus, tokenizer, 5) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "title_lengths: the tokenizer failed on a batch of titles: ValueError\n"
    )


@pytest.mark.parametrize(
    "args",
    [
        ["--corpus", "c", "--tokenizer", "t", "--limits", "0"],
        ["--corpus", "c", "--tokenizer", "t", "--limits", "x"],
        ["--corpus", "c", "--tokenizer", "t", "--limits", "-3"],
        ["--corpus", "c", "--tokenizer", "t", "--limits"],
        ["--corpus", "c", "--tokenizer", "t"],
        ["--corpus", "c", "--limits", "5"],
        ["--tokenizer", "t", "--limits", "5"],
    ],
    ids=[
        "zero",
        "not-a-number",
        "negative",
        "no-value",
        "no-limits",
        "no-tokenizer",
        "no-corpus",
    ],
)
def test_a_bad_or_missing_option_is_a_usage_error(args, capsys):
    """Check that no limit, tokenizer or corpus is built in: each is required."""
    with pytest.raises(SystemExit) as stop:
        title_lengths.main(args)
    assert stop.value.code == 2
    assert capsys.readouterr().out == ""


# ---------------------------------------------------- a real small tokenizer


def make_tokenizer_file(path, *, specials, truncate=None, pad=None):
    """Write a small word-level tokenizer file; skip the test without the package."""
    pytest.importorskip("tokenizers")
    from tokenizers import Tokenizer, models, pre_tokenizers, processors

    vocab = {"[UNK]": 0, "[CLS]": 1, "[SEP]": 2, "alpha": 3, "beta": 4}
    tokenizer = Tokenizer(models.WordLevel(vocab, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    if specials:
        tokenizer.post_processor = processors.TemplateProcessing(
            single="[CLS] $A [SEP]",
            special_tokens=[("[CLS]", 1), ("[SEP]", 2)],
        )
    if truncate is not None:
        tokenizer.enable_truncation(max_length=truncate)
    if pad is not None:
        tokenizer.enable_padding(length=pad)
    tokenizer.save(str(path))


def real_run(tmp_path, capsys, title, **kwargs):
    """Run on one title and a small real tokenizer; return (result, file path)."""
    corpus, tokenizer = write_files(tmp_path, [row(1, title)])
    make_tokenizer_file(tokenizer, **kwargs)
    assert run(corpus, tokenizer, 3) == 0
    return json.loads(capsys.readouterr().out), tokenizer


def test_special_tokens_in_the_file_are_counted(tmp_path, capsys):
    """Check a title of three words is five tokens with the two special ones."""
    result, tokenizer = real_run(tmp_path, capsys, "alpha beta alpha", specials=True)
    assert (result["min"], result["max"]) == (5, 5)
    expected = hashlib.sha256(tokenizer.read_bytes()).hexdigest()
    assert result["tokenizer_sha256"] == expected


def test_no_special_tokens_in_the_file_adds_none(tmp_path, capsys):
    """Check a title of three words is three tokens when the file adds none."""
    result, _ = real_run(tmp_path, capsys, "alpha beta alpha", specials=False)
    assert (result["min"], result["max"]) == (3, 3)


@pytest.mark.parametrize(
    ("specials", "expected"), [(True, 4), (False, 2)], ids=["specials", "none"]
)
def test_a_word_not_in_the_vocabulary_is_one_token(
    specials, expected, tmp_path, capsys
):
    """Check two unknown words are two tokens, plus the specials if any."""
    result, _ = real_run(tmp_path, capsys, "gamma delta", specials=specials)
    assert (result["min"], result["max"]) == (expected, expected)


def test_a_cut_set_in_the_file_is_not_applied(tmp_path, capsys):
    """Check ten words count as twelve tokens, though the file cuts to four."""
    tokenizers = pytest.importorskip("tokenizers")
    title = " ".join(["alpha"] * 10)
    result, tokenizer = real_run(tmp_path, capsys, title, specials=True, truncate=4)
    cut = tokenizers.Tokenizer.from_file(str(tokenizer)).encode(title)
    assert len(cut.ids) == 4
    assert (result["min"], result["max"]) == (12, 12)


def test_padding_set_in_the_file_is_not_applied(tmp_path, capsys):
    """Check two words count as four tokens, though the file pads to fifty."""
    tokenizers = pytest.importorskip("tokenizers")
    result, tokenizer = real_run(tmp_path, capsys, "alpha beta", specials=True, pad=50)
    padded = tokenizers.Tokenizer.from_file(str(tokenizer)).encode("alpha beta")
    assert len(padded.ids) == 50
    assert (result["min"], result["max"]) == (4, 4)


def test_a_file_that_is_not_a_tokenizer_names_the_error_type_only(tmp_path, capsys):
    """Check one line, no text from the file, exit 2."""
    pytest.importorskip("tokenizers")
    corpus, tokenizer = write_files(
        tmp_path, [row(1, "alpha")], tokenizer_bytes=b"synthetic not json"
    )
    assert run(corpus, tokenizer, 5) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("title_lengths: the tokenizer file is not usable: ")
    assert captured.err.count("\n") == 1
    assert "synthetic" not in captured.err
