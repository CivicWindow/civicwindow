# local-storage: offline search design (L332, Phase A draft)

**Status:** draft. The Kotlin sources, the Python model and its tests are written; the table under "Checks and evidence" says what has been run. **Owner:** Data Integration/Platform lead. Every record, vector, hash and name used in the tests is synthetic.

**Reading this.** **[P]** marks a proposal. **[GK]** marks a statement from general knowledge that no source in this repository confirms; none is a fact until a compile or a device run shows it.

## Purpose and scope

Stored records must be searchable with no network (row L332): by words, through a full-text index, and by similarity, through a compact vector index (SDD line 804). Each result says when its own source last refreshed successfully.

Not here: choosing an embedding model or its dimension (L121); computing embeddings (the matcher embeds and writes, stamping the pair; this index stores, filters and returns, AI's R-5); interest embeddings; hiding an older version of a record (L338); any network call; **the class that implements contracts' `VectorIndex` and `StoredVector` (OI-0)**.

## Requirements

| need | where |
|---|---|
| Word search over stored titles and texts | `agenda_item_fts`, `SearchDao.matchText` |
| Similarity search over one pair's embeddings, and only that pair's | `record_embedding`, `SearchDao.embeddingsOfPair`, `RoomRecordSearch.searchSimilar` |
| A length that disagrees with the pair is a typed error, never a skip | `VectorDimensionMismatch` |
| Every insert, update and delete of `agenda_item`, by any path, reaches the full-text index | triggers, below |
| Vectors and index entries go with their records | cascade; `deleteAll`, below |
| Each result carries its own source's refresh state | `RefreshLookup`, below |
| No network | the sources import no network class (`check_filter_spec.py` scans every Kotlin file) |
| Schema version 1, edited in place; no migration; no destructive fallback | the PM's ruling, `PM_RULINGS_data_schema_L361_roster.md` row 1 |

## Data flow

```
query text -> SearchText.matchExpression -> agenda_item_fts MATCH
                                              |
agenda_item <-- triggers keep in step ---> agenda_item_fts
     |  join source_artifact, jurisdiction
     v
  SearchRow (with fetch_event_id) -> RefreshLookup -> SearchResult

(model_sha256, companions_sha256, vector)
  -> rows of record_embedding with both hashes -> blob check -> cosine
  -> ranked item ids -> SearchRow -> ...
```

## Tables

| table | columns | notes |
|---|---|---|
| `agenda_item_fts` | `title`, `text` | full-text index with `agenda_item` as its content table; its row id is the item's `id` |
| `record_embedding` | `id`; `agenda_item_id` (foreign key, delete cascades); `model_sha256` (required); `companions_sha256` (required); `dimension`; `vector` | `vector` is 32-bit floats, little-endian, `dimension × 4` bytes [P]. Unique on (`agenda_item_id`, `model_sha256`, `companions_sha256`); an index on the pair [P]. **`model_id` is gone** |

## The pair

An embedding is named by two hashes together: `model_sha256` (the model) and `companions_sha256` (the digest of the model's companion files). **Every read filters on both.** A vector with the same model hash and a different companion digest is never returned, nor one with the same digest and a different model. Neither hash may be blank. Their exact text form comes with the contracts text (OI-0); this draft checks only that each is not blank.

- Storing again for the same item and pair replaces the row. The same item under another pair is another row; old pairs stay until their record is deleted (cleanup is a backlog item).
- One pair has one dimension: the first stored row's. Rows of other pairs are not compared.

## The typed error

`VectorDimensionMismatch(expected, actual)` [P], an `IllegalArgumentException`, is thrown when:

| case | expected | actual |
|---|---|---|
| a write whose length differs from the pair's stored dimension | stored dimension | the vector's length |
| a query whose length differs from the pair's stored dimension | stored dimension | the query's length |
| a stored blob whose size is not `dimension × 4` | `dimension × 4` (bytes) | the blob's size (bytes) |
| a stored row whose length differs from the query's (a row written outside `storeEmbedding`) | the row's length | the query's length |

**No row is ever skipped.** If contracts has its own type, it replaces this one (OI-0). Other refusals (a blank hash, an unusable vector, an item with no title and no text) are a plain `IllegalArgumentException` naming the reason.

## Contracts: `VectorIndex` and `StoredVector` (OI-0, OI-6)

L332 ships `RecordSearch`'s own vector index only. The adapter that implements contracts' `VectorIndex` and `StoredVector` is a later Data ticket that waits on L121's contracts commit. L332 uses none of their Kotlin text (OI-0). **No signature, record identifier type or write method is assumed, and the implementing class is not drafted.**

**How the record that a `StoredVector` names maps to this database's rows is open (OI-6).** `RecordSearch.storeEmbedding` takes this database's item row ID, which is Data's own interface; once OI-6 is settled, the `VectorIndex` adapter may need a mapping from what `StoredVector` holds to that row ID.

`RecordSearch` stays Data's own interface. In L332 the module does not depend on `:contracts`; the later adapter ticket adds `implementation(project(":contracts"))`.

## How the index follows the content

**The design relies on Room's full-text declaration (`@Fts4` with `contentEntity`) to create the triggers; it writes none of its own [GK].** Room is expected to create four: before update and before delete remove the old entry, after update and after insert add the new one [GK]. A cascade delete from `source_artifact` or `jurisdiction` is expected to fire the delete trigger [GK].

**If the first compile or device run shows no such triggers,** they are written by hand in a database callback, as the Python model writes them.

**No path may write `agenda_item` with a replace conflict rule:** SQLite does not fire the delete trigger for the replaced row by default [GK]. No path does.

## Delete-all and lifetime

`LocalStorageDao.deleteAll` runs, in one transaction, children first: **`record_embedding`, `agenda_item_fts`, `agenda_item`**, then `source_artifact`, `fetch_event`, `interest_profile`, `jurisdiction`, `chosen_place`. The vectors are `agenda_item`'s children. The full-text table is cleared while its content rows still exist, because an index with a content table reads the content row to remove an entry [GK].

**An open item:** deleting `agenda_item` then fires Room's delete trigger for entries already removed. Whether that leaves the index sound is unverified; the model and the device test each run FTS4's integrity check after delete-all. The delete line stays, because the offline check needs a delete line for every entity.

Outside `deleteAll`, a vector goes with its item by cascade, and so with the item's artifact and jurisdiction. A caller must not assume a vector outlives its record.

## Word search

- The query is split at every character that is not a letter, mark or digit. Each piece is quoted, and all must match. An operator word such as `OR` is a term like any other, and no sign of the full-text syntax can pass.
- Tokenizer: `unicode61`, for case folding beyond ASCII [P, GK: unverified on API 26]. A word matches whole words only: no prefix and no stemming.
- Results are in item id order (storage order), cut at `limit`. There is no relevance rank [P].

## Vector search

- Cosine similarity, computed in Kotlin over every embedding of the given pair; highest first, equal scores by item row ID.
- An empty, non-finite or all-zero vector is refused, on store and on search.
- A pair with no embeddings gives an empty list; a `limit` of zero or less gives an empty list after the checks.
- The index is exact and linear. No dimension or model is chosen; the tests use made-up vectors and hashes.

## What is not searchable

- A record with no title and no text, and a record with no agenda item. **L323's real records carry neither, so they would not be found.**
- An item gets a similarity result only once an embedding is stored for it under the asked pair. A changed title or text keeps the old embedding; whoever computes embeddings must store it again.
- A record whose content hash changed is stored as another row, so old and new are both returned until L338. Each result carries `retrievedAt` and the source ID.

## Refresh state

Each result's record carries its `fetchEventId` (L333). Both search queries select it. The lookup uses this module's `RetrievalLog.kt`: `sourceKeyOfEvent(fetchEventId)`, then `sourceStatus(sourceKey, now, staleAfterSeconds)`, whose result has **`lastSuccessAt`** and `suspectEmptySince` (not `lastSuccess`, which is a method of `RetrievalLog`).

| case | result |
|---|---|
| no event id, or an id that names no event | `SourceUnknown` ("source unknown") |
| the source never succeeded | `Source` with `lastSuccessAt` null ("never") |
| otherwise | `Source` with that source's `lastSuccessAt` and `suspectEmptySince` |

No other source's time is ever used. One lookup is made for each distinct event in a call.

## Failure behavior

A refused input throws `IllegalArgumentException` naming the reason; a dimension disagreement throws its subclass `VectorDimensionMismatch`. A database error is thrown to the caller unchanged. No match, a query with no word and a pair with no embeddings give an empty list.

## Trade-offs

| choice | gain | cost |
|---|---|---|
| Version 1 edited in place | no migration code to write or test | test installs with an older schema are cleared or reinstalled |
| The index kept by triggers | no write path can forget it | unverified until a device run |
| Linear vector scan in Kotlin | no native library | time and memory grow with the number of embeddings |
| Terms only, no query syntax | no query can fail or change meaning | no phrase, prefix or exclusion search |
| A typed error on any length disagreement | a bad row is seen, never silently dropped | one bad row fails the whole query until it is removed |
| Old pairs kept until their record goes | a model change loses nothing at once | stale rows take space until cleanup (backlog) |

## Checks and evidence

| what | how | status |
|---|---|---|
| The search queries are valid SQLite; the pair filter, the typed errors, the index requirement, ranking, refusals and refresh states | `tests/test_search_model.py` (query text and delete order read from the Kotlin) | run: 32 passed, 0 skipped, 0 failed; skips with its reason where FTS4 is missing |
| A query of two or more words returns only the records that hold every word | `tests/test_search_model.py`, `test_every_word_must_match` | run: passed; skips with its reason where FTS4 is missing |
| The Kotlin query code over one pair: ranking, limit, typed errors, refusals and refresh states, the database substituted | `VectorSearchTest.kt` | passed on a computer: 11 tests, 0 failed, 0 skipped |
| Map, entities and delete lines agree; version 1 | `check_local_storage_spec.py`, unchanged | run: passed, on the module's own files, by `tests/test_check_local_storage_spec.py`, `test_landed_module_files_agree` |
| Compile, with the device tests | the `android-build` job, on every pull request into `dev` | the job builds both; this file records no run of the device tests |
| Room's triggers, the cascade, the delete order, a word among 1,000 records in under 1 s on a device | `RecordSearchTest.kt` | **NOT RUNNABLE** |
| The contracts types implemented word for word | none | not part of L332; a later Data ticket, which waits on L121's contracts commit |

**The model shows that the requirement can hold in SQLite, not that Room does it.** It has its own tables and triggers and its own copy of the word rule, the blob check and the ranking. The row's "Done when" is **not claimed**.

## Open inputs

- **OI-0:** the contracts text of `VectorIndex` and `StoredVector`.
- **OI-1:** Room's full-text behavior, at the first compile and run.
- **OI-2:** which ticket stores interest embeddings.
- **OI-3:** the embedding model and its dimension (L121).
- **OI-4:** is a linear scan acceptable?
- **OI-5:** does L121 want this index to supply `unranked_count`? Not built unless asked.
- **OI-6:** how the record that a `StoredVector` names maps to this database's rows: open.

## What to revisit as the system grows

The vector scan (an index structure or a native library); relevance rank and prefix search; paging; old versions (L338); a stale mark on results; removing embeddings when an item's text changes; cleanup of old pairs.
