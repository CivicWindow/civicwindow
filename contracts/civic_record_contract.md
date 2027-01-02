# Civic record contract (specification, v0.2)

**Status:** Approved as v0.2. The Android/Product lead and the AI/ML lead each reviewed v0.2 at `dev` fd80fee38723eb8614b921fcaff68a3013ac504a (both reviews are on #470). The Android/Product lead set three conditions; "What reaches the screens today" below meets them.

**Author:** Data Integration/Platform. **Required reviewers:** the Android/Product and AI/ML leads (`docs/operations/OWNERSHIP_AND_COVERAGE.md` line 13). No person is named here.

**Version:** v0.2, the last path part of the schema's `$id` (`schemas/civic_record/civic_record.schema.json`). The schema holds the field rules; this file holds the behavior around them. Evidence marks: a statement with a source line comes from it; **[P]** is the drafter's proposal, not a source.

**Limit of the evidence.** Real records were seen from two sources: the Legistar Web API, in ticket L323, and Open States, in ticket L325. A passing check against this contract's examples shows behavior against made-up records only. It shows nothing about any real source. The second connector kind (a document source, L324) has results (`docs/data/AGENDA_SOURCE_TERMS.md`), but its example is synthetic.

## What a civic record is

One record handed on by a connector, one civic item (a matter or an agenda item) with the identity and the evidence needed to trace it back to its source. The row's field list is: source URL, retrieval time, content hash, jurisdiction, body, meeting date, item identifier, title and text (`DATA_WORK_MAP.csv` row L327).

## The link rule

**Official links and source IDs always travel with the record** (row L327; SDD line 316: "without losing the original official link or source identifiers").

| Part | Rule | Source |
|---|---|---|
| Source ID (`source_id`) | Required, non-empty text with no whitespace | row L327; SDD line 316 |
| API link (`source_link`), the row's source URL | Required, HTTPS | row L327; ruling OI-4 |
| Official page (`official_page_link`) | **Optional and open for L328.** When present, HTTPS. A consumer must not assume it exists | ruling OI-4; SDD lines 192-193 and 483 |

L323's link is an API record address, not a public web page: the link for ID 556 returned the same matter (`docs/data/LEGISTAR_SOURCE_TERMS.md` line 42 at `12aff933`). So the link rule is met for what exists: the API link and the source ID. Where A8 asks for "official link" (SDD lines 192-193) and where the version-history use case has the user follow it (SDD line 483), the API link does not satisfy them; the open official-page field is where L328 will.

## Input behavior (what a producer hands over)

- A producer hands over one JSON object per record that passes `schemas/civic_record/civic_record.schema.json`.
- **Required:** `municipality`, `source_id`, `source_link`, `retrieved_at`. These are exactly the four fields L323 stored per matter (`validate_legistar.py:332-338` at `12aff933`), so a record from L323's source passes with its four fields.
- **Optional:** `official_page_link`, `content_hash`, `jurisdiction_kind`, `body_name`, `meeting_date`, `item_identifier`, `title`, `text`. L323's records carry none of them, by design (`validate_legistar.py:332-338`; terms entry line 86).
- A producer sets `retrieved_at` after the reply is received, in UTC to the second (L323 did: `validate_legistar.py:118-120, 316`). **A request's own time is not `retrieved_at`.**
- Source text goes in `text` and `title` unchanged in meaning. Model output does not go in a civic record (SDD lines 192-193 keep source text apart from model inference) [P: no model field is defined here].

## Output behavior (what a consumer receives)

- A consumer receives the same object, unchanged, after the producer's check passes. Nothing in this contract adds a field.
- A consumer reads a field only if the schema lists it. A name not in the schema never appears: `additionalProperties` is false.
- A consumer treats every optional field as possibly absent.

## What reaches the screens today

- **No record has a text, an official link, an official body or a meeting date today.** The city records hold the four required fields only (`LegistarRecord.kt`). The state connector's mapping has no text, body or meeting date, and it never writes `official_page_link` (`modules/data/state-legislative/CONNECTOR_DESIGN.md`, section 4).
- **Official link:** the API link doesn't stand in for it ("The link rule" above). The storage has no column for the official link: `official_page_link` is checked and then not stored (`modules/data/normalization/NORMALIZATION_DESIGN.md`, `modules/data/local-storage/STORAGE_DESIGN.md`). So a screen can't show it even where a source gives one. What screen 5 does when a record has no official link is to be settled on #70.
- **Official body and meeting date:** both belong on the screens (SDD lines 192, 193 and 683). The storage has no column for them: `body_name` and `meeting_date` are checked and then not stored (`modules/data/normalization/NORMALIZATION_DESIGN.md`, `modules/data/local-storage/STORAGE_DESIGN.md`). The ticket for that code is #495, which covers the official link too.
- **Dates are checked for their form only,** `meeting_date` and `retrieved_at` alike. So 2026-02-31 passes (`connectors/check_civic_record.py`, `Normalizer.kt`).
- **`content_hash`** is the value the source gives. When it gives none, the normalization step computes one over selected fields of the record, "not of the source content" (`NORMALIZATION_DESIGN.md`, "Content hash"). The Evidence Pack writes the value out (the Android/Product review on #470).
- **A screen is to read the stored record,** not the object a producer hands over. "Output behavior" above is about that hand-over.

## Nullability

- Required fields are present and never null.
- An optional field is **absent or holds a value of its type. `null` is invalid.** A producer leaves a field out rather than sending null or an empty text.
- Empty text is invalid for `municipality`, `source_id`, `source_link`, `title` and the other text fields (each pattern needs a non-space first character). `text` needs at least one non-space character.

## Errors

The checker (`connectors/check_civic_record.py`) names each failure; none is a silent pass.

| Name | Meaning |
|---|---|
| `missing_required` | A required field is absent. A record without its source link fails here |
| `unknown_field` | A name not in the schema |
| `wrong_type` | A value of the wrong type, `null` included, or a record that is not an object |
| `pattern_mismatch` | A value that breaks its pattern: a link not on HTTPS, an empty source ID, a time not in UTC, a bad hash or date |
| `not_in_enum` | A value outside a listed set (no field uses one in v0.2) |
| `schema_keyword_not_supported` | The schema uses a keyword the checker doesn't support, so the two can't drift apart |
| `schema_not_valid` | A supported keyword with an unusable value |
| `schema_version_missing` | `$id` has no version as its last path part |
| `file_missing`, `file_unreadable`, `not_json` | A file could not be used. It is never counted as a pass |

A consumer that receives a record failing the check rejects it and records the named reason [P: the record's handling after rejection is the consumer's design, not set here].

## Versioning

- Declared version: v0.2. Known producers: connectors under Data Integration/Platform (L323's Legistar source was seen with all four required fields; real Open States bills were seen in L325). Known consumers: the tickets the row says L327 blocks: L114, L231, L328, L329 and L330 (`DATA_WORK_MAP.csv`, row L327), and the two reviewing leads' roles. **The two reviews on #470 ask for no further field in v0.2; the field list is the row's only.**
- Adding an optional field raises the minor number [P]. Any other change is breaking: it needs affected-role review, an ADR and an adoption plan (`governance/SCHEMA_VERSIONING.md` line 5).
- Publishing this as a role candidate does not make it authoritative (`governance/SCHEMA_VERSIONING.md` line 7).

## Evidence provenance

- Every field in the schema says its source: the row, an SDD line, an L323 record, or "unsettled" (SDD line 802: the identifiers, keys, column types, jurisdiction kind and match status are not yet settled).
- **Observed in L323's real records:** the four required fields only. **Not observed:** content hash, body, meeting date, title, text, official page. L323 hashed whole saved pages and each retrieval's file, **not each record's content** (`sources.json`; A-003 check 5), so no L323 evidence supports the content hash field or its algorithm. SHA-256 is a proposal [P].
- `retrieved_at` in L323 was read after the reply and is right. The request times recorded elsewhere in L323's run files ran early by the pause (A-003 F-1; fixed in the script by L358 (fix/L358-legistar-request-times), not in L323's committed records). This contract does not record request times.
- The jurisdiction kind and match status are proposals in the SDD (line 796). `jurisdiction_kind` is free text until agreed.

## Offline behavior

- The checker and the examples need no network and no stored credential. The checker reads files and writes none.
- A record that passed the check is a local fact: it stays valid and readable with no connection (SDD A4, line 180: records can be searched and opened offline). Whether `source_link` can be followed needs a network and is not checked.
- A failed or empty retrieval is not a civic record (SDD A13, line 207: a failed fetch must not look like success) [P: retrieval status is outside this record; the retrieval event is a separate item in the SDD, `fetch_event`, line 815].

## Not in this contract

Kotlin types (BL-PRJ-007); the official page's source and form (L328); the document source's real shape (L324); storage keys, column types and migrations (SDD lines 796 and 802); any consumer's handling.
