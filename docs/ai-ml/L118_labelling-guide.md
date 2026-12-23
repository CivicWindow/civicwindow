# L118: labelling guide for matcher relevance

**Status:** Draft. The interest fields are provisional until the interest-profile contract (L229) exists. The 15 made-up interests and these fields are in `ml/evaluation/relevance/interests.py` and in no other file. No real record or real interest has been used. The ranking command (`rank.py`) waits on `ml/conversion` (L110's `load_gemma`) being merged; the judgment checks and the metrics do not. The tests ran on made-up rows only. No baseline has been run yet.

## What is judged

One pair: an interest description and one record. Give one label.

| Label | Meaning | Synthetic example, interest "Bus service changes in the Northfield district" |
|---|---|---|
| `relevant` | A person with this interest would want this record. Same topic, and place, time and body all fit. | A notice of timetable changes for Northfield buses |
| `near_match` | Same topic, but the place, time or body is wrong. State which. | A bus route vote in another town (`wrong_place`) |
| `irrelevant` | Another topic. | Library opening hours |

Near-match reasons:

- `wrong_place`: another municipality or district;
- `wrong_time`: an old or superseded matter;
- `wrong_body`: another institution than the one the interest is about, such as a school board instead of the council.

If more than one is wrong, give the first in that order. A part the interest does not name cannot be wrong. If unsure between `relevant` and `near_match`, choose `near_match`.

## Blind judging

The judge sees only the interest description, the municipality and the record text. Never a score, a rank, how the pair was pooled, or another judge's label. Pairs are shown in a seeded random order. The checker refuses extra fields such as `score`.

## Who judges

Per the PM's ruling for L118 (`handoff\pm_rulings\PM_RULINGS_AI_L118_judges.md`), following the L117 route (G-T4). **Labels come from the primary judge and the owner's review only; no other judge is a label source.**

1. **Primary:** an AI model judges every pair.
2. **Second judge, required on the baseline:** the model named in the PM ruling above, in the same batch with the same frozen prompt, labels every pair, blind, and flags disagreements with the primary. **Blind, then compare:** the second judge never sees the primary's label; the ranking command compares the two blind labels pair by pair and lists every pair where they differ (`flags` in the report), and percent agreement and Cohen's kappa come from that same comparison, each with its count of pairs. Both files carry the same `prompt_sha256`; the checker refuses a second file on another prompt, with a pair outside the primary file, or with a pair of that file left out. The ranking command refuses a run without the second judge's file and writes the agreement and each file's `judge_id` values into its report.
3. **Owner review:** the owner reviews a randomized batch. Where the owner's label differs, the owner's label counts. The report gives the primary judge's error rate against the owner (errors in reviewed pairs) with its own 95% Wilson interval, apart from the judge-to-judge figures.

The second judge never changes a label. This draft has no optimized-track path; on that track another model may only flag disagreements, behind the licence gate (`PM_RULINGS_PM-BRIEF-001.md:17`), never on the baseline and never as a label source (`PM_RULINGS_OVERNIGHT_AI.md:13`). Record a neutral mark for each judge in `judge_id`, and keep the prompt used with the data. The team's own records name the model behind each mark.

**The shares:** the second judge labels every pair. The size of the owner's batch isn't decided, and no batch has been drawn. `rank.py --review-share` only records the share in the report (default 0.2, marked PROPOSED); it draws nothing. That proposal is below the rule in force, which asks for at least 150 items, or the whole set if it is smaller. No agreement threshold is set, and nothing passes or fails on agreement or kappa. Disagreements are listed for the owner.

**Privacy:** interest descriptions are written for this set; none comes from a person. Only such descriptions, and records whose source terms allow it, are given to a judge.

## Pairing plan

At least 150 pairs and at least 30 near-matches (L118). **Proposal for T-022, not decided:** 15 interests with 12 records each (180 pairs); `rank.py --interests`, `--pairs-per-interest`, `--min-pairs` and `--min-near-match` carry these as PROPOSED run parameters:

| Per interest | How found |
|---|---|
| 5 | the baseline model's top results over the record pool |
| 4 | searched for on purpose as near-matches: same topic, other place, time or body |
| 3 | seeded random records |

Labels come only from judging, never from how a pair was found. If fewer than 30 near-matches result, add near-match candidates and judge again.

`make_pairs` follows this plan. The model's top results and the near-match candidates come from two lists, with one JSON object per line that holds `interest_id` and `source_id`, best first. The random records are drawn by the seed. A record is used once for each interest. The `pair_id` comes from a hash and the pairs stand in its order, so neither tells how a pair was found. The pairs file holds record titles and is never committed.

## Files and commands

One JSON object per line; one judge per file (primary, second, owner review). Fields: `pair_id`, `interest_id`, `interest_text`, `municipality`, `source_id`, `source_link`, `record_text`, `label`, `near_match_reason` (null unless `near_match`), `judge_id`, `prompt_sha256` (the sha256 of the frozen judging prompt, 64 lowercase hex digits, one value per file). Any other field, such as a score or another judge's label, is refused. A text field holding a lone surrogate (U+D800 to U+DFFF, written as a `\u` escape) is refused as `text_not_scalar`. An `interest_text` or `record_text` with a space at either end, two spaces together, or any whitespace other than single spaces is refused.

```
python -m ml.evaluation.relevance.make_pairs --corpus corpus.jsonl --top top.jsonl --near near.jsonl --seed 31 --out pairs.jsonl
python -m ml.evaluation.relevance.judgments primary.jsonl --second second.jsonl --min-pairs 150 --min-near-match 30
python -m ml.evaluation.relevance.judgments primary.jsonl --sample-share 0.2 --seed 11
python -m ml.evaluation.relevance.rank --judgments primary.jsonl --second second.jsonl --review owner.jsonl --seed 1 --out report.json
```

Add `--allow-truncated` only after reading the length list described below.

## The judging sheet

`make` writes what a judge sees: `pair_id`, `interest_text`, `municipality` and `record_text`, one JSON object per line, in a seeded order. `join` puts the judge's answers back on the pairs and writes the judgment file.

```
python -m ml.evaluation.relevance.sheet make --pairs pairs.jsonl --seed 21 --out sheet.jsonl
python -m ml.evaluation.relevance.sheet join --pairs pairs.jsonl --answers answers.jsonl --judge-id NAME --prompt prompt.txt --out primary.jsonl
```

- An answer holds `pair_id`, `label` and `near_match_reason` (null unless `near_match`), and nothing else.
- For the owner's batch, give both commands `--ids` with the same file, one `pair_id` per line, as `--sample-share` prints them.
- `join` refuses a missing, unknown or repeated `pair_id`. It writes the sha256 of the prompt file to `prompt_sha256`.
- Neither command overwrites a file.
- The judge sees the `pair_id`, so it must not tell how a pair was found. Don't number the pairs in the order of the pairing plan.

## What the figures mean

- Each interest ranks only the records judged for it, not the whole pool.
- **Strict P@3** (`relevant` only) is the headline; strict P@5 and **lenient** P@3 and P@5 (which also count `near_match`) are reported beside it.
- **Prompt length:** the embedding model's default prompt is put on both the interest and the record, and the model cuts any text longer than its limit. The ranking command counts each text's tokens with the prompt on it and refuses the run if any is over the limit; with `--allow-truncated` it runs and lists the texts (`length_check.over_length` in the report). A cut text is scored on part of its words, so say in the baseline report how many there were. The limit and the prompt's size are read from the model, not set here.
- The pool leans on the baseline's own top results, so a later model is compared on a set the baseline helped choose.
- The labels are a model's, except where the owner reviews a pair. No pair has been reviewed yet. L118 says "labeled by hand": the report must say who labelled what.
