# local-storage: retrieval outcomes (L333, Phase A draft)

**Status:** draft. The Kotlin sources are written; this file records no build or test result for them. The module is registered in the build (`settings.gradle.kts` and `role-configs/data-platform.properties`) as an Android library; its build file is `build.gradle.kts`. **Owner:** Data Integration/Platform lead. This builds on `STORAGE_DESIGN.md` (L329) and `FILTERS_DESIGN.md` (L340).

**Reading the sources.** "SDD line n" is `docs/design/SOFTWARE_DESIGN_DOCUMENT.md`. **[P]** marks a proposal made for this draft.

## Purpose

Store, for every source, the time and outcome of each retrieval and the last success, keeping a failed fetch, an empty successful result, stale data and a missing model distinct (row L333; SDD line 87).

## Schema

Version 1 is **edited in place** until the first release, with no migration and **no `fallbackToDestructiveMigration`** (the PM's ruling, `PM_RULINGS_data_schema_L361_roster.md` row 1). A database file made by the earlier version 1 text would not open [P; not run]; no release has shipped one, and test devices are reinstalled.

- New table `fetch_event` (SDD line 815): `id`, `source_key`, `finished_at` (`YYYY-MM-DDThh:mm:ssZ`), `outcome`, `failure_class` (optional), `record_count`, `rejected_count`.
- New column `source_artifact.fetch_event_id`: optional, indexed, no declared foreign key [P]. It keeps SDD line 828's link: fetch events yield artifacts.
- **`source_key` is the registry entry's `client` value.** Values are unique across sources. A connector whose entry has no `client` key yet must gain one.
- "Source health" (SDD line 815) has no stated values and no column.

## Outcomes and counts

| outcome | `failure_class` | `record_count` | `rejected_count` |
|---|---|---|---|
| `SUCCESS` | none | above 0 | 0 or more |
| `EMPTY_SUCCESS` | none | 0 | 0 |
| `FAILED` | required, not blank | 0 or more | 0 or more |
| `MISSING_MODEL` | none | 0 | 0 |

Any other combination is refused by name (`FetchRule`), and nothing is written. The first rule that fails is named: blank source key, bad time, negative count, then the outcome's own rules.

### The counts are tied to the records

| call | rule | refusal |
|---|---|---|
| `recordOutcome(event)` | the event has no records: `recordCount` is 0. So a `SUCCESS` can never be written here | `RECORDS_REQUIRE_STORE_RETRIEVAL` |
| `storeRetrieval(event, records)` | `recordCount` equals the number of records; no record carries a `fetchEventId` | `RECORD_COUNT_MISMATCH`, `CALLER_SET_FETCH_EVENT_ID` |
| `storeRecord(record)` | the record carries no `fetchEventId`: only the module assigns one | `CALLER_SET_FETCH_EVENT_ID` |

A record read back and stored again must first drop its identifier (`copy(fetchEventId = null)`). `rejected_count` counts records the caller refused; they are not in the list.

## Last success, the suspect empty answer, stale

- Events are read oldest first: `finished_at`, then `id`.
- **Last attempt** is the newest event that is not `MISSING_MODEL`.
- An `EMPTY_SUCCESS` is **suspect** when an earlier event of the same source has `record_count` above 0 (a `FAILED` event with records counts too).
- A suspect empty answer is stored as `EMPTY_SUCCESS`, **does not move the last success**, and sets `suspectEmptySince` to the first suspect time since the last `SUCCESS`. A later `SUCCESS` clears it.
- An `EMPTY_SUCCESS` from a source that never gave a record is not suspect and moves the last success.
- `FAILED` never moves it. **Last success** is the newest `SUCCESS` or non-suspect `EMPTY_SUCCESS`, per source.
- `MISSING_MODEL` is not a retrieval attempt. `modelMissingSince` is the newest such time that is not older than the last attempt.
- **Freshness** is computed from the last success, `now` and a threshold the caller gives: `NEVER_SUCCEEDED`; `STALE` when **more than** the threshold has passed; otherwise `FRESH`, so exactly the threshold is fresh [P]. A negative threshold is refused.
- A listing cut short by an empty page after records within one retrieval reads as `SUCCESS`; nothing in the reply can tell it apart. Not solved here.

## The interface

`RetrievalLog` (suspend functions): `recordOutcome`, `sourceStatus(sourceKey, now, staleAfterSeconds)`, `listSourceStatuses(now, staleAfterSeconds)`, `newestEvent()`, `lastSuccess(sourceKey)`, `listOutcomes(sourceKey)`, `sourceKeyOfEvent(fetchEventId)`. `LocalStorage` gains `storeRetrieval(event, records)`. `RoomLocalStorage` implements both and takes a third constructor parameter, the `FetchEventDao`.

- **All sources in one call (L397):** `listSourceStatuses` gives a `SourceStatus` for each source that has an event in the log, by the rules of `sourceStatus`, in the order of the keys. A source that was never asked isn't in it, and an empty log gives an empty list.
- **When to ask again (L397):** `newestEvent` is a flow. It gives the number of the newest event, or null while the log is empty: once at the start, and again after each new event. It gives nothing when a status only grows old: a screen that stays open asks again with the time of that moment.
- **A record's source is reached from the record:** `StoredRecord.fetchEventId`, passed to `sourceKeyOfEvent`. A null identifier or no such event means the source is unknown. No artifact identifier is exposed.
- **Both read paths return it:** `listRecords` and `filterRecords`.
- **One transaction** (`LocalStorageDao.storeRetrievalRows`): the event first, then each record with its identifier; all rows are written or none is. A later ticket may change the record insert inside it.
- **`deleteAll`** also deletes `fetch_event`.

## Checks and evidence

| criterion | how | reach |
|---|---|---|
| Each outcome, the suspect state and stale are distinct; refused combinations | `retrieval_outcome_model.py` and its tests; `RetrievalLogTest.kt` | model only. The Kotlin test needs a device, and this file records no run of it |
| Last success per source; a failure, a missing model and a suspect empty answer don't move it; earlier records unchanged | the same | model only |
| A record's source is reachable from both read paths | the same; `RecordFilterTest.kt` | model only; the Kotlin is text |
| Version 1; both checkers pass; `deleteAll` names `fetch_event` | `check_local_storage_spec.py`, `check_filter_spec.py` and their tests | Phase B |
| The status of all sources in one call; a stale source among them; an empty log | `SourceStatusTest.kt`, with a stand-in for the DAO | the Kotlin rules. No SQL |
| A repeated number comes once from `newestEvent` | `SourceStatusTest.kt`, with a stand-in for the DAO | the Kotlin line. No SQL |
| A new value after a stored event | `LocalStorageTest.kt`, a device test | nothing yet: it hasn't been run |

**A model tests no SQL and no Kotlin.** One test compares the enum names in `RetrievalLog.kt` with the model's, as text. The row's "Done when" is **not claimed**.

## Trade-offs

| choice | gain | cost |
|---|---|---|
| Version 1 in place | follows the ruling; no migration that cannot be run | a pre-release file from the older text would not open |
| A suspect empty answer keeps the last success | a dead source does not look fresh | a source that truly emptied stays marked |
| An event identifier on the record, not an artifact identifier | one lookup for every read path | callers hold an opaque number |
| A caller's `fetchEventId` is refused, not ignored | no value is dropped without notice | a copied record must drop it first |
| Status is computed in Kotlin from all of a source's events | one set of rules, the same as the model's | the events are all loaded, and nothing prunes them |

## Open questions

1. Is a computed stale state enough, and who sets the threshold?
2. Is it right that a suspect empty answer does not move the last success?
3. "Source health" has no values; it is left out.

## What to revisit as the system grows

Pruning or summarising old events; the version and migration rule from the first release.
