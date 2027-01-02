# Interface record: civic record

**Status:** Approved as v0.2, the same as the contract: see the status line of `contracts/civic_record_contract.md`. Evidence marks: a source line is cited; **[P]** is the drafter's proposal. The behavior is in `contracts/civic_record_contract.md`; the fields are in `schemas/civic_record/civic_record.schema.json`. Every example is synthetic and shows nothing about a real source.

This record has the parts `docs/api-contracts/README.md` line 5 lists.

| Part | Content |
|---|---|
| **Producer** | Connectors under Data Integration/Platform (`connectors/`, `modules/data/`). Real records were seen from two sources: the Legistar Web API (L323) and Open States (L325). Author: Data Integration/Platform |
| **Consumers** | The tickets the row says L327 blocks: L114, L231, L328, L329 and L330 (`DATA_WORK_MAP.csv`, row L327). Required reviewers: the Android/Product and AI/ML leads (`docs/operations/OWNERSHIP_AND_COVERAGE.md` line 13). The two reviews on #470 ask for no field beyond the row's list for v0.2 |
| **Version** | v0.2: the last path part of the schema's `$id`. A change that adds an optional field raises the minor number [P]; anything else is breaking (`governance/SCHEMA_VERSIONING.md` line 5) |
| **Sample valid payloads** | `schemas/civic_record/examples/civic_record_valid_api_source.json` (API source, the four fields L323 stored), `civic_record_valid_document_source.json` (document source, all fields; synthetic, though L324 now has results) and `civic_record_valid_item_identifier_space.json` (an item identifier with one inner space) |
| **Sample invalid payloads** | `civic_record_invalid_*.json`, nine files: missing source link, missing source ID, missing retrieval time, missing municipality, link not HTTPS, empty source ID, retrieval time not UTC, unknown field, item identifier with a repeated space. Each has one defect |
| **Error behavior** | The checker names every failure: `missing_required`, `unknown_field`, `wrong_type`, `pattern_mismatch`, `not_in_enum`, `schema_keyword_not_supported`, `schema_not_valid`, `schema_version_missing`, `file_missing`, `file_unreadable`, `not_json`. A file or schema that cannot be used is never a pass. See the contract's "Errors" |
| **Local and offline behavior** | The check needs no network. A record that passed stays valid offline. Following `source_link` needs a network and isn't checked. See the contract's "Offline behavior" |
| **Provenance** | Each schema field cites the row, an SDD line, an L323 record or "unsettled". Observed in L323's real records: `municipality`, `source_id`, `source_link`, `retrieved_at`. Not observed: content hash (L323 hashed pages and files, not records), body, meeting date, title, text, official page |
| **Compatibility** | v0.2: item_identifier now admits single inner spaces; every v0.1-valid record stays valid. A v0.1 validator refuses a value with a space. A consumer may rely on the four required fields and must treat every other field as possibly absent |
| **Fixtures** | `schemas/civic_record/examples/`, listed with their provenance in `connectors/fixtures/README.md` |
| **Acceptance checks** | `connectors/check_civic_record.py` passes all three valid examples, rejects a record without a source URL, rejects each other invalid example for its one named reason, and passes a record with only the four L323 fields (`connectors/tests/test_check_civic_record.py`) |

## The link rule

Official links and source IDs always travel with the record (row L327). The source ID and the **API link** are required. The **official page** is optional and open for L328 (ruling OI-4): L323's link is an API record address, not a public page (`docs/data/LEGISTAR_SOURCE_TERMS.md` line 42 at `12aff933`), so it doesn't satisfy A8's "official link" (SDD lines 192-193).

## Open items

- Content hash algorithm and the jurisdiction kind's values are unsettled (SDD line 802).
- The official page's source and form: L328.
- The document source's real shape. L324 has results (`docs/data/AGENDA_SOURCE_TERMS.md`), but example (2) is still synthetic, so the schema should be rechecked against those results.
- Kotlin contract types: BL-PRJ-007.
- Approval: the Android/Product and AI/ML leads, on the pull request (row L327, "Verified by"). For v0.2 it is given, on #470: see the status line of `contracts/civic_record_contract.md`.
