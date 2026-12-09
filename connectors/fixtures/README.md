# Connector fixtures

**Status:** Synthetic fixtures for the Legistar validation script, and the synthetic civic record examples listed below (they are kept under `schemas/civic_record/examples/`). No sample from a real source is here.

Use licensed, scrubbed samples with provenance and expected normalization results. Cover unavailable, malformed and changed upstream records.

## Provenance

| File | Provenance | Used for |
|---|---|---|
| `legistar_synthetic_bodies.json` | Synthetic: written by hand for ticket L323. Copied from no source. | The probe response in the offline tests |
| `legistar_synthetic_matters.json` | Synthetic: written by hand for ticket L323. Copied from no source. | The record template for the offline tests |
| `../../schemas/civic_record/examples/civic_record_valid_api_source.json` | Synthetic: written by hand for ticket L327. Copied from no source. Observed in L323's real records: the four field names `municipality`, `source_id`, `source_link` and `retrieved_at`, and their value forms (numeric text ID, an API record address, a UTC time to the second). Synthetic: every value, including the host `example.invalid`. No other field is present. | Example (1), the API source kind, in the civic record checker's tests |
| `../../schemas/civic_record/examples/civic_record_valid_document_source.json` | Synthetic: written by hand for ticket L327. Copied from no source. Nothing in it was observed in a real record: no L323 record has a jurisdiction kind, body, meeting date, item identifier, title, text or content hash. The document source kind (L324) has no result yet. | Example (2), the document source kind, in the civic record checker's tests |
| `../../schemas/civic_record/examples/civic_record_invalid_*.json` (eight files) | Synthetic: written by hand for ticket L327, each a valid example with one defect, named in the file name (a missing required field, a link that is not HTTPS, an empty source ID, a retrieval time that is not UTC, an unknown field). Copied from no source. | Records the checker must reject |
| `openstates_synthetic_jurisdictions.json` | Synthetic: written by hand for ticket L325. Copied from no source. The identifiers and the other state's name are made up. | The jurisdiction and session lookup in the offline tests |
| `openstates_synthetic_bill.json` | Synthetic: written by hand for ticket L325. Copied from no source. Field names follow the API's description; every value is made up. | The bill template in the offline tests |
| `openstates_synthetic_bulk_row.csv` | Synthetic: written by hand for ticket L325. Copied from no source. The column names are the real bulk file's header row; every value is made up. | The bulk row template in the offline tests |

The field names and the response shape of the Legistar fixtures are the script's assumptions. No saved page or observed response has verified them. Expected result: the script keeps only the municipality, the ID, the link it forms and the retrieval time. No normalization is tested.

The tests build unavailable, malformed and changed responses in the test code.
