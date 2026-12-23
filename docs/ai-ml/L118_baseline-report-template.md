# L118: matcher baseline report

**Status:** TEMPLATE. No figure here has been measured. Fill every `<…>` from the ranking command's output.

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
- Run parameters, **PROPOSED** until the PM sets them (`run_parameters` in the report): review share `<0.2>`, interests `<15>`, pairs per interest `<12>`, at least `<150>` pairs and `<30>` near-matches
- Owner review: `<none drawn>`, or `<n>` pairs drawn with seed `<seed>`; `<e>` labels changed
  - Primary judge's error rate against the owner: `<e>` errors in `<n>` reviewed, 95% Wilson interval `<low>` to `<high>` (`owner_review` in the report; not judge against judge)
- Disagreements (`flags` in the report, primary file order, both labels each; no label changed): `<count>` of `<n>`, `<list or path>`

## Re-run check

`<who re-ran the command, and whether the precision figures were the same>`

## Limits

- The labels are a model's, except on the pairs that the owner reviewed: `<n, or none>`. They are not all made by hand.
- Each interest ranks only its judged records.
- The pool leans on the baseline's own top results.
- `<records' sources and terms>`

## How to build the files with the titles again

The files with record titles are not in the repository. These commands build them from the public file and the corpus:

```
python -m ml.evaluation.relevance.public_pairs restore --public <public file> --corpus <corpus.jsonl> --judge judge_1 --out <primary>
python -m ml.evaluation.relevance.public_pairs restore --public <public file> --corpus <corpus.jsonl> --judge judge_2 --out <second>
```

| File | sha256 |
|---|---|
| Public file, `<path>` | `<sha256>` |
| `corpus.jsonl`, `<n>` records | `<sha256>` |
| Restored file of `judge_1` | `<sha256>` |
| Restored file of `judge_2` | `<sha256>` |
| Frozen prompt, `<path>` | `<sha256>` |
| Model weights | `<sha256>` |

The ranking command and its seed: `<command>`

Pairs left out because a judge refused them: `<n>` of `<n>`, `<reasons>`
