# L118: matcher baseline report

**Status:** TEMPLATE. No figure here has been measured. Fill each `<…>` with what its line names; the figures come from the ranking command's output.

## Inputs

| Item | Value |
|---|---|
| Command | `<exact command>` |
| Code commit | `<commit>` |
| Seed | `<seed>` |
| Model name, sha256, prompt name | `<model>` |
| Judgment, second and review file sha256 | `<input_sha256>` |
| Pairs, near-match pairs, reviewed pairs | `<n>`, `<n>`, `<n>` |
| Prompt tokens, model limit, and the longest text's tokens with the prompt on it (`length_check`) | `<n>`, `<n>`, `<n>` |
| Interest format (`interest_format` in the report) | `<interest-profile contract version, or "provisional">` |

## Results (mean over interests)

**Headline: strict P@3 = `<v>`** (the command's first printed line, `headline: strict p@3=...`). Strict and lenient P@3 and P@5 are all reported below.

| | P@3 | P@5 |
|---|---|---|
| **Strict** (`relevant`), headline | `<v>` | `<v>` |
| Lenient (`relevant` + `near_match`) | `<v>` | `<v>` |

Per interest: `<table, or the JSON report's path and sha256>`

## Labels

- Primary judge: `<neutral mark>`, model `<model id>`; prompt: `<path, sha256>`
- Second judge (required on the baseline; every pair, blind, then compared; it is not a label source): `<neutral mark>`, model `<model id>`; prompt sha256 `<same as the primary's>`
- Agreement: `<value> (n=<pairs>)`; Cohen's kappa: `<value> (n=<pairs>)`, or `undefined (n=<pairs>)` when both judges used one label throughout. No pass or fail rides on either (no bar is set).
- Judge ids as the report lists them (`judges`): `<primary>`, `<second>`, `<review>`
- Run parameters, **PROPOSED**, not decided (`run_parameters` in the report): interests `<15>`, pairs per interest `<12>`, at least `<150>` pairs and `<30>` near-matches
- Owner review: `<none>`, or `<n>` pairs in all (`reviewed_pairs`): a random batch of `<n>` drawn with seed `<seed>` (`owner_batch`), stratified by the primary judge's label with at least 5 of each label or all that it has, and every disagreement
  - Primary judge's error rate against the owner: `<e>` errors in the `<n>` pairs of the batch, 95% Wilson interval `<low>` to `<high>` (`owner_review` in the report; not judge against judge)
  - The batch by the primary judge's label, as the pairs that the owner labelled otherwise of the pairs in the batch (`by_label` in `owner_review`; counts, no rate and no interval): `relevant` `<e>` of `<n>`, `near_match` `<e>` of `<n>`, `irrelevant` `<e>` of `<n>`
  - Disagreements as the owner settled them: `<n>` reviewed; the owner's label was the primary judge's in `<n>`, the second judge's in `<n>` and neither in `<n>` (`owner_disagreements` in the report; no error rate, because they are not a random draw)
- Disagreements (`flags` in the report, primary file order, both labels each; no label changed): `<count>` of `<n>`, `<list or path>`

## Re-run check

`<who re-ran the command, and whether the precision figures were the same>`

## Limits

- The labels are a model's, except on the pairs that the owner reviewed: `<n, or none>`. They are not all made by hand.
- Each interest ranks only its judged records.
- The owner's batch is stratified by label, and its error rate is not weighted back to the labels' shares.
- The pool leans on the baseline's own top results.
- `<records' sources and terms>`

## How to build the files with the titles again

The files with record titles are not in the repository. These commands build them from the public file and the corpus:

```
python -m ml.evaluation.relevance.public_pairs restore --public <public file> --corpus <corpus.jsonl> --judge judge_1 --out <primary>
python -m ml.evaluation.relevance.public_pairs restore --public <public file> --corpus <corpus.jsonl> --judge judge_2 --out <second>
python -m ml.evaluation.relevance.public_pairs restore --public <public file> --corpus <corpus.jsonl> --judge owner --out <review>
```

| File | sha256 |
|---|---|
| Public file, `<path>` | `<sha256>` |
| `corpus.jsonl`, `<n>` records | `<sha256>` |
| Restored file of `judge_1` | `<sha256>` |
| Restored file of `judge_2` | `<sha256>` |
| Restored file of `owner` | `<sha256>` |
| Frozen prompt, `<path>` | `<sha256>` |
| Model weights | `<sha256>` |

The ranking command and its seed: `<command>`

Pairs left out because a judge refused them: `<n>` of `<n>`, `<reasons>`
