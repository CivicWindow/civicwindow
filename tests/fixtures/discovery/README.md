# Discovery fixtures

Twenty records and the model results for them, made up by Android/Product for issue 461. They come from no source: no record, place, person or number in them is real, and every link is under `example.invalid`.

The unit tests of `modules/android/discovery` and `scripts/validation/tests/test_discovery_fixtures.py` read them. Data reviews the records; AI/ML reviews the model results.

| File | Holds |
|---|---|
| `records.json` | the records, each with its id and the source state it is given |
| `classifier_results.json` | the classifier results, in record order |
| `matcher_result.json` | the matcher's result for the interest |
| `matcher_result_failed.json` | a matcher result with the status `index_failed` |
| `interest.json` | the interest, the first example of the interest profile contract |

## The records

Every record has `municipality` `Sample City NN`, `source_id` `EX-00NN`, `source_link` `https://example.invalid/records/NN` and `retrieved_at` `2027-01-01T00:00:NNZ`. A full record adds `jurisdiction_kind` `city`, `body_name` `Sample Planning Board`, `meeting_date` `2027-01-05`, `item_identifier` `7.NN`, `title` `Sample item NN` and `text` `SYNTHETIC text of item NN, written for this test.` Unless the table says otherwise, a record has the source state `SUCCESS`, and its classifier result is `ok` with one certain label, `housing`.

| fixture | record | what it covers |
|---|---|---|
| 01 | full | every value present |
| 02, 18 | the four required fields only | a city's record as it comes today: every optional value absent, no classifier result |
| 03, 19 | `municipality` `Sample State`, `jurisdiction_kind` `state`, `item_identifier` `EX 0003` and `EX 0019`, `title` `Sample item NN`; no `text` | a state bill as it comes today; 19 has the label `transportation` |
| 04 | full | uncertain label: `utilities`, 0.12 |
| 05 | full | two labels: `transportation` 0.91, `zoning` 0.12 uncertain |
| 06 | full | `ok` with `labels: []` |
| 07 | full | classifier `model_missing` |
| 08 | full | source state `FAILED`; label `zoning` |
| 09, 10 | full | source state `EMPTY_SUCCESS`, `MISSING_MODEL` |
| 11 | full | no source state |
| 12 | full, `meeting_date` `2026-02-31` | a day that does not exist |
| 13 | full | match uncertain: threshold 0.8 |
| 14 | full | match not uncertain: threshold 0.5 |
| 15 | full, `text` two paragraphs joined by `\n\n` | the whole text is kept |
| 16 | `title` and `meeting_date`, no `text` | no excerpt text |
| 17 | full | no classifier result |
| 20 | full | label `schools` |

All 20 records stand in the matcher's result because the test needs 20 items; it does not show that a record without a title is ranked.
