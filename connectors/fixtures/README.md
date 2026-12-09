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
| `legistar_connector_*.json` (eleven files) | Synthetic: written by hand for ticket L328. Copied from no source. Each is a case of reply shapes for the connector model: a page of matters, a short last page, a source that runs out before the number wanted, an empty first page, a timeout, HTTP 401, 403, 429 (then a page) and 500, a reply that is not JSON, and a repeated matter ID. Where a case has matter fields, they follow the assumed shape of the two Legistar fixtures above. No file has an `official_page_link` key. | The reference model's tests (`connectors/tests/test_legistar_connector_model.py`) |
| `../registry/legistar_registry_example.json` | Synthetic: written by hand for ticket L328. Copied from no source. One example registry entry with an invented client `examplecity` and the reserved host `example.invalid`. It is not an approved municipality. | The reference model's tests |
| `../registry/legistar_approved_municipalities.json` | Written by hand for ticket L328. Copied from no source. The list of approved municipalities, empty until ticket L326 fills it. It holds no record and no real source. | The approved-list test in the reference model's tests |
| `openstates_synthetic_jurisdictions.json` | Synthetic: written by hand for ticket L325. Copied from no source. The identifiers and the other state's name are made up. | The jurisdiction and session lookup in the offline tests |
| `openstates_synthetic_bill.json` | Synthetic: written by hand for ticket L325. Copied from no source. Field names follow the API's description; every value is made up. | The bill template in the offline tests |
| `openstates_synthetic_bulk_row.csv` | Synthetic: written by hand for ticket L325. Copied from no source. The column names are the real bulk file's header row; every value is made up. | The bulk row template in the offline tests |

The field names and the response shape of the Legistar fixtures are the script's assumptions. No saved page or observed response has verified them. Expected result: the script keeps only the municipality, the ID, the link it forms and the retrieval time. No normalization is tested.

The `legistar_connector_*.json` files are reply shapes, not recorded replies: no real reply was saved or read for them, and the matter fields in them are the same assumption as above. "Recorded fixtures" in the ticket's completion criteria is met only in this weaker sense (the PM's ruling OI-2 on L328). No field beyond `MatterId` is mapped from them.

The tests build unavailable, malformed and changed responses in the test code.
