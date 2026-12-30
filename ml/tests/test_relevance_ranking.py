"""The metrics and the run, on synthetic fixtures. No model is loaded."""

import hashlib
import json
import os
import subprocess
import sys
import types
from array import array

import pytest

from ml.evaluation.relevance import judgments, rank, ranking

# Best first. The label at position K differs from the ones beside it.
ORDERED = ["relevant", "near_match", "irrelevant"] * 2
MIXED = ["relevant", "near_match", "irrelevant", "relevant", "irrelevant"]


def pair(number, interest="i", label="relevant"):
    """Return one synthetic judged pair."""
    return {
        "pair_id": f"p{number}",
        "interest_id": interest,
        "interest_text": "query",
        "municipality": "Exampleville",
        "source_id": f"S-{number}",
        "source_link": f"https://example.invalid/{number}",
        "record_text": f"text {number}",
        "label": label,
        "near_match_reason": "wrong_time" if label == "near_match" else None,
        "judge_id": "a",
        "prompt_sha256": "0" * 64,
    }


def relabel(pairs, labels, judge_id):
    """Return copies of the pairs with new labels, as another judge's file."""
    return [
        dict(
            p,
            label=label,
            judge_id=judge_id,
            near_match_reason="wrong_time" if label == "near_match" else None,
        )
        for p, label in zip(pairs, labels, strict=True)
    ]


def embed(text):
    """Return the same vector for every text, so every score ties."""
    return [1.0, 0.0]


# Fails on: K off by one in either direction.
def test_precision_counts_exactly_the_first_k():
    """Check P@3 and P@5 on a list with known hits."""
    no, yes = "irrelevant", "relevant"
    labels = [no, no, yes, no, yes, yes]
    assert ranking.precision_at_k(labels, 3, ranking.STRICT) == pytest.approx(1 / 3)
    assert ranking.precision_at_k(labels, 5, ranking.STRICT) == pytest.approx(2 / 5)


# Fails on: near_match counted in strict, or left out of lenient.
def test_near_match_counts_only_in_lenient():
    """Check that a near-match counts in lenient precision only."""
    assert ranking.precision_at_k(ORDERED, 3, ranking.STRICT) == pytest.approx(1 / 3)
    assert ranking.precision_at_k(ORDERED, 3, ranking.LENIENT) == pytest.approx(2 / 3)
    assert ranking.precision_at_k(ORDERED, 5, ranking.STRICT) == pytest.approx(2 / 5)
    assert ranking.precision_at_k(ORDERED, 5, ranking.LENIENT) == pytest.approx(4 / 5)


# Fails on: dividing by what there is, or padding a short list.
def test_fewer_than_k_records_is_an_error():
    """Check that fewer than K judged records is an error."""
    with pytest.raises(ValueError, match="at least 5"):
        ranking.precision_at_k(ORDERED[:4], 5, ranking.STRICT)


# Fails on: ascending order.
def test_the_highest_score_is_first():
    """Check that the best score ranks first."""
    pairs = [pair(1), pair(2), pair(3)]
    scores = {"p1": 0.1, "p2": 0.9, "p3": 0.5}
    ranked = ranking.rank_pairs(pairs, scores, seed=1)
    assert [p["pair_id"] for p in ranked] == ["p2", "p3", "p1"]


# Fails on: ties kept in input order, broken by label, or not by the seed.
def test_ties_are_broken_by_the_seed_alone():
    """Check that equal scores are ordered by the seed alone."""
    pairs = [pair(n) for n in range(8)]
    scores = {p["pair_id"]: 0.5 for p in pairs}

    def order(items, seed):
        """Return the pair ids in ranked order."""
        return [p["pair_id"] for p in ranking.rank_pairs(items, scores, seed)]

    first = order(pairs, 1)
    assert order(list(reversed(pairs)), 1) == first
    relabelled = [dict(p, label="irrelevant") for p in pairs]
    assert order(relabelled, 1) == first
    assert any(order(pairs, seed) != first for seed in range(2, 8))


# Fails on: a dot product used as the cosine.
def test_cosine_ignores_length():
    """Check that the cosine does not depend on vector length."""
    assert ranking.cosine([10.0, 0.0], [1.0, 1.0]) == pytest.approx(
        ranking.cosine([1.0, 0.0], [1.0, 1.0])
    )
    with pytest.raises(ValueError):
        ranking.cosine([0.0, 0.0], [1.0, 1.0])


# Fails on: the owner's change ignored, or a second judge's label applied.
def test_the_owner_review_replaces_a_label_and_the_second_judge_does_not():
    """Check that the owner's label is used and the second judge's is not."""
    primary = [pair(n, label="relevant") for n in range(5)]
    review = [dict(primary[0], label="irrelevant", judge_id="owner")]
    second = relabel(primary, ["irrelevant"] * 5, "b")
    report = rank.run(primary, review, second, embed, seed=1)
    assert report["mean"]["strict"]["p@5"] == pytest.approx(4 / 5)
    assert report["reviewed_pairs"] == 1
    assert report["agreement"]["percent_agreement"] == 0.0


# Fails on: any second-judge label reaching the labels or the precision.
def test_every_second_label_changed_leaves_labels_and_precision_byte_equal():
    """Check that changing every second label changes no label and no precision."""
    primary = [pair(n, label=v) for n, v in enumerate(MIXED)]
    agrees = relabel(primary, MIXED, "b")
    flipped = ["irrelevant", "relevant", "relevant", "irrelevant", "relevant"]
    differs = relabel(primary, flipped, "b")
    assert all(a["label"] != b["label"] for a, b in zip(agrees, differs, strict=True))
    before = rank.run(primary, [], agrees, embed, seed=1)
    after = rank.run(primary, [], differs, embed, seed=1)
    for key in ("mean", "per_interest"):
        dumped = [json.dumps(r[key], sort_keys=True) for r in (before, after)]
        assert dumped[0] == dumped[1]
    labels = {p["pair_id"]: p["label"] for p in primary}
    assert ranking.final_labels(primary, []) == labels
    assert before["agreement"] != after["agreement"]


# Fails on: only one interest reported, or interests ranked together.
def test_the_mean_is_over_interests():
    """Check that the mean is taken over interests ranked apart."""
    primary = [pair(n, "i1", "relevant") for n in range(5)]
    primary += [pair(n, "i2", "irrelevant") for n in range(5, 10)]
    labels = ranking.final_labels(primary, [])
    scores = {p["pair_id"]: 0.0 for p in primary}
    report = ranking.evaluate(primary, labels, scores, seed=1)
    assert report["mean"]["strict"] == {"p@3": 0.5, "p@5": 0.5}
    assert report["headline"] == "strict"


# Fails on: percent agreement reported as kappa, or chance agreement left out.
def test_kappa_on_a_known_table():
    """Check agreement 3/4 and kappa 0.5 on a hand-computed table, with n."""
    labels = ["relevant"] * 2 + ["irrelevant"] * 2
    primary = [pair(n, label=v) for n, v in enumerate(labels)]
    second = relabel(primary, ["relevant"] + ["irrelevant"] * 3, "b")
    result = ranking.agreement(primary, second)
    assert result["overlap_pairs"] == 4
    assert round(result["percent_agreement"], 4) == 0.75
    assert round(result["cohen_kappa"], 4) == 0.5


# Fails on: a division by zero, or a figure printed without its count.
def test_kappa_is_undefined_when_both_judges_use_one_label():
    """Check that one shared label gives kappa None, printed as undefined with n."""
    primary = [pair(n) for n in range(3)]
    result = ranking.agreement(primary, relabel(primary, ["relevant"] * 3, "b"))
    assert result["cohen_kappa"] is None
    assert result["percent_agreement"] == 1.0
    assert rank.figure(result["cohen_kappa"], 3) == "undefined (n=3)"
    assert rank.figure(result["percent_agreement"], 3) == "1.0000 (n=3)"


# Fails on: all-disagree mistaken for no data, or n = 0 taken as agreement.
def test_all_pairs_disagreeing_and_no_overlap():
    """Check the all-disagree case, and that an empty overlap is refused."""
    primary = [pair(n) for n in range(4)]
    result = ranking.agreement(primary, relabel(primary, ["irrelevant"] * 4, "b"))
    assert result["percent_agreement"] == 0.0
    assert result["cohen_kappa"] == 0.0
    with pytest.raises(ValueError, match="no overlap"):
        ranking.agreement(primary, [])


# Fails on: a normal interval in place of Wilson, or a bound outside 0 to 1.
@pytest.mark.parametrize(
    ("errors", "n", "low", "high"),
    [(0, 10, 0.0, 0.2775), (10, 10, 0.7225, 1.0), (2, 10, 0.0567, 0.5098)],
)
def test_wilson_interval_on_hand_values(errors, n, low, high):
    """Check the 95% Wilson interval at e=0, e=n and a middle case."""
    result = ranking.wilson_interval(errors, n)
    assert result == pytest.approx((low, high), abs=1e-4)


# Fails on: no reviewed pair, or more errors than pairs, given an interval.
@pytest.mark.parametrize(("errors", "n"), [(0, 0), (3, 2), (-1, 2)])
def test_wilson_interval_refuses_impossible_counts(errors, n):
    """Check that n = 0 and counts outside 0 to n are refused."""
    with pytest.raises(ValueError, match="no Wilson interval"):
        ranking.wilson_interval(errors, n)


# Fails on: the owner's error rate taken from the second judge, or no e and n.
def test_the_owner_review_has_its_own_interval_with_e_and_n():
    """Check that the owner's review is scored against the primary, with e and n."""
    primary = [pair(n) for n in range(5)]
    review = [dict(primary[0], label="irrelevant", judge_id="owner")]
    review.append(dict(primary[1], judge_id="owner"))
    second = relabel(primary, ["irrelevant"] * 5, "b")
    report = rank.run(primary, review, second, embed, seed=1)
    owner = report["owner_review"]
    assert (owner["errors"], owner["reviewed"]) == (1, 2)
    assert owner["wilson_95"] == pytest.approx(ranking.wilson_interval(1, 2))
    printed = "\n".join(rank.summary_lines(report))
    assert "owner review: 1 errors in 2, 95% Wilson" in printed


# Fails on: a batch that the command works out from the first judge's labels.
def test_the_labels_do_not_steer_the_batch_that_is_checked():
    """Check that a review of the plain seeded draw fits whatever the labels are."""
    many = [pair(n) for n in range(40)]
    drawn = judgments.draw_ids(many, 10, 3)
    rare = [p["pair_id"] for p in many if p["pair_id"] not in drawn][:6]
    labels = ["irrelevant" if p["pair_id"] in rare else "relevant" for p in many]
    primary, second = relabel(many, labels, "a"), relabel(many, labels, "b")
    shown = [p for p in primary if p["pair_id"] in drawn]
    review = [dict(p, judge_id="owner") for p in shown]
    report = rank.run(primary, review, second, embed, seed=1, batch=(10, 3))
    assert report["owner_review"]["reviewed"] == 10


# Fails on: no counts by the first judge's label, or counts by the owner's label.
def test_the_owner_review_counts_by_the_first_judges_label():
    """Check the counts of each label in the report and on the printed line."""
    primary = [pair(n, label=v) for n, v in enumerate(MIXED)]
    owner = ["relevant", "irrelevant", "irrelevant", "relevant", "irrelevant"]
    review = relabel(primary, owner, "owner")
    report = rank.run(primary, review, relabel(primary, MIXED, "b"), embed, seed=1)
    assert report["owner_review"]["by_label"] == {
        "relevant": {"reviewed": 2, "errors": 0},
        "near_match": {"reviewed": 1, "errors": 1},
        "irrelevant": {"reviewed": 2, "errors": 0},
    }
    line = "relevant 0 of 2, near_match 1 of 1, irrelevant 0 of 2"
    assert line in "\n".join(rank.summary_lines(report))


# Ten pairs, all relevant for the first judge, and the owner's random batch of four.
TEN = [pair(n) for n in range(10)]
DRAWN = judgments.draw_ids(TEN, 4, 3)
OTHERS = [p["pair_id"] for p in TEN if p["pair_id"] not in DRAWN]


def owners(ids):
    """Return the owner's file for the pairs of TEN that ``ids`` names."""
    shown = [p for p in TEN if p["pair_id"] in ids]
    return relabel(shown, ["relevant"] * len(shown), "owner")


def differing(*ids):
    """Return a second judge's file that calls the pairs in ``ids`` irrelevant."""
    labels = ["irrelevant" if p["pair_id"] in ids else "relevant" for p in TEN]
    return relabel(TEN, labels, "b")


# Fails on: a pair that the judges differ on asked of the owner, or counted apart.
def test_a_pair_the_judges_differ_on_adds_nothing_to_the_review():
    """Check a review of the batch alone, with two differing pairs outside it."""
    second = differing(*OTHERS[:2])
    report = rank.run(TEN, owners(DRAWN), second, embed, seed=1, batch=(4, 3))
    assert report["owner_review"]["reviewed"] == 4
    assert len(report["flags"]) == 2
    assert "owner_disagreements" not in report
    assert "disagreements reviewed" not in "\n".join(rank.summary_lines(report))


# Fails on: a review that lacks a pair of the batch, or has another one.
@pytest.mark.parametrize(
    ("ids", "message"),
    [
        (DRAWN[1:], "lacks 1 pairs of the batch and has 0 others"),
        ([*DRAWN, OTHERS[0]], "lacks 0 pairs of the batch and has 1 others"),
    ],
    ids=["one-too-few", "one-too-many"],
)
def test_the_review_must_hold_the_batch_and_nothing_else(ids, message):
    """Check a pair too few and a pair too many."""
    with pytest.raises(ValueError, match=message):
        rank.run(TEN, owners(ids), [], embed, seed=1, batch=(4, 3))


# Fails on: a second judge's file that changes a label, a rank or the owner's figures.
def test_a_second_file_adds_the_agreement_figures_and_nothing_else():
    """Check one run with and without a second judge who differs on every pair."""
    second = differing(*[p["pair_id"] for p in TEN])
    alone = rank.run(TEN, owners(DRAWN), [], embed, seed=1, batch=(4, 3))
    both = rank.run(TEN, owners(DRAWN), second, embed, seed=1, batch=(4, 3))
    assert both["agreement"]["percent_agreement"] == 0.0
    assert len(both["flags"]) == 10
    assert both["judges"] == {**alone["judges"], "second": ["b"]}
    added = ("agreement", "flags", "judges")
    assert {k: v for k, v in both.items() if k not in added} == {
        k: v for k, v in alone.items() if k not in added
    }


# Fails on: a flag missed, flags in the second file's order, or a label changed.
def test_the_flags_list_each_disagreement_in_primary_order():
    """Check the flags: each differing pair, primary order, both labels, no change."""
    primary = [pair(n, label=v) for n, v in enumerate(MIXED)]
    kept = json.dumps(primary, sort_keys=True)
    second = list(reversed(relabel(primary, ["relevant"] * 5, "b")))
    flags = ranking.disagreement_flags(primary, second)
    assert flags == [
        {"pair_id": "p1", "primary": "near_match", "second": "relevant"},
        {"pair_id": "p2", "primary": "irrelevant", "second": "relevant"},
        {"pair_id": "p4", "primary": "irrelevant", "second": "relevant"},
    ]
    result = ranking.agreement(primary, second)
    agreed = round(result["percent_agreement"] * result["overlap_pairs"])
    assert len(flags) == result["overlap_pairs"] - agreed
    assert json.dumps(primary, sort_keys=True) == kept


# Fails on: a branch on the judge's name, so another judge is treated otherwise.
@pytest.mark.parametrize("judge_id", ["synthetic-judge-s", "synthetic-judge-c"])
def test_another_judge_gets_the_same_checks_and_results(judge_id):
    """Check that the checks, figures and flags are the same for any judge_id."""
    primary = [pair(n, label=v) for n, v in enumerate(MIXED)]
    second = relabel(primary, ["relevant"] * 5, judge_id)
    base = relabel(primary, ["relevant"] * 5, "b")
    report = rank.run(primary, [], second, embed, seed=1)
    expected = rank.run(primary, [], base, embed, seed=1)
    for key in ("mean", "per_interest", "agreement", "flags"):
        assert report[key] == expected[key]
    outside = [dict(second[0], pair_id="p999")]
    with pytest.raises(ValueError, match="p999: not in the primary file"):
        rank.run(primary, [], outside, embed, seed=1)


# Fails on: a run that needs a second judge, or that makes up figures without one.
def test_a_run_without_a_second_judge_has_no_agreement_figures():
    """Check the report and the printed lines of a run with no second file."""
    primary = [pair(n) for n in range(5)]
    report = rank.run(primary, [], [], embed, seed=1)
    assert report["agreement"] is None
    assert report["flags"] is None
    assert report["judges"] == {"primary": ["a"]}
    printed = "\n".join(rank.summary_lines(report))
    assert "headline: strict p@3=" in printed
    assert not any(word in printed for word in ("agreement", "kappa", "flags"))


# Fails on: the judges of each file not recorded in the report.
def test_the_report_names_each_judge():
    """Check that the report records each file's judge_id."""
    primary = [pair(n) for n in range(5)]
    second = relabel(primary, ["relevant"] * 5, "synthetic-judge-s")
    report = rank.run(primary, [], second, embed, seed=1)
    assert report["judges"] == {"primary": ["a"], "second": ["synthetic-judge-s"]}


# Fails on: a run that does not say that the interests are provisional.
def test_the_run_says_that_the_interests_are_provisional():
    """Check that the report and the printed lines both say provisional."""
    primary = [pair(n) for n in range(5)]
    second = relabel(primary, ["relevant"] * 5, "b")
    report = rank.run(primary, [], second, embed, seed=1)
    assert report["interest_format"] == "provisional"
    assert "interest format: provisional" in rank.summary_lines(report)


def words_plus_prompt(text):
    """Count tokens as a stand-in tokenizer: 3 for the prompt, then one per word."""
    return 3 + len(text.split())


# Fails on: the prompt left out of the count, or a text exactly at the limit refused.
def test_length_check_counts_the_prompt_and_allows_the_limit():
    """Check the limit is inclusive and the longest count has the prompt in it."""
    texts = ["one", "w " * 7]  # 3 + 7 = 10, at the limit
    result = ranking.length_check(texts, words_plus_prompt, 3, 10)
    assert result == {"max_tokens": 10, "prompt_tokens": 3, "longest_tokens": 10}


# Fails on: a text over the limit let through, or shown in the message.
def test_length_check_refuses_a_long_text_by_counts_only():
    """Check the message gives the counts, the limit and the longest, and no text."""
    texts = ["one", "w " * 8, "madeupword " * 9]
    with pytest.raises(ValueError, match="2 of 3 texts are longer than 10") as refused:
        ranking.length_check(texts, words_plus_prompt, 3, 10)
    assert str(refused.value).endswith("the longest has 12")
    assert "madeupword" not in str(refused.value)


# Fails on: a prompt that fills the whole limit passing the check.
def test_a_prompt_that_fills_the_limit_is_an_error():
    """Check that a prompt filling the limit is an error."""
    with pytest.raises(ValueError, match="prompt alone"):
        ranking.length_check(["text"], words_plus_prompt, 10, 10)


# Fails on: the check not reaching the report.
def test_the_run_puts_the_length_check_in_the_report():
    """Check that the run writes the three numbers into the report."""
    primary = [pair(n) for n in range(5)]
    second = relabel(primary, ["relevant"] * 5, "b")
    fit = (words_plus_prompt, 3, 5)  # "query" is 4 tokens and "text N" is 5
    report = rank.run(primary, [], second, embed, seed=1, fit=fit)
    expected = {"max_tokens": 5, "prompt_tokens": 3, "longest_tokens": 5}
    assert report["length_check"] == expected


# Fails on: one side of a pair not measured, or a text embedded before the check.
@pytest.mark.parametrize("side", ["interest_text", "record_text"])
def test_the_run_refuses_a_long_text_before_it_embeds_any(side):
    """Check that a long text on either side stops the run with nothing embedded."""
    primary = [pair(n) for n in range(5)]
    primary[4][side] = "w " * 8
    second = relabel(primary, ["relevant"] * 5, "b")
    embedded = []
    fit = (words_plus_prompt, 3, 10)
    with pytest.raises(ValueError, match="1 of . texts are longer than 10 tokens"):
        rank.run(primary, [], second, embedded.append, seed=1, fit=fit)
    assert embedded == []


# Fails on: a run with no length limit breaking, or inventing a check.
def test_a_run_without_a_limit_has_no_length_check():
    """Check that a run with no limit has no length check."""
    primary = [pair(n) for n in range(5)]
    second = relabel(primary, ["relevant"] * 5, "synthetic-judge-s")
    report = rank.run(primary, [], second, embed, seed=1)
    assert report["length_check"] is None


def write_lines(path, pairs):
    """Write the pairs to a JSONL file."""
    path.write_text("".join(json.dumps(p) + "\n" for p in pairs), encoding="utf-8")


def command(tmp_path, monkeypatch, fit, second_pairs="default"):
    """Run ``rank.main`` on small files, with a fake model in place of the real one.

    Returns the argument list, the output path and a list that records each model load.
    """
    primary = [pair(n) for n in range(5)]
    write_lines(tmp_path / "primary.jsonl", primary)
    if second_pairs == "default":
        second = relabel(primary, ["relevant"] * 5, "synthetic-judge-s")
        write_lines(tmp_path / "second.jsonl", second)
    else:
        (tmp_path / "second.jsonl").write_text(second_pairs, encoding="utf-8")
    loads = []

    def fake_load_baseline(seed):
        """Record the load and return a fake model."""
        loads.append(seed)
        model = {"name": "fake", "sha256": "0" * 64, "prompt_name": None}
        return embed, model, fit

    monkeypatch.setattr(rank, "load_baseline", fake_load_baseline)
    out = tmp_path / "report.json"
    argv = [
        "--judgments", str(tmp_path / "primary.jsonl"),
        "--second", str(tmp_path / "second.jsonl"),
        "--seed", "1",
        "--out", str(out),
    ]  # fmt: skip
    return argv, out, loads


# Fails on: a report written although a text is over the limit.
def test_main_refuses_a_text_over_the_limit(tmp_path, monkeypatch, capsys):
    """Check that main exits 1 with no report and gives the limit and the longest."""
    argv, out, _ = command(tmp_path, monkeypatch, (words_plus_prompt, 3, 4))
    assert rank.main(argv) == 1
    assert not out.exists()
    message = capsys.readouterr().err
    assert "longer than 4 tokens" in message
    assert "the longest has 5" in message


# Fails on: the refusal firing when every text fits.
def test_main_accepts_texts_within_the_limit(tmp_path, monkeypatch):
    """Check that main exits 0 when every text fits."""
    argv, out, _ = command(tmp_path, monkeypatch, (words_plus_prompt, 3, 100))
    assert rank.main(argv) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["length_check"]["longest_tokens"] == 5
    assert report["model"]["name"] == "fake"


# Fails on: a run that needs a length limit.
def test_main_without_a_length_limit_writes_the_report(tmp_path, monkeypatch):
    """Check that main writes the report when there is no length limit."""
    argv, out, _ = command(tmp_path, monkeypatch, None)
    assert rank.main(argv) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["length_check"] is None


# Fails on: the plan fixed in code, unprinted, or no headline.
def test_main_reads_and_prints_the_proposed_run_parameters(
    tmp_path, monkeypatch, capsys
):
    """Check the PROPOSED parameters are read, written and printed, headline first."""
    argv, out, _ = command(tmp_path, monkeypatch, None)
    assert rank.main([*argv, "--interests", "14"]) == 0
    plan = json.loads(out.read_text(encoding="utf-8"))["run_parameters"]
    assert plan == {
        "status": "PROPOSED",
        "interests": 14,
        "pairs_per_interest": 12,
        "min_pairs": 150,
        "min_near_match": 30,
    }
    printed = capsys.readouterr().out.splitlines()
    assert printed[0].startswith("headline: strict p@3=")
    assert any(line.startswith("run parameters (PROPOSED): ") for line in printed)
    assert "agreement: 1.0000 (n=5)" in printed
    assert "kappa: undefined (n=5)" in printed
    assert "owner review: none" in printed


# Fails on: a command that needs --second.
def test_main_without_a_second_file_writes_the_report(tmp_path, monkeypatch, capsys):
    """Check the command with the first judge's file alone."""
    argv, out, _ = command(tmp_path, monkeypatch, None)
    start = argv.index("--second")
    del argv[start : start + 2]
    assert rank.main(argv) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["agreement"] is None
    assert list(report["input_sha256"]) == ["judgments"]
    assert "agreement" not in capsys.readouterr().out


# Fails on: a review whose random batch is not named, so that every pair would count.
def test_main_needs_the_batch_with_a_review(tmp_path, monkeypatch, capsys):
    """Check that --review alone stops the command before the model loads."""
    argv, out, loads = command(tmp_path, monkeypatch, None)
    with pytest.raises(SystemExit) as stopped:
        rank.main([*argv, "--review", str(tmp_path / "owner.jsonl")])
    assert stopped.value.code == 2
    assert loads == []
    assert not out.exists()
    assert "--batch-size and --batch-seed go together" in capsys.readouterr().err


# Fails on: the batch not handed to the run, or left out of the report.
def test_main_writes_the_batch_into_the_report(tmp_path, monkeypatch):
    """Check a review of all five pairs."""
    argv, out, _ = command(tmp_path, monkeypatch, None)
    owner = relabel([pair(n) for n in range(5)], ["relevant"] * 5, "owner")
    write_lines(tmp_path / "owner.jsonl", owner)
    argv += ["--review", str(tmp_path / "owner.jsonl")]
    assert rank.main([*argv, "--batch-size", "5", "--batch-seed", "3"]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["owner_batch"] == {"size": 5, "seed": 3}
    assert report["owner_review"]["reviewed"] == 5


# Fails on: a report written, or the model loaded, although the second judge left out
# a pair.
def test_main_refuses_a_partial_second_file(tmp_path, monkeypatch, capsys):
    """Check that a partial second file exits 1 before any model load."""
    line = json.dumps(dict(pair(0), judge_id="synthetic-judge-s")) + "\n"
    argv, out, loads = command(tmp_path, monkeypatch, None, second_pairs=line)
    assert rank.main(argv) == 1
    assert loads == []
    assert not out.exists()
    assert "4 of 5 pairs are not in the second file" in capsys.readouterr().err


# Fails on: an empty path, as from an unset variable, taken as no second judge.
def test_main_refuses_an_empty_second_path(tmp_path, monkeypatch, capsys):
    """Check that an empty --second stops the command before the model loads."""
    argv, out, loads = command(tmp_path, monkeypatch, None)
    argv[argv.index("--second") + 1] = ""
    with pytest.raises(SystemExit) as stopped:
        rank.main(argv)
    assert stopped.value.code == 2
    assert loads == []
    assert not out.exists()
    assert "--second: the path is empty" in capsys.readouterr().err


# Fails on: an empty path, as from an unset variable, taken as no review.
def test_main_refuses_an_empty_review_path(tmp_path, monkeypatch, capsys):
    """Check that an empty --review stops the command before the model loads."""
    argv, out, loads = command(tmp_path, monkeypatch, None)
    argv += ["--review", "", "--batch-size", "5", "--batch-seed", "3"]
    with pytest.raises(SystemExit) as stopped:
        rank.main(argv)
    assert stopped.value.code == 2
    assert loads == []
    assert not out.exists()
    assert "--review: the path is empty" in capsys.readouterr().err


# Fails on: the model loaded before an empty second file is found.
@pytest.mark.parametrize("content", ["", "\n"])
def test_an_empty_second_file_is_refused_before_the_model_loads(
    tmp_path, monkeypatch, capsys, content
):
    """Check that an empty second file exits 1 before any model load."""
    argv, out, loads = command(
        tmp_path, monkeypatch, (words_plus_prompt, 3, 100), second_pairs=content
    )
    assert rank.main(argv) == 1
    assert loads == []
    assert not out.exists()
    assert "second.jsonl" in capsys.readouterr().err


# Fails on: a module-level import of ml.conversion.convert_models in rank.py.
def test_importing_rank_does_not_import_the_model_code():
    """Check in a fresh interpreter that importing rank leaves convert_models out."""
    code = (
        "import sys; import ml.evaluation.relevance.rank; "
        "print('ml.conversion.convert_models' in sys.modules)"
    )
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in sys.path if p))
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    assert result.stdout.strip() == "False"


class StandInEncoder:
    """The encoder of ml/conversion's load_gemma, cut down to the names it has."""

    def __init__(self):
        """Set the four values; the tokenizer counts words."""
        self.tokenizer = lambda text: {"input_ids": text.split()}
        self.model = None
        self.prompts = {"query": "made up "}
        self.default_prompt_name = "query"

    def encode(self, sentence):
        """Return one fixed vector as an array, which has a tolist()."""
        return array("f", [1.0, 0.0])


def stand_in_model(folder, monkeypatch):
    """Write a small model file and put stand-ins for torch and ml.conversion."""
    (folder / "model.safetensors").write_bytes(b"weights")
    torch = types.ModuleType("torch")
    for name in ("manual_seed", "set_num_threads", "use_deterministic_algorithms"):
        setattr(torch, name, lambda value: None)
    package = types.ModuleType("ml.conversion")
    package.convert_models = types.SimpleNamespace(
        GEMMA="stand-in",
        source_folder=lambda name: folder,
        load_gemma=StandInEncoder,
    )
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "ml.conversion", package)
    # load_baseline sets these three; monkeypatch puts the old values back.
    for name in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_HUB_DISABLE_TELEMETRY"):
        monkeypatch.setenv(name, "1")


# Fails on: a name that load_gemma's encoder does not have, such as max_seq_length.
def test_load_baseline_uses_only_the_names_that_the_loader_has(tmp_path, monkeypatch):
    """Check the real load_baseline: the limit, the prompt, the hash and a vector."""
    stand_in_model(tmp_path, monkeypatch)
    vector, model, (count, prompt_tokens, limit) = rank.load_baseline(1)
    assert (prompt_tokens, limit) == (2, 8192)
    assert count("three more words") == 5
    assert vector("a text") == [1.0, 0.0]
    digest = hashlib.sha256(b"weights").hexdigest()
    assert model == {"name": "stand-in", "sha256": digest, "prompt_name": "query"}
