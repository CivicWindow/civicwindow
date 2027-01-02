# local-storage: storage design (L329, Phase A draft)

**Status:** draft. The module's build file, and its settings and version catalog entries, landed with the build follow-up. The instrumented tests in `src/androidTest` have not been run on a device. **Owner:** Data Integration/Platform lead.

**Reading the sources.** "SDD line n" is `docs/design/SOFTWARE_DESIGN_DOCUMENT.md`. "L327 v0.2" is the civic record schema `schemas/civic_record/civic_record.schema.json`. **[P]** marks a proposal made for this draft: the SDD says the identifiers, keys, column types and relations are not settled (SDD lines 796 and 802), so each one is for the Android/Product and AI/ML leads to review.

## Purpose

Records and a user's choices must live on the device, and the user must be able to delete all of it (row L329). This module defines the first four local tables, from L333 the `fetch_event` table, and from L332 the search tables `agenda_item_fts` and `record_embedding` ([SEARCH_DESIGN.md](SEARCH_DESIGN.md)), and from L311 the `chosen_place` table, an interface to store and read them, and one call that deletes everything the app keeps. There is no CivicWindow server (SDD line 794).

## Requirements

| need | source |
|---|---|
| Store and read jurisdictions, interests and records | row L329 |
| One call that deletes everything the app keeps | row L329 |
| Records carry the official link and the source ID | row L327; L327 v0.2 |
| Work offline, on the device, in Room / SQLite | SDD line 794 |
| The first four tables: `jurisdiction`, `interest_profile`, `source_artifact`, `agenda_item` | ruling OI-4 |
| A fifth table, `fetch_event`: the outcome of each retrieval per source ([OUTCOMES_DESIGN.md](OUTCOMES_DESIGN.md)) | row L333 |
| Two search tables, `agenda_item_fts` (full-text index) and `record_embedding` (vectors), for offline search ([SEARCH_DESIGN.md](SEARCH_DESIGN.md)) | row L332; SDD line 804 |
| An eighth table, `chosen_place`: the places the user chose | issue #492 (L311) |
| Room schema version 1 with an exported schema, no migration code | ruling OI-5 |
| The module's build file, and its settings and catalog entries, landed with the build follow-up (BLD-1) | rulings OI-2 and OI-3; BLD-1 |

Constraints: Room 2.8.5 is the baseline and Room 3.0 is not proposed (ADR-0001 lines 52 and 56). Room's version catalog entry came with the build follow-up.

## Inputs and outputs

- **Inputs:** a `Jurisdiction` (name, optional kind), an `Interest` (kind, text) and a `StoredRecord` (the L327 v0.2 fields that have a column, below).
- **Outputs:** the same objects read back, an interest as a `StoredInterest` with its identifier, in the order of their row identifiers (jurisdictions and chosen places by name).
- **The caller maps** a connector's civic record to a `StoredRecord`. This module does not parse connector output.

## Contract versions

L327 civic record **v0.2**. L327's Phase A drafts are now **audited**. The schema this design reads is `schemas/civic_record/civic_record.schema.json`, sha256 `e038f6c2f322550087c07e8c97f0b4597fa7b3693064d4f09928ba440e9fe2b9`. The pin is the sha256 of the committed (LF) bytes of `schemas/civic_record/civic_record.schema.json` at the commit, not of a checkout that converts line endings to CRLF. A change to L327 after its audit means a revision of this design and of `column_map.json`.

## The tables

| table | columns | source |
|---|---|---|
| `jurisdiction` | `id` (Long, key, [P]); `name` (L327 `municipality`); `kind` (L327 `jurisdiction_kind`, optional) | SDD line 812; `kind` is a proposal there. A unique index on `name` is [P] |
| `interest_profile` | `id` ([P]); `interest_kind`; `interest_text` | SDD line 823. User data stored only on the device; not a connector field |
| `source_artifact` | `id` ([P]); `jurisdiction_id` (foreign key, [P]); `source_id` (L327, required); `source_url` (L327 `source_link`, required); `retrieved_at` (L327, required); `content_hash` (L327, optional); `fetch_event_id` (L333, optional, no declared foreign key, [P]) | SDD line 816 (source URL, content hash); SDD line 815 (retrieved at); SDD line 828 (fetch events yield artifacts); L327 v0.2 |
| `agenda_item` | `id` ([P]); `source_artifact_id` (foreign key); `item_identifier`, `title`, `text` (L327, all optional) | SDD line 819; the link to the artifact as evidence, SDD line 828 |
| `fetch_event` | `id` ([P]); `source_key`; `finished_at`; `outcome`; `failure_class` (optional); `record_count`; `rejected_count` (L333, [P]) | SDD line 815 (retrieved at, outcome, source health; "source health" has no column). See [OUTCOMES_DESIGN.md](OUTCOMES_DESIGN.md) |
| `agenda_item_fts` | `title`, `text`: a full-text index with `agenda_item` as its content table (L332, [P]) | SDD line 804. See [SEARCH_DESIGN.md](SEARCH_DESIGN.md) |
| `record_embedding` | `id` ([P]); `agenda_item_id` (foreign key, delete cascades); `model_sha256`, `companions_sha256` (both required, the pair); `dimension`; `vector` (L332, [P]) | SDD line 804. See [SEARCH_DESIGN.md](SEARCH_DESIGN.md) |
| `chosen_place` | `name` (key, [P]); `kind` (optional) (L311, [P]) | issue #492. User data stored only on the device; not a connector field |

Column types are [P]: text for strings and for the time and hash fields (the L327 patterns fix their text forms), a 64-bit integer for row identifiers, an integer for the two counts. **No column holds a match result, and the only model output held is L332's vectors in `record_embedding`**, which the matcher computes and stamps with its pair; the other model and match tables are not built (SDD lines 822 to 825).

### The L327 mapping

| L327 v0.2 property | required | column |
|---|---|---|
| `municipality` | yes | `jurisdiction.name` |
| `source_id` | yes | `source_artifact.source_id` |
| `source_link` | yes | `source_artifact.source_url` |
| `retrieved_at` | yes | `source_artifact.retrieved_at` |
| `content_hash` | no | `source_artifact.content_hash` |
| `jurisdiction_kind` | no | `jurisdiction.kind` |
| `item_identifier`, `title`, `text` | no | `agenda_item.item_identifier`, `title`, `text` |
| `official_page_link` | no | **none:** the SDD names no such column and L327 leaves it open for L328 (ruling OI-4) |
| `body_name` | no | **none:** it belongs to `government_body` (SDD line 813), a later table |
| `meeting_date` | no | **none:** it belongs to `meeting` (SDD line 818), a later table |

`StoredRecord` has no field for the three unmapped properties, so a value cannot be handed over and then lost without notice. When those tables arrive, this design is revised: until the first release the schema is edited in place at version 1, and after the first release it grows at the next Room version (the PM's ruling, `PM_RULINGS_data_schema_L361_roster.md` row 1). `column_map.json` is the machine-readable form of this section.

## The interface

`LocalStorage` (suspend functions): `storeJurisdiction`, `listJurisdictions`, `choosePlace`, `listChosenPlaces`, `storeInterest`, `listInterests`, `changeInterest`, `removeInterest`, `storeRecord`, `storeRetrieval`, `listRecords`, `filterRecords` ([FILTERS_DESIGN.md](FILTERS_DESIGN.md)), and **one** `deleteAll`. The retrieval log, `RetrievalLog`, and the rules of `storeRetrieval` are in [OUTCOMES_DESIGN.md](OUTCOMES_DESIGN.md).

- **A record** is one `source_artifact` row, plus one `agenda_item` row when any of `item_identifier`, `title` or `text` is present. The record's jurisdiction is found by name or created. **`storeRecord` is one transaction** (`LocalStorageDao.storeRecordRows`): the jurisdiction, the artifact row and the item row are all written or none is, and the find-or-create of the jurisdiction runs inside that transaction, so two stores cannot both create the same name. `storeJurisdiction` uses the same path (`storeJurisdictionRow`). The unique index on `jurisdiction.name` backs the "same name changes nothing" rule. A record read back carries `fetchEventId`, which is null when it was stored outside a retrieval.
- **A chosen place** is one `chosen_place` row (L311): the name and the kind that the caller hands over. `choosePlace` saves it, and choosing the same name again changes nothing, the kind included. `listChosenPlaces` gives the chosen places and no others, by name. A `jurisdiction` row says only that a place is known, from a record or from `storeJurisdiction`: it is not a choice, and a choice makes no `jurisdiction` row. A choice and the records of the place share the name; no foreign key joins them. Taking a choice back isn't built yet (see Open questions).
- **An interest** is one `interest_profile` row. Its identifier is the row's `id` as text: `storeInterest` returns it, and `listInterests` gives it with each interest. `changeInterest` replaces the kind and text of one interest and keeps the identifier; `removeInterest` deletes one interest and no other. Both return `false`, and change nothing, when no stored interest has the identifier. The key is `AUTOINCREMENT`, so an identifier isn't given to a second interest, also not after `deleteAll`. An interest whose kind or text breaks a rule of section 2 of the [interest profile contract](../../../contracts/interest_profile_contract.md) is refused before anything is written, on storing and on changing: `InterestRefusedException` names the rule and holds no part of the kind or the text.
- **`deleteAll`** runs one `DELETE FROM <table>` query for each of the eight tables in one transaction, children first (`record_embedding`, `agenda_item_fts`, `agenda_item`, `source_artifact`, `fetch_event`, `interest_profile`, `jurisdiction`, `chosen_place`). The two search tables come before `agenda_item` (L332): the vectors are its children, and the full-text table reads its content rows to remove an entry [GK]. **Rule:** every entity has a delete line. The offline check compares the two sets and fails when a table has none, so a table added later cannot be left out.
- **Opening the storage (L397).** `openLocalStorage(context)` opens the app's database file, `LocalDatabase.FILE_NAME`, and returns an `AppStorage`: `storage` (`LocalStorage`), `log` (`RetrievalLog`) and `search` (`RecordSearch`, [SEARCH_DESIGN.md](SEARCH_DESIGN.md)) over that one file. No type of Room stands in its signature, so a module that depends on this one needs no Room. Each call opens the file anew: the app calls it once, and its application object keeps the instance. The device test that closes the file and opens it again hasn't been run.

## Versioning

Room schema **version 1**, `exportSchema = true`, **no migration code** (ruling OI-5): version 1 has nothing to migrate from. The schema JSON is produced by a build; the folder it is written to (Room's `room.schemaLocation`) is named by the module's build file, and the JSON is committed as the build wrote it. Until the first release (packaging is L131), version 1 is edited in place, with no `fallbackToDestructiveMigration`; test devices are reinstalled. A later table or column raises the version and needs a migration after the first release; that is a new ticket (the PM's ruling, `PM_RULINGS_data_schema_L361_roster.md` row 1).

## Failure behavior

- Storing a record whose jurisdiction does not exist creates it. Storing an existing jurisdiction name again changes nothing.
- Foreign keys are enforced by Room; deleting a jurisdiction deletes its artifacts, and an artifact's items, by cascade. `deleteAll` does not depend on the cascade: it deletes each table itself.
- A database error is thrown to the caller unchanged; this module does not retry or hide it.
- **A repeated `storeRecord` adds another row (version 1); a repeat through `storeRetrieval` adds none (L330).** A second `storeRecord` of the same `source_id`, with the same or a different `content_hash`, adds another `source_artifact` row (and item row), and nothing removes the old one; L330 leaves `storeRecord` unchanged. Inside `storeRetrieval`, a record is stored only when no `source_artifact` row has the same jurisdiction, `source_id` and `content_hash` (`LocalStorageDao.storeRecordRowsIfAbsent`). A held record is left as it is, so its first `retrieved_at` and `fetch_event_id` stay; a record with no content hash cannot be judged and is always stored. A changed hash adds a row by either path. There is no `artifact_version` table and no uniqueness on `source_id` in version 1. Versioning when the hash changes (SDD line 808) is L338's (the conductor's ruling).
- **`listRecords` reads everything into memory.** It loads all jurisdictions, artifacts and items and joins them in Kotlin. That is a known version 1 limit for L332 and L334: a large local database will need a paged or query-side read, which is a later change.
- **`listRecords` skips an artifact whose jurisdiction row is missing.** It looks each artifact's jurisdiction up by identifier and leaves the artifact out when none is found, without an error. The foreign key and the cascade should keep this from happening; the skip is a guard, not a feature.
- **A repeated `storeInterest` adds another row (version 1).** Nothing makes an interest unique, so storing the same kind and text twice gives two rows.
- **A jurisdiction's kind is the first one stored.** `storeJurisdiction` and `storeRecordRows` find the jurisdiction by name and create it with the kind given at that time. A later record whose `jurisdictionKind` differs does not change the stored kind in version 1. A chosen place keeps its own kind, in `chosen_place`.

## Dependencies

AndroidX Room 2.8.5, the baseline. Room's runtime, its annotation processor (through KSP) and, for the instrumented tests, Room's testing artifact are declared by the module's build file. The other test libraries (AndroidX test, JUnit 4) are to come from the testing convention plugin that the module's base plugin applies. The build file declares the coroutines library as `api`, because `RetrievalLog.newestEvent` returns a `Flow`: a module that depends on this one gets that type with it. No version is written in this module.

## Checks and evidence

| what | how | status |
|---|---|---|
| The column map agrees with the L327 schema; every required property has a column or a reason | `check_local_storage_spec.py`, offline | Phase B, in the clone |
| Every table in the map has an `@Entity`; every mapped column is in its entity as text | the same check | Phase B |
| `deleteAll` names every entity table | the same check | Phase B |
| The database declares version 1 and `exportSchema = true` | the same check | Phase B |

**What a pass shows:** that the map, the L327 schema and the Kotlin text agree. **What it does not show:** that the Kotlin compiles, that Room accepts it, or that anything stores and reads back.

## What is tested and what isn't

**Not run by any seat** (they need Room on a device): the instrumented tests in `src/androidTest` (compiled, never run). The build compiles the module, runs Room's annotation processing and writes the schema JSON. Against the row's "Done when":

| row's criterion | state |
|---|---|
| Records, a jurisdiction selection and an interest can be stored and read back (R-1) | **NOT RUNNABLE** |
| Delete-all leaves every table empty (R-2) | **NOT RUNNABLE** (the offline check shows only that `deleteAll` names every table) |
| Tests create the database, store and read each item (R-3) | **NOT RUNNABLE** (the tests are written and compiled, never run) |
| A migration test opens a version 1 file (R-4) | **NOT RUNNABLE** (no migration code; the exported schema of version 1 is checked in, see R-5) |
| The schema JSON is committed (R-5) | **MET:** `schemas/org.civicwindow.data.localstorage.LocalDatabase/1.json` is checked in |

The row's "Done when" is **not met** as a whole: only R-5 is. The module builds in CI (the job `android-build`). R-1 to R-3 still need a device run, by hand, on a physical device (`docs/testing/TEST_STRATEGY.md` lines 16 and 63). R-4 has no migration code and no test.

## Trade-offs

| choice | gain | cost |
|---|---|---|
| Delete each table by its own query, not Room's clear-all call | the table list is plain text the offline check can read | a new table needs a new delete line; the check fails until it is added |
| `StoredRecord` has only fields with a column | no value is dropped without notice | the caller must handle `official_page_link`, `body_name` and `meeting_date` itself until their tables exist |
| Eight tables, not the SDD's full set (ruling OI-4's four, L333's `fetch_event`, L332's two search tables, and L311's `chosen_place`) | a small first step | matches, versions and bodies need later tickets and migrations |
| A chosen place has a table of its own (L311) | the kind handed over is kept, also when a record came first, and a record never makes a choice | the name of a place can stand in two tables |
| The Python check sits with the module (the first placement) | it can be run by the seat that owns the module | `TEST_STRATEGY.md` line 30 puts Python tests elsewhere; the code-owner review decides |

## Open questions

These are proposals for review, not decisions.

1. **Taking a chosen place back (#492):** whether the records of the place stay or go, and, if they stay, whether the lists and the search still show them. The project owner decides.
2. **Duplicates:** for version 1 a repeated `storeRecord` adds another artifact row; through `storeRetrieval` (L330) an identical record, the same jurisdiction, `source_id` and content hash, is stored once. Versioning is L338's (the conductor's ruling).
3. **Identifiers and types:** row keys are 64-bit integers, and the foreign keys and column types are proposals; **unsettled** (SDD line 802), accepted for version 1 by the conductor.
4. **The test folder** `src/androidTest/kotlin` is the planner's guess from `TEST_STRATEGY.md` line 28; kept ([P]).

## What to revisit as the system grows

The remaining SDD tables; a migration path from version 1 at the first release; whether `deleteAll`'s clearing of the full-text table before `agenda_item` leaves the index sound once Room's delete trigger also fires (an open item, [SEARCH_DESIGN.md](SEARCH_DESIGN.md)); and the module manifest: the module's build file sets the namespace, `org.civicwindow.data.localstorage`, and the module builds without a manifest file ([FILTERS_DESIGN.md](FILTERS_DESIGN.md)).
