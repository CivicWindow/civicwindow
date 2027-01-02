# normalization: connector output to stored records (L330, Phase A draft)

**Status:** draft. The Kotlin sources are written; this file records no build or test result for them. The module is registered in the build (`settings.gradle.kts` and `role-configs/data-platform.properties`) as an Android library that depends on `local-storage`; its build file is `build.gradle.kts`. **Owner:** Data Integration/Platform lead. It builds on `local-storage` as its retrieval-outcome design leaves it (`OUTCOMES_DESIGN.md`).

**Reading the sources.** "L327 v0.2" is `schemas/civic_record/civic_record.schema.json`. **[P]** marks a proposal made for this draft.

## Purpose

Convert one connector's result into stored records, keeping source ID, original link, retrieval time and a content hash, and record a failed or empty retrieval as such (row L330).

## Input

`ConnectorResult`, defined and owned by this module: `sourceKey` (the registry entry's `client`), `jurisdictionName`, `jurisdictionKind` (optional), `finishedAt`, `records`, `failureClass` (optional). A `ConnectorRecord` holds the L327 fields. **No connector produces it today:** the caller fills it from the registry entry, the connector's records and failure, and its own clock.

- `jurisdictionName` is a **check:** a record whose `municipality` differs is refused, reason `wrong_jurisdiction` (an entry covers one jurisdiction). It is not stored on the event.
- `jurisdictionKind` fills a record that carries none; a record's own value is kept.

## Data flow

```
ConnectorResult
   -> planNormalization()      (pure: validate, hash, choose outcome)
   -> Normalizer.normalize()
        -> LocalStorage.storeRetrieval(event, records)    (one transaction)
             event row, then each record not already held
        on failure -> RetrievalLog.recordOutcome(FAILED, storage_error)
```

## What is kept, and which outcome is recorded

Apply the rows in this order; the first that fits wins.

| # | connector's end | records | outcome, class |
|---|---|---|---|
| 1 | `bad_data`, `unexpected_shape`, `missing_field`, `duplicate_ids`, `order_violation`, or any class not in row 2 | none kept, none validated | `FAILED`, the connector's class |
| 2 | `timeout`, `network_error`, `incomplete_response`, `response_too_large`, `http_<3 digits>` | validated; the accepted ones kept | `FAILED`, the connector's class, even when every record is refused |
| 3 | no failure, no records | nothing | `EMPTY_SUCCESS` |
| 4 | no failure, records, all refused | nothing | `FAILED`, `all_rejected` |
| 5 | no failure, some accepted | the accepted ones | `SUCCESS` |

- `recordCount` is the number of records accepted from this result, newly stored or already held. `rejectedCount` is the number refused (row 1: 0).
- Stored rows are only added. A failure changes neither an earlier record nor the last success.
- Whether an `EMPTY_SUCCESS` is suspect is L333's computation.

## Validation

- The four required fields, then every present field against its L327 pattern, in the schema's order, applied to the whole value. Reasons: `missing_<field>`, `bad_<field>`, then `wrong_jurisdiction`. The first problem names the refusal.
- A `Rejection` holds the position, the source ID only when that ID is itself valid, and the reason. No other content.
- `official_page_link`, `body_name` and `meeting_date` have no column: they are validated, reported in `fieldsNotStored` and not stored.
- **Not verified:** whether `\s`, `\S` and `.` treat non-ASCII whitespace and line breaks alike in the schema's dialect, Android's regex engine and Python.

## Identity and the repeat

- **Identical** means the same `municipality`, `source_id` and content hash. It gives one stored record; the first `retrieved_at` and `fetchEventId` stay. A changed hash adds a record (versioning is L338's).
- The rule is inside `LocalStorageDao.storeRetrievalRows`, so it holds only for the `storeRetrieval` path. `storeRecord` still adds a row each time.
- A record with no content hash cannot be judged and is added [P]. This step always gives one.
- The source key is not part of the identity: two sources that give the same record share one row, with the first source's event [P].
- With a **supplied** hash, a record whose item fields changed but whose hash did not is taken as identical.
- There is no unique index; the check and the insert are in one transaction. No schema change: version 1.

## Titles

A title is part of the content hash, so the rule that makes it stands here. The caller applies it before a record reaches this step; this step checks a title and doesn't change it. **A change to either rule needs the agreement of the Data and AI/ML teams.** It changes the hash of every record whose title changes, and each of them is then stored a second time.

- **Cleaning, for every source (L373):** `cleanTitle` replaces each run of white space and line breaks (29 listed characters) with one space and removes one at either end. A title is missing when it is absent, empty after that, or holds half of a character pair. Given several texts, it takes the first that isn't missing.
- **Legistar (L372):** `legistarTitle` makes the title from the matter's `MatterName` and `MatterTitle`, each cleaned first. It is the name. If the name is missing, it is the matter's title. If the name is only a file number, it is the matter's title too, unless that is missing or itself only a file number: then the name stays. Only a file number means that the whole text is up to six letters A to Z, large or small, then perhaps a dot, perhaps a space, then five or more digits. With neither, the record is kept without a title.

**Nothing calls `legistarTitle` yet.** The Legistar connector doesn't carry the two fields, and the refresh module that will make the title isn't built.

## Content hash

A supplied hash is kept. Otherwise SHA-256 over `municipality`, `source_id`, `source_link`, `item_identifier`, `title`, `text`, in that order, each present field as `name=<UTF-8 byte length>:<bytes>` and a line feed. `retrieved_at`, `body_name`, `meeting_date`, `official_page_link` and `jurisdiction_kind` are excluded.

**It is a hash of selected stored fields, not of the source content,** which is what the L327 schema's description of `content_hash` says. The schema is not edited here (open input 1).

## Failure behavior

- A refused event or record (`FetchRefusedException`, for example a blank source key or a malformed `finishedAt`) reaches the caller unchanged; nothing is written.
- Any other failure of the joint write: no record is kept; a separate `FAILED` event of class `storage_error`, count 0, is recorded, and the result is `StorageFailed` with the error. The refused count is kept on that event [P].
- If that second write fails too, the first error reaches the caller.
- Cancellation is passed on, never recorded as a failure.

## Checks and evidence

| criterion | how | reach |
|---|---|---|
| Link and hash unchanged | `normalization_model.py`, its tests and fixtures; `NormalizerTest.kt` | the model, and the module's unit tests, which the CI job `android-unit-tests` runs |
| The two title rules | `TitleCleaningTest.kt` and `LegistarTitleTest.kt`, with made-up titles | the module's unit tests, which the CI job `android-unit-tests` runs |
| Identical inputs give one stored record | the same | the model, and the module's unit tests with a stand-in for the storage, which the CI job `android-unit-tests` runs; the Room query and transaction need a device and have no recorded run |
| Failed and empty stored differently; each table row holds | the same, `fixtures/normalization_cases.json` | the model, and the module's unit tests, which the CI job `android-unit-tests` runs: rows 1 and 2 with a stand-in for the storage, rows 3 to 5 at the planning step |
| Records and outcome written together or not at all | the same | the model, and the module's unit tests with a stand-in for the storage, which the CI job `android-unit-tests` runs; the Room transaction needs a device and has no recorded run |
| Version 1; existing checks pass | the module checks of `local-storage` | the CI job `python-checks` runs them, through the tests in `local-storage/tests` |

A model tests no SQL and no Kotlin. Two tests compare text: the patterns with the L327 schema and with `Normalizer.kt`. The row's "Done when" is **not claimed**.

## Trade-offs

| choice | gain | cost |
|---|---|---|
| A pure planning function, then one write | the outcome table is testable without a database | the whole result is held in memory |
| Insert-if-absent by a query, not a unique index | no schema change; `storeRecord` is unchanged | one query per record; nothing stops another path adding a duplicate |
| Drop everything on a data-shape failure | no record from a reply that failed its checks | good records in that reply are lost until the next retrieval |
| The module owns its input type | no connector is changed | each caller must map to it |

## Open inputs

1. May the step hash those fields when the source gives no hash, and who changes the schema's description?
2. Is the keep-or-drop split by failure class right?

## What to revisit as the system grows

A connector adapter that produces `ConnectorResult`; record versions (L338); an index for the identity query; the text patterns, if the schema changes.
