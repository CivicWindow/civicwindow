"""Tests for the title rule of ml/corpus/build_corpus.py: cleaning and fallback.

The numbered cases are shared with the tests of the app's title cleaning. Every
title is made up. Special characters are written as escapes, because an editor can
change the characters themselves when it saves.
"""

from __future__ import annotations

import hashlib
import json

import pytest

from ml.corpus import build_corpus

# The 29 listed characters, written apart from the pattern that they check.
LISTED = (
    *range(0x0009, 0x000E),
    *range(0x001C, 0x0020),
    0x0020,
    0x0085,
    0x00A0,
    0x1680,
    *range(0x2000, 0x200B),
    0x2028,
    0x2029,
    0x202F,
    0x205F,
    0x3000,
)
# Case number: (MatterName, MatterTitle, the expected title; None is no title).
CASES = {
    1: ("Budget hearing", None, "Budget hearing"),
    2: ("  Budget hearing ", None, "Budget hearing"),
    3: ("Budget   hearing", None, "Budget hearing"),
    4: ("Budget\u000d\u000ahearing", None, "Budget hearing"),
    5: ("Budget\u0085hearing", None, "Budget hearing"),
    6: (
        "Budget\N{LINE SEPARATOR}\N{PARAGRAPH SEPARATOR}hearing",
        None,
        "Budget hearing",
    ),
    7: (
        "\u001fBudget\N{NO-BREAK SPACE}hearing\N{IDEOGRAPHIC SPACE}",
        None,
        "Budget hearing",
    ),
    8: ("Budget\u0009 \u000b\u000chearing", None, "Budget hearing"),
    9: (
        "Budget\N{ZERO WIDTH SPACE}hearing",
        None,
        "Budget\N{ZERO WIDTH SPACE}hearing",
    ),
    10: ("BUDGET - Hearing, No. 2", None, "BUDGET - Hearing, No. 2"),
    11: ("Park \U0001f333 plan", None, "Park \U0001f333 plan"),
    12: (" \u0085\N{NO-BREAK SPACE}", None, None),
    13: ("", None, None),
    15: (None, "Road\u000arepair", "Road repair"),
    16: ("\u0085", "Road repair", "Road repair"),
    17: (" Zoning ", "Road repair", "Zoning"),
    18: ("\u000a", " ", None),
}
# The cases whose title differs from the source text it was made from. Case 16 is
# not one: its MatterTitle was clean already.
CHANGED = (2, 3, 4, 5, 6, 7, 8, 15, 17)
# The cases with half of a character pair. Under the shared rule the app takes the
# next field, or no title; this build stops.
HALF_PAIR_CASES = {
    14: ("Budget \ud83c hearing", None),
    21: ("Budget \ud83c hearing", "Road repair"),
}


def make_copy(root, cases):
    """Write a one-client copy with a matter for each case; return (copy, sums)."""
    copy = root / "copy_synthetic"
    folder = copy / "synthalpha"
    folder.mkdir(parents=True)
    lines = []
    for number, (name, title) in sorted(cases.items()):
        row = dict.fromkeys(build_corpus.MATTER_FIELDS)
        row.update(MatterId=number, MatterName=name, MatterTitle=title)
        lines.append(json.dumps(row) + "\n")
    data = "".join(lines).encode("utf-8")
    (folder / "matters.jsonl").write_bytes(data)
    sums = copy / "SHA256SUMS.txt"
    digest = hashlib.sha256(data).hexdigest()
    sums.write_bytes(f"{digest}  synthalpha/matters.jsonl\n".encode())
    return copy, sums


def run_build(copy, sums, out):
    """Run one build and return its exit code."""
    args = ["build", "--copy", str(copy), "--sums", str(sums), "--out", str(out)]
    return build_corpus.main(args)


@pytest.mark.parametrize("number", sorted(CASES))
def test_a_title_is_cleaned_tested_and_then_falls_back(number):
    """Cases 1 to 13 and 15 to 18: check the title made from the two fields."""
    name, title, expected = CASES[number]
    row = {"MatterName": name, "MatterTitle": title}
    assert build_corpus.title_of(row) == expected


@pytest.mark.parametrize("number", sorted(HALF_PAIR_CASES))
def test_half_of_a_character_pair_stops_the_build(number, tmp_path, capsys):
    """Cases 14 and 21: check the stop, also when MatterTitle could be used."""
    copy, sums = make_copy(tmp_path, {number: HALF_PAIR_CASES[number]})
    out = tmp_path / "out"
    assert run_build(copy, sums, out) == 2
    line = "synthalpha/matters.jsonl line 1: the title holds half of a character pair"
    assert capsys.readouterr().err == f"build_corpus: {line}\n"
    assert not out.exists()


def test_each_listed_character_becomes_one_space():
    """Case 19: check each of the 29 characters between two letters."""
    assert len(set(LISTED)) == 29
    for code in LISTED:
        assert build_corpus.clean_title(f"A{chr(code)}B") == "A B", f"U+{code:04X}"


def test_no_other_character_is_changed():
    """Check that a text of every character not on the list stays as it is."""
    others = "".join(chr(c) for c in range(0x110000) if c not in LISTED)
    assert build_corpus.clean_title(others) == others


def test_cleaning_a_clean_title_changes_nothing():
    """Case 20: check that a second cleaning gives the same title."""
    for number, (_, _, expected) in CASES.items():
        if expected is not None:
            assert build_corpus.clean_title(expected) == expected, f"case {number}"


def test_the_build_writes_and_counts_the_cleaned_titles(tmp_path):
    """Check the corpus, the manifest and the counts for the cases in one build."""
    fields = {number: case[:2] for number, case in CASES.items()}
    copy, sums = make_copy(tmp_path, fields)
    out = tmp_path / "out"
    assert run_build(copy, sums, out) == 0
    lines = (out / "corpus.jsonl").read_text("utf-8").splitlines()
    rows = {row["MatterId"]: row for row in map(json.loads, lines)}
    assert {n: row["title"] for n, row in rows.items()} == {
        number: case[2] for number, case in CASES.items()
    }
    # The source fields keep the source's text; only the title is cleaned.
    assert {
        n: (row["MatterName"], row["MatterTitle"]) for n, row in rows.items()
    } == fields
    manifest = (out / "corpus_manifest.csv").read_text("utf-8").splitlines()
    digest = hashlib.sha256(b"Road repair").hexdigest()
    assert f"synthalpha-15,synthalpha,{digest}" in manifest
    assert json.loads((out / "corpus_counts.json").read_text("utf-8")) == {
        "per_client": {"synthalpha": 17},
        "null_title": 3,
        "titles_changed": len(CHANGED),
        "total": 17,
    }
