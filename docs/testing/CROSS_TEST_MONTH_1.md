# Cross-test of Month 1

**Status:** Draft. One of the three proofs has not been run. Issue #97 stays open until all three are recorded as reproduced or not. Source read: `dev` at `f313b3a4f4ed1877c5aceb3a495a09e6e0d81432`.

| Proof | How it is tested | Result |
|---|---|---|
| 1. Legistar retrieval (issue #112) | the script run twice, from a fresh clone | **Reproduced** |
| 2. Model conversion (issue #27) | the command run once, from a fresh clone | **Not run** |
| 3. Topic taxonomy (issue #28) | read against its criteria | **Read:** met; the comparison with the record titles is the AI/ML team's own |

## 1. Legistar retrieval: reproduced

A person started the script twice on 2027-01-01 (UTC), from a fresh clone of `dev` at `f313b3a4f4ed1877c5aceb3a495a09e6e0d81432`, with Python 3.13.17 (the project's interpreter is 3.12, a proposed rule). **Reproduced** means here that both runs gave the record IDs of [the run of 2026-12-01](../data/L323_run/20261201T033943Z/) and handled the timeout.

- **Command,** from the clone's root, twice: `python -I -B connectors/validate_legistar.py --pages-dir <folder outside the repository>`
- **Record IDs:** for Madison and for Seattle, the same 50 in the same order in both runs and in the run of 2026-12-01.
- **Checks:** both runs ended with exit code 0. In each, the steps `pages_dir`, `probe`, `pages`, `retrieval` and `failure_case` succeeded, each city's two retrievals gave equal ID sets, and one stored link per city led to the same matter.
- **Deliberate timeout:** class `timeout`, handled, in both runs. On 2026-12-11 it had given `network_error` in 2 of 2 runs ([source terms](../data/LEGISTAR_SOURCE_TERMS.md)).
- **Limits:** the script has changed since the run of 2026-12-01. It takes the lowest record IDs, so equal IDs don't show that the records' contents are unchanged. The reports of the two new runs are not in the repository.

## 2. Model conversion: not run

- **Needs:** Linux (for example under WSL), Python 3.12, uv 0.13.7, and the source files of both models placed under `ml/checkpoints/L110/source/`. The earlier run took 657.1 s and 6,634 MB of memory at its peak.
- **Commands,** from `ml/`, with `UV_PROJECT_ENVIRONMENT` set outside the repository: `uv sync --locked --extra conversion` (online, once), then `uv run --locked --offline --extra conversion python conversion/convert_models.py`
- **Compare** with [the conversion record](../ai-ml/model-conversion-v0.md): model revisions and source file hashes the same; output vector of 768 values; 45 of 45 checks passed; size and hash of each converted file the same, or written down and explained. The command prints the hash of each model's weight file only, so the other source files are hashed by hand.
- **Record:** the commit and the uv version. The earlier run recorded neither. The script has changed since that run, and no run of today's version is recorded.

## 3. Topic taxonomy: read against its criteria

Read at `f313b3a4`: [taxonomy v1](../../ml/taxonomy/civic-topics-v1.md) and [its examples](../../ml/taxonomy/civic-topics-v1-examples.md). "Done when" of issue #28 decides.

| Criterion | Result |
|---|---|
| At least 12 topics | met: 13 |
| A definition of one to three sentences for each | met: 13 of 13 |
| At least 3 examples from real records for each, with record ID and link | met: 39, 3 each; all 39 are in the [record manifest](../../ml/datasets/records/manifest.csv) |
| Examples in the team's own words | met, by the AI/ML team's comparison: shared runs of up to four words with a title exist |
| No title quoted word for word | met, by the AI/ML team's comparison: none of the 39 examples repeats its record's title |

**How the titles were compared:** the repository holds no record titles, so the Android/Product lead could not compare them. The AI/ML team, which wrote the examples, compared all 39 by reading, in December 2026, with its stored records of 2026-12-11. No live record was opened. No example has changed since, up to `f313b3a4`.

**Observation, not a failure:** the four topics that v1 added (government and elections, courts and justice, health, business and work) have no note on which source categories map to them. The examples page gives the reason: the label rules were written for v0. The issue asks for the note outside "Done when".

**Not checked:** whether the links open; whether each paraphrase is true to its record; the other lead's approval in the pull request.

## Issues filed

None so far. Each failure of a run is filed as an issue with an owner and a priority.
