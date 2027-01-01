# Cross-test of Month 1

**Status:** All three proofs are recorded. Source read: `dev` at `f313b3a4f4ed1877c5aceb3a495a09e6e0d81432`.

| Proof | How it is tested | Result |
|---|---|---|
| 1. Legistar retrieval (issue #112) | the script run twice, from a fresh clone | **Reproduced** |
| 2. Model conversion (issue #27) | the command run once, from a fresh clone | **Reproduced** |
| 3. Topic taxonomy (issue #28) | read against its criteria | **Read:** met; the comparison with the record titles is the AI/ML team's own |

## 1. Legistar retrieval: reproduced

A person started the script twice on 2027-01-01 (UTC), from a fresh clone of `dev` at `f313b3a4f4ed1877c5aceb3a495a09e6e0d81432`, with Python 3.13.17 (the project's interpreter is 3.12, a proposed rule). **Reproduced** means here that both runs gave the record IDs of [the run of 2026-12-01](../data/L323_run/20261201T033943Z/) and handled the timeout.

- **Command,** from the clone's root, twice: `python -I -B connectors/validate_legistar.py --pages-dir <folder outside the repository>`
- **Record IDs:** for Madison and for Seattle, the same 50 in the same order in both runs and in the run of 2026-12-01.
- **Checks:** both runs ended with exit code 0. In each, the steps `pages_dir`, `probe`, `pages`, `retrieval` and `failure_case` succeeded, each city's two retrievals gave equal ID sets, and one stored link per city led to the same matter.
- **Deliberate timeout:** class `timeout`, handled, in both runs. On 2026-12-11 it had given `network_error` in 2 of 2 runs ([source terms](../data/LEGISTAR_SOURCE_TERMS.md)).
- **Limits:** the script has changed since the run of 2026-12-01. It takes the lowest record IDs, so equal IDs don't show that the records' contents are unchanged. The reports of the two new runs are not in the repository.

## 2. Model conversion: reproduced

A person ran the conversion once on 2027-01-01 (UTC), from the clone of section 1 at `f313b3a4f4ed1877c5aceb3a495a09e6e0d81432`, on Linux under WSL2, with Python 3.12.16 and uv 0.13.7. **Reproduced** means here that the source files, the vector length and the scored checks came out as in [the conversion record](../ai-ml/model-conversion-v0.md), with exit code 0. By that record a converted file that differs is no failure by itself; it is to be written down and explained, and for one of the three no explanation is known.

- **Commands,** from `ml/`, with `UV_PROJECT_ENVIRONMENT` set outside the repository: `uv sync --locked --extra conversion` (online, once), then `uv run --locked --offline --extra conversion python conversion/convert_models.py`
- **Source files:** all 20 have the record's SHA-256. The run prints no model revision, so the revisions are the same by the files' hashes only.
- **Checks:** 45 of 45 scored checks passed, the vector has 768 values for both models in both formats, exit code 0, and the 13 packages that the record names have the same versions. The run took 360.0 s and 6,673 MB at its peak (earlier: 657.1 s, 6,634 MB).
- **Also seen:** two libraries of torchao did not load, and the run went on. ModernBERT's three unused weights are those that the record expects.
- **Converted files** (table below): each `model.onnx` differs in size and hash. The likely cause is that the exporter writes into it the paths of the installed packages, and the script's path and line numbers. The script has changed since the recorded run, whose files were not compared. For EmbeddingGemma's `model.onnx.data` **the cause is not known**, though in this run its ONNX output matched the source model's on all five samples, within the script's bounds. Whether the record's open point on torch's math library plays a part was not looked at.
- **Limits:** one run on a desktop computer, which shows nothing about a phone. The source files were copied from the AI/ML team's download and checked by hash, not downloaded anew. The install shows no download, so the packages were most likely cached already. The conversion ran with the offline switches on, on a connected computer. The converted files and the run's log are not in the repository.

| Converted file | Size in bytes | SHA-256 | Against the record |
|---|---|---|---|
| `ModernBERT-base/litert/model.tflite` | 597,366,852 | `7a4d3d9d34e2ed242a5c62a6f2c718fb6ac2607d496ffef3da27116060e9c236` | same |
| `ModernBERT-base/onnx/model.onnx` | 1,896,800 | `e8e7456fd13b14744d2e49d2107e0a4cd07c7c6bd1c8f82305350cbf3e71e2b6` | other size and hash |
| `ModernBERT-base/onnx/model.onnx.data` | 596,783,104 | `c81b208e58c86ecc160336ae75b7d835131fa41e5edbe861b0bb5daf5e6a4721` | same |
| `embeddinggemma-2/litert/model.tflite` | 1,087,822,240 | `8b8aa38eebb9ccfe5705db49002ef3c2a142d57708f05905ab5ffb370219bf95` | same |
| `embeddinggemma-2/onnx/model.onnx` | 7,760,941 | `92d966db9cfe736a5d8f23b21d70b0eb480377032f3b6f1a672babe81a5acb94` | other size and hash |
| `embeddinggemma-2/onnx/model.onnx.data` | 1,084,128,256 | `fbbe7fd3a1cee6e83be7c9fbdb00ad02e291b54220e16fdbc2e7338667da0788` | same size, other hash |

## 3. Topic taxonomy: read against its criteria

Read at `f313b3a4`: [taxonomy v1](../../ml/taxonomy/civic-topics-v1.md) and [its examples](../../ml/taxonomy/civic-topics-v1-examples.md). "Done when" of issue #28 decides.

| Criterion | Result |
|---|---|
| At least 12 topics | met: 13 |
| A definition of one to three sentences for each | met: 13 of 13 |
| At least 3 examples from real records for each, with record ID and link | met: 39, 3 each; all 39 are in the [record manifest](../../ml/datasets/records/manifest.csv) |
| Examples in the team's own words | met, by the AI/ML team's comparison: shared runs of up to four words with a title exist |
| No title quoted word for word | met, by the AI/ML team's comparison: none of the 39 examples repeats its record's title |

**How the titles were compared:** the repository holds no record titles, so the Android/Product lead could not compare them. The AI/ML team, which wrote the examples, compared all 39 by reading, in December 2026, and for one short title on 2027-01-01, with its stored records of 2026-12-11. No live record was opened. No example has changed since, up to `f313b3a4`.

**Observation, not a failure:** ten of the 13 topics have no source category in the label rules; the examples page says "none in the rules" for each. Four of them are the topics that v1 added (government and elections, courts and justice, health, business and work), and the page gives the reason for those: the rules were written for v0. The issue asks for the note on source categories outside "Done when".

**Not checked:** whether the links open; whether each paraphrase is true to its record; the other lead's approval in the pull request.

## Issues filed

None so far. Each failure of a run is filed as an issue with an owner and a priority.
