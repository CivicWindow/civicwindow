# ADR-0011: Item identifier allows single inner spaces

- Status: Accepted
- Date: 2027-01-01
- Decision-makers: Data Integration/Platform lead, Android/Product lead, AI/ML lead
- Owner: Data Integration/Platform lead (see [ownership and coverage](../operations/OWNERSHIP_AND_COVERAGE.md))
- Supersedes: none
- Superseded by: none

## Context and problem statement

Version v0.1 of the civic record schema (`schemas/civic_record/civic_record.schema.json`) lets `item_identifier` hold no whitespace. Identifiers from the Open States source hold a space, for example `AB 1` (`docs/data/L325_run/20261209T165752Z/sample_comparison.json`), so the state-legislative connector stops the run on them.

The connector repairs nothing: nothing is stripped, and an identifier it can't accept ends the run (`modules/data/state-legislative/CONNECTOR_DESIGN.md`). How should a real identifier with a space be kept?

## Considered options

1. **Let the pattern take single inner spaces:** `^\S+( \S+)*$`, for `item_identifier` only. The source's text is kept, and the content hash is over what the source says.
2. **Remove the space** (`AB1`). This repairs source data. The stored identifier would differ from the official one, and the hash would no longer be over the source's text.
3. **Add a display field:** `item_identifier` without spaces, and the original in a new optional field. This adds a field and a mapping rule, and still needs a repair rule for the first field.

For the version number, v0.2 (the schema is a draft) or v1.0.

## Decision outcome

Option 1, with version v0.2.

- `item_identifier` may hold single U+0020 spaces between parts that hold no whitespace.
- A leading, trailing or doubled space, and any other whitespace character, is still refused.
- `source_id` doesn't change.
- The value is stored and hashed as the source gives it.

## Consequences

- Good: identifiers such as `AB 1` are accepted and kept exactly, by both connector paths and both normalizers.
- Good: no new field, column or schema keyword.
- Bad: this is a breaking change. A v0.1 validator refuses `AB 1`.
- Bad: each consumer named in `contracts/civic_record_contract.md` must update its recorded schema version, through its own reviewed work (`governance/SCHEMA_VERSIONING.md`). No consumer's needs are stated in a source read for this record. Adoption: Data Integration/Platform has moved the schema, the civic record contract, the Open States connector, normalization and local storage to v0.2, Android/Product records no version and reads no civic record today, and AI/ML records no version and reads no item identifier, so neither has a version to update.
- Bad: the Kotlin pattern text differs from the Python one, because the two engines read `\S` differently. A test keeps the two in step on Python's engine only.
- Migration: no committed data file holds a civic record with an item identifier, so none is migrated. Unknown for records on a device or in a local store outside the repository.
- Coexistence: none. v0.1 is retired when the change merges.
- Search: unchanged. `item_identifier` is not in the full-text index.

## Affected modules and contracts

- `schemas/civic_record/civic_record.schema.json` and two new files in `schemas/civic_record/examples/`
- `contracts/civic_record_contract.md` and `docs/api-contracts/civic_record.md`
- `connectors/tests/test_check_civic_record.py` and `connectors/fixtures/README.md`
- `modules/data/normalization/`: `normalization_model.py`, `Normalizer.kt`, the hash vectors and their tests
- `modules/data/state-legislative/`: `open_states_model.py`, `OpenStatesMapper.kt`, `OpenStatesErrors.kt`, `CONNECTOR_DESIGN.md` and their tests
- `modules/data/local-storage/`: `STORAGE_DESIGN.md` and `column_map.json` (the schema's hash and version). No column changes
- `docs/adr/README.md`

## Enforcement

- The checker, `connectors/check_civic_record.py`, applies the schema's pattern. Its tests hold a valid and an invalid example, and a value that ends in a line feed.
- Both normalizers, `normalization_model.py` and `Normalizer.kt`, refuse a value their pattern does not take (`bad_item_identifier`). Their tests include `itemIdentifierAllowsOnlySingleInnerSpaces` and `itemIdentifierLongSingleSpacedIsAccepted` on the Kotlin side, and a test that the Kotlin text and the Python text accept the same values.
- Both connector mappers, `open_states_model.py` and `OpenStatesMapper.kt`, stop the run with `identifier_whitespace`. Their tests check that the API path and the bulk path give the same identifier and the same content hash for `AB 1`.
- A content hash vector for `AB 1` pins the bytes that are hashed, and a test checks that `AB 1` and `AB1` hash differently.

## More information

- Hash rule: `modules/data/normalization/NORMALIZATION_DESIGN.md`.
- Versioning rule: `governance/SCHEMA_VERSIONING.md`.
- Not verified: how Android's regular-expression engine reads the patterns, including the Kotlin character class that spells out the complement of Python's `\s`. Host tests run on a JVM and show nothing about a device.
