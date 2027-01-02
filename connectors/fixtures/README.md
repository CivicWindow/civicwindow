# Connector fixtures

**Status:** Synthetic fixtures for the Legistar validation script, and the synthetic civic record examples listed below (they are kept under `schemas/civic_record/examples/`). No sample from a real source is here.

Use licensed, scrubbed samples with provenance and expected normalization results. Cover unavailable, malformed and changed upstream records.

## Provenance

| File | Provenance | Used for |
|---|---|---|
| `legistar_synthetic_bodies.json` | Synthetic: written by hand for ticket L323. Copied from no source. | The probe response in the offline tests |
| `legistar_synthetic_matters.json` | Synthetic: written by hand for ticket L323. Copied from no source. | The record template for the offline tests |
| `../../schemas/civic_record/examples/civic_record_valid_api_source.json` | Synthetic: written by hand for ticket L327. Copied from no source. Observed in L323's real records: the four field names `municipality`, `source_id`, `source_link` and `retrieved_at`, and their value forms (numeric text ID, an API record address, a UTC time to the second). Synthetic: every value, including the host `example.invalid`. No other field is present. | Example (1), the API source kind, in the civic record checker's tests |
| `../../schemas/civic_record/examples/civic_record_valid_document_source.json` | Synthetic: written by hand for ticket L327. Copied from no source. Nothing in it was observed in a real record: no L323 record has a jurisdiction kind, body, meeting date, item identifier, title, text or content hash. The document source kind (L324) has results: two runs on 2026-12-10 each counted 20 agendas, and 20 of 20 texts were readable when read beside their originals (`docs/data/AGENDA_SOURCE_TERMS.md`). This example was copied from none of them. | Example (2), the document source kind, in the civic record checker's tests |
| `../../schemas/civic_record/examples/civic_record_valid_item_identifier_space.json` | Synthetic: written by hand for the item identifier change (ADR 0011). Copied from no source. An item identifier with one inner space. | Example (3), an item identifier with a space, in the civic record checker's tests |
| `../../schemas/civic_record/examples/civic_record_invalid_*.json` (nine files) | Synthetic: written by hand for ticket L327, except `civic_record_invalid_item_identifier_space.json`, written by hand for the item identifier change (ADR 0011). Each is a valid example with one defect, named in the file name (a missing required field, a link that is not HTTPS, an empty source ID, a retrieval time that is not UTC, an unknown field, a repeated space in an item identifier). Copied from no source. | Records the checker must reject |
| `legistar_connector_*.json` (eleven files) | Synthetic: written by hand for ticket L328. Copied from no source. Each is a case of reply shapes for the connector model: a page of matters, a short last page, a source that runs out before the number wanted, an empty first page, a timeout, HTTP 401, 403, 429 (then a page) and 500, a reply that is not JSON, and a repeated matter ID. Where a case has matter fields, they follow the assumed shape of the two Legistar fixtures above. No file has an `official_page_link` key. | The reference model's tests (`connectors/tests/test_legistar_connector_model.py`) |
| `../registry/legistar_registry_example.json` | Synthetic: written by hand for ticket L328. Copied from no source. One example registry entry with an invented client `examplecity` and the reserved host `example.invalid`. It is not an approved municipality. | The reference model's tests |
| `../registry/legistar_approved_municipalities.json` | Written by hand for ticket L328, from the supported Legistar rows of ADR 0010. The list of approved municipalities. It holds no record. | The approved-list tests in the reference model's tests |
| `openstates_synthetic_jurisdictions.json` | Synthetic: written by hand for ticket L325. Copied from no source. The identifiers and the other state's name are made up. | The jurisdiction and session lookup in the offline tests |
| `openstates_synthetic_bill.json` | Synthetic: written by hand for ticket L325. Copied from no source. Field names follow the API's description; every value is made up. | The bill template in the offline tests |
| `openstates_synthetic_bulk_row.csv` | Synthetic: written by hand for ticket L325. Copied from no source. The column names are the real bulk file's header row; every value is made up. | The bulk row template in the offline tests |
| `agenda_synthetic_index.html`, `agenda_synthetic_privacy.html` | Synthetic: written by hand for ticket L324. Copied from no source. The index has a table of "agenda" and "minutes" links with file names of a month, a day and a year, as the saved index page read for the ticket has; every link is made up. It has 26 agenda links, 24 of them usable: one is after the script's cutoff date and one has a name that is not a date. The privacy page has no terms link. | The agenda script's offline tests |
| `agenda_synthetic_robots_allow.txt`, `agenda_synthetic_robots_disallow.txt` | Synthetic: written by hand for ticket L324. Copied from no source. The first disallows paths no agenda uses; the second disallows the agenda folder, so a run must stop before any agenda. | The agenda script's offline tests |

The field names and the response shape of the Legistar fixtures are the script's assumptions. No saved page or observed response has verified them. Expected result: the script keeps only the municipality, the ID, the link it forms and the retrieval time. No normalization is tested.

The `legistar_connector_*.json` files are reply shapes, not recorded replies: no real reply was saved or read for them, and the matter fields in them are the same assumption as above. "Recorded fixtures" in the ticket's completion criteria is met only in this weaker sense (the PM's ruling OI-2 on L328). No field beyond `MatterId` is mapped from them.

The tests build unavailable, malformed and changed responses in the test code.

The agenda script's documents are not stored: the offline tests build each made-up PDF body in the test code, and `tests/test_validate_agenda_extraction.py` builds the tiny PDFs that `pypdf` reads (a text PDF, a PDF with no text and a corrupt one). No saved page, agenda or text from the real archive is here.
