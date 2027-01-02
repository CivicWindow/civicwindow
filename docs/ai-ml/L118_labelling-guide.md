# L118: labelling guide for matcher relevance

**Status:** Draft. The interest fields are provisional: they are the guide's own and differ from those of the approved [interest-profile contract](../../contracts/interest_profile_contract.md) v0.1 (L229), and whether the evaluation takes over the contract's fields is open. The 15 made-up interests and their fields are defined in `ml/evaluation/relevance/interests.py`. No real record or real interest has been used. The ranking command (`rank.py`) and `top_list` load the model through `ml/conversion` (L110's `load_gemma`); the judgment checks and the metrics do not. The tests ran on made-up rows only. No baseline has been run yet.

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

Of a pair, the judge sees the pair id, the interest description, the municipality and the record text, and nothing else. Never a score, a rank, how the pair was pooled, or another judge's label. Pairs are shown in a seeded random order. The checker refuses extra fields such as `score`.

## Who judges

The primary judge is an AI model, and the baseline report names it. The owner reviews a random batch of its labels. Source for who labels and who reviews: [the comment on #35](https://github.com/CivicWindow/civicwindow/issues/35#issuecomment-8012189392). **Labels come from the primary judge and the owner's review only; no other judge is a label source.**

1. **Primary:** an AI model judges every pair. A judge that has seen the ranking's output doesn't judge.
2. **Owner review:** the owner reviews a randomized batch. The owner's sheet shows no label. Where the owner's label differs, the owner's label counts. The report gives the judge's error rate against the owner with its 95% Wilson interval, apart from the judge-to-judge figures, and for each of the judge's labels how many pairs of the batch have it and in how many the owner gave another label, as counts, without a rate or an interval (`by_label`).

A second judge's file can be given with `--second`; the ranking report then adds the agreement figures, the list of differing pairs (`flags`), the second judge's id and the file's sha256. Nothing passes or fails on agreement, and the file is never a label source. Then the second judge labels every pair. The second judge never changes a label. This draft has no optimized-track path; on that track another model may only flag disagreements, behind the licence gate, never on the baseline and never as a label source. Record a neutral mark for each judge in `judge_id`, and keep the prompt used with the data. **Blind, then compare:** the second judge never sees the primary's label; the ranking command compares the two blind labels pair by pair and lists every pair where they differ (`flags` in the report), and percent agreement and Cohen's kappa come from that same comparison, each with its count of pairs. Both files carry the same `prompt_sha256`; the checker refuses a second file on another prompt, with a pair outside the primary file, or with a pair of that file left out.

**The batch:** a random draw from the kept pairs with a recorded seed, made before the owner's review. Its size is not set. `owner_sheet make` draws it, with `--batch-size` and `--batch-seed`. No batch has been drawn. No agreement threshold is set, and nothing passes or fails on agreement or kappa.

**Privacy and sources:** interest descriptions are written for this set; none comes from a person. A judge gets only such descriptions, and records whose source terms allow it or whose titles the project owner has allowed to be read. On 2026-12-23 the project owner allowed this for one source and for the AI model that the project worked with then: it may read public meeting titles from the public Legistar web API to label them. This is the project's own decision, not a term of the source. No terms of use were found for that API: [`terms.csv`](../../ml/datasets/records/terms.csv) says so for each client. That is no permission to reuse, publish or redistribute a title.

## Pairing plan

At least 150 pairs and at least 30 near-matches (L118). **Proposed, not decided:** 15 interests with 12 records each (180 pairs). `rank.py --interests`, `--pairs-per-interest`, `--min-pairs` and `--min-near-match` only write these numbers into the report, marked PROPOSED:

| Per interest | How found |
|---|---|
| 5 | the baseline model's top results over the record pool |
| 4 | searched for on purpose as near-matches: same topic, other place, time or body |
| 3 | seeded random records |

Labels come only from judging, never from how a pair was found. If fewer than 30 near-matches result, add near-match candidates and judge again. The ranking command draws the batch again from the judgment file and refuses a review with other pairs.

`make_pairs` follows this plan. The model's top results and the near-match candidates come from two lists, with one JSON object per line that holds `interest_id` and `source_id`, best first. The random records are drawn by the seed. A record is used once for each interest. The `pair_id` comes from a hash and the pairs stand in its order, so neither tells how a pair was found. The pairs file holds record titles and is never committed: `make_pairs` refuses an `--out` inside the repository.

Two commands write these lists, and both files hold ids only. `top_list` embeds every title of the corpus and lists the best records of each interest. `near_list` uses a fixed rule, so no person and no model picks a near-match candidate: the word rules of `ml/labelling` give the record the interest's topic, and either the record comes from another government, or the interest names a year and the title names other years only. Whoever judges the pairs doesn't see either list.

## Files and commands

One JSON object per line; one judge per file (primary, second, owner review). Fields: `pair_id`, `interest_id`, `interest_text`, `municipality`, `source_id`, `source_link`, `record_text`, `label`, `near_match_reason` (null unless `near_match`), `judge_id`, `prompt_sha256` (the sha256 of the frozen judging prompt, 64 lowercase hex digits, one value per file). Any other field, such as a score or another judge's label, is refused. A text field holding a lone surrogate (U+D800 to U+DFFF, written as a `\u` escape) is refused as `text_not_scalar`. An `interest_text` or `record_text` with a space at either end, two spaces together, or any whitespace other than single spaces is refused.

```
python -m ml.evaluation.relevance.make_pairs --corpus corpus.jsonl --top top.jsonl --near near.jsonl --seed 31 --out DIR/pairs.jsonl
python -m ml.evaluation.relevance.judgments DIR/primary.jsonl --min-pairs 150 --min-near-match 30
python -m ml.evaluation.relevance.owner_sheet make --judgments DIR/primary.jsonl --batch-size N --batch-seed 51 --out-ids DIR/owner_ids.txt --out DIR/owner_sheet.csv
python -m ml.evaluation.relevance.owner_sheet read --sheet DIR/owner_sheet_filled.csv --out DIR/owner_answers.jsonl
python -m ml.evaluation.relevance.rank --judgments DIR/primary.jsonl --review DIR/owner.jsonl --batch-size N --batch-seed 51 --seed 1 --out DIR/report.json
```

DIR is a folder outside the repository.

## The judging sheet

`make` writes what a judge sees: `pair_id`, `interest_text`, `municipality` and `record_text`, one JSON object per line, in a seeded order. `join` puts the judge's answers back on the pairs and writes the judgment file.

```
python -m ml.evaluation.relevance.sheet make --pairs DIR/pairs.jsonl --seed 21 --out DIR/sheet.jsonl
python -m ml.evaluation.relevance.sheet join --pairs DIR/pairs.jsonl --answers DIR/answers.jsonl --judge-id NAME --prompt prompt.txt --out DIR/primary.jsonl
```

- An answer holds `pair_id`, `label` and `near_match_reason` (null unless `near_match`), and nothing else.
- The owner gets a CSV sheet from `owner_sheet make`, and beside it the prompt with the rules. `owner_sheet read` turns the filled sheet into answers, and `join` takes them with `--ids` and the list of ids that `make` wrote.
- `join` refuses a missing, unknown or repeated `pair_id`. It writes the sha256 of the prompt file to `prompt_sha256`.
- Neither command overwrites a file or writes one inside the repository.
- The judge sees the `pair_id`, so it must not tell how a pair was found. Don't number the pairs in the order of the pairing plan.

## The public file

The judgment files hold record titles and stay local. `public_pairs make` writes the file that is committed: one line for each pair and judge, with `pair_id`, `interest_id`, `source_id`, `source_link`, `label`, `near_match_reason`, `judge_id` and `prompt_sha256`. It refuses fewer than 150 pairs, fewer than 30 near-matches, and any `judge_id` but `judge_1`, `judge_2` and `owner`.

`public_pairs restore` builds a judgment file again from the public file and the corpus. The ranking runs on the restored files, so everyone who restores them from the same corpus ranks the same bytes.

```
python -m ml.evaluation.relevance.top_list check --seed 1
python -m ml.evaluation.relevance.top_list write --corpus corpus.jsonl --seed 1 --out DIR/top.jsonl
python -m ml.evaluation.relevance.near_list --corpus corpus.jsonl --seed 41 --out DIR/near.jsonl
python -m ml.evaluation.relevance.judge_record write --pairs DIR/pairs.jsonl --answers DIR/answers_1.jsonl --judge-id judge_1 --model-id ID --prompt prompt.txt --date YYYY-MM-DD --out DIR/record_1.jsonl
python -m ml.evaluation.relevance.judge_record keep --first DIR/record_1.jsonl --out-ids DIR/kept_ids.txt --out-first DIR/kept_1.jsonl
python -m ml.evaluation.relevance.public_pairs make --judgments DIR/primary.jsonl --review DIR/owner.jsonl --out PUBLIC
python -m ml.evaluation.relevance.public_pairs restore --public PUBLIC --corpus corpus.jsonl --judge judge_1 --out DIR/restored_primary.jsonl
```

A judge that refuses a pair answers with the label `refused`. `judge_record write` keeps that value next to the model, the prompt's sha256 and the date. `judge_record keep` then leaves the pair out, for both judges if there are two, and `sheet join` takes its files with `--ids`. The baseline report says how many pairs were left out. Each judge's own report says why.

From the folder `ml`, each command also runs as `python evaluation/run_relevance.py`, the command's name and its arguments.

## What the figures mean

- Each interest ranks only the records judged for it, not the whole pool.
- **Strict P@3** (`relevant` only) is the headline; strict P@5 and **lenient** P@3 and P@5 (which also count `near_match`) are reported beside it.
- **Prompt length:** the embedding model's default prompt is put on both the interest and the record. The ranking command counts each text's tokens with the prompt on it before it embeds any text, and refuses the run if one is over the model's limit. No text is cut. The limit is 8,192 tokens, the context window in the model card, and stands in `rank.py` as `MAX_TOKENS`. The report has the limit, the prompt's tokens and the longest text's tokens (`length_check`).
- The pool leans on the baseline's own top results, so a later model is compared on a set the baseline helped choose.
- The labels are a model's, except where the owner reviews a pair. No pair has been reviewed yet. L118 says "labeled by hand": the report must say who labelled what.
