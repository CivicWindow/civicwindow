# state-legislative

**Owner:** Data Integration/Platform lead. **Status:** Draft connector (L331). Its real-data check ran once against the live API, on 2026-12-23, and passed.

**Purpose:** Retrieves a validated state legislative source with explicit access and status handling.

Before accepting work, define the real inputs/outputs, approved contract versions, dependencies, failure behavior, checks and evidence in a module manifest and architecture/testing documents. `src/main/kotlin/` and `src/test/kotlin/` hold L331's draft connector and its tests (see Status). Build boundaries follow the actual dependency graph rather than the number of folders.

## Open States connector (L331)

- **What:** up to *n* bills of one state's session from the Open States API v3, as civic records (L327 v0.2). When the API answers HTTP 429, the bills come from a bulk CSV file the caller supplies as bytes. Design: `CONNECTOR_DESIGN.md`.
- **Key:** supplied by an injected `KeyProvider`. It's sent only in the `X-API-KEY` header, over HTTPS to `v3.openstates.org`. It's never logged, stored, put in an address or put in an error. With no key, the connector returns `no_key` and sends nothing. Never commit a key (docs/security/README.md:15).
- **State:** Wisconsin, 2023-2024 Regular Session (docs/adr/0010-supported-jurisdiction-set.md, the Wisconsin row of its table), held as `WISCONSIN_2023_2024`. The caller still passes the entry.
- **Bulk headers:** `id`, `identifier` and `title` (docs/data/OPENSTATES_SOURCE_NOTES.md:82-85). A file without one of them returns `bulk_unmapped`.
- **Tests:** `tests/test_open_states_model.py` (offline, synthetic fixtures in `fixtures/`, no network). The Kotlin tests are in `src/test/kotlin/`.
- **Real-data check:** one run on 2026-12-23, at commit b8356d18, passed. It sent 5 requests for Wisconsin, session 2023, and collected 50 bills. Ten of them were compared with the bulk file, and all ten have the same identifiers. The run's report isn't in this repository.
