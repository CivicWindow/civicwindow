# Cross-test of Month 2

**Status:** Draft: the results are recorded. Issue #98 stays open, because part of what it asks cannot be tested yet (see "Not tested").

**Run by:** Android/Product. **Commit tested:** `15e8ed8953ff26292d30c8648c6e3c22b73da36c`, the head of ticket L284; its `connectors/`, `modules/` and `ml/` folders are as on `dev` at `f313b3a4f4ed1877c5aceb3a495a09e6e0d81432`. This is not a run from a fresh clone: it uses a git worktree cleared of ignored files, with dependencies already on the machine, Gradle's build cache on for the build but not for the unit tests, and Gradle not run offline. No test in the rows below calls a live service.

A result is **pass**, **fail** or **not run**.

## Kotlin tests

| # | Scenario (test class, number of tests) | A pass shows | It does not show | Result |
|---|---|---|---|---|
| 1 | Legistar pages (`LegistarConnectorTest`, 4) | ids, attempts and failure class for a full page, a short last page and empty pages, over a fake transport | that a fixture file is read; real HTTP | pass |
| 2 | Legistar failures (`LegistarConnectorTest`, 7) | timeout, 401, 403, 429 then a page, 500, a malformed reply and a duplicate id each give their class and attempts | the same | pass |
| 3 | Legistar replies and transport (`JsonReplyParserTest`, `UrlConnectionTransportTest`, 35) | how reply bytes are parsed and what the transport asks of a connection (mostly a fake one; two tests use 127.0.0.1) | what the platform's connection does; the live service | pass |
| 4 | Open States mapping and paging (`OpenStatesClientTest`, 4) | records and their links; collection stops at the wanted count; fewer bills, or none, is a success | the fixture files; the real API | pass |
| 5 | Open States bulk fallback (`OpenStatesClientTest`, 4) | a rate limit goes to the bulk file and a key fault does not; API and bulk give the same ten ids; malformed rows follow the rules | a real bulk file | pass |
| 6 | Open States key safety (`OpenStatesClientTest`, 4) | no key, no request; the key goes in the header only and is in no error text; a redirect is refused | a real key | pass |
| 7 | Retrieval outcomes (`NormalizerTest`, 5) | failed, empty success and success come out as the rules say; a failed insert keeps no record | the stored database; the missing-model outcome | pass |
| 8 | Vector search ranking (`VectorSearchTest`, 3) | cosine order, ties by item id, the limit | SQL; a model's vectors; speed | pass |
| 9 | Vector search refusals (`VectorSearchTest`, 6) | only the asked pair of model and companion files is searched; unusable queries and stored vectors are refused | the same | pass |
| 10 | Refresh state (`VectorSearchTest`, 2) | each result carries the refresh state of its own source; each fetch event is looked up once in a call | the same | pass |

**Stand-ins.** Where rows 7 to 10 need the storage or its queries, a stand-in written in the test takes their place. In row 7, the failed insert keeps no record because the stand-in throws before it writes, so no rollback is tested.

**What reads a fixture file.** No Kotlin test of these rows does. Rows 1 and 2 use copies of the Legistar fixtures written in code; rows 4 to 6 use made-up bills written in code, the same cases as in the Python test. The Python tests P1 and P2 read fixture files, but they test reference models, not the connectors.

Compared by hand at `f313b3a4`, the 11 `expected` blocks of the Legistar fixtures agree with what rows 1 and 2 assert; no test keeps them so.

## Python tests

| # | Test file | What it tests | It does not show | Result |
|---|---|---|---|---|
| P1 | `connectors/tests/test_legistar_connector_model.py` | the Legistar reference model, over the fixtures in `connectors/fixtures/` | the Kotlin connector; the real service | pass |
| P2 | `modules/data/state-legislative/tests/test_open_states_model.py` | the Open States reference model, over the module's synthetic fixtures; names in the Kotlin text | the real API; that the Kotlin runs | pass |
| P3 | `modules/data/local-storage/tests/test_search_model.py` | the query text of `SearchDao.kt` on Python's SQLite, with the model's own tables, triggers and cosine ranking: word search and vector search | that Room does it; the Kotlin ranking (row 8 tests it); any time on a device | pass |
| P4 | `modules/data/local-storage/tests/test_retrieval_outcome_model.py` | the rules of all four outcomes, missing model included, and their names in the Kotlin text | the Kotlin code itself; SQL or Room | pass |
| P5 | `modules/data/normalization/tests/test_normalization_model.py` | the normalization rules over cases and fixtures; that the Kotlin text and the record schema carry the same patterns | the Kotlin code itself; SQL or Room | pass |

## Not tested

| What | Why |
|---|---|
| A search with the network off | needs a phone, and no screen of the app searches yet |
| Outcomes, word search and vector search on the stored database | the device tests need a phone |
| The missing-model outcome in the app | no code records it yet (P4 tests its rules only) |
| The classifier report on held-out records | no report is in the repository. Validation scores on 40 rows, on labels no person has confirmed, are in [the L116 page](../ai-ml/L116-scored-finetune.md); they are not that report |
| Another team's build | the issue asks for it when the course arranges it; none is part of this run |

## Issues filed

None. Every failure is filed as an issue with an owner and a priority.
