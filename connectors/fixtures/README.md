# Connector fixtures

**Status:** Synthetic fixtures for the Legistar validation script only. No sample from a real source is here.

Use licensed, scrubbed samples with provenance and expected normalization results. Cover unavailable, malformed and changed upstream records.

## Provenance

| File | Provenance | Used for |
|---|---|---|
| `legistar_synthetic_bodies.json` | Synthetic: written by hand for ticket L323. Copied from no source. | The probe response in the offline tests |
| `legistar_synthetic_matters.json` | Synthetic: written by hand for ticket L323. Copied from no source. | The record template for the offline tests |

The field names and the response shape are the script's assumptions. No saved page or observed response has verified them. Expected result: the script keeps only the municipality, the ID, the link it forms and the retrieval time. No normalization is tested.

The tests build unavailable, malformed and changed responses in the test code.
