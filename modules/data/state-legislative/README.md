# state-legislative

**Owner:** Data Integration/Platform lead. **Status:** Draft connector (L331). It isn't compiled by any role build until BLD-1 and this module's `build.gradle.kts` are both merged. It isn't run against the live API by any seat.

**Purpose:** Retrieves a validated state legislative source with explicit access and status handling.

Before accepting work, define the real inputs/outputs, approved contract versions, dependencies, failure behavior, checks and evidence in a module manifest and architecture/testing documents. `src/main/kotlin/` and `src/test/kotlin/` hold L331's draft connector and its tests (see Status). Build boundaries follow the actual dependency graph rather than the number of folders.

## Open States connector (L331)

- **What:** up to *n* bills of one state's session from the Open States API v3, as civic records (L327 v0.1). When the API answers HTTP 429, the bills come from a bulk CSV file the caller supplies as bytes. Design: `CONNECTOR_DESIGN.md`.
- **Key:** supplied by an injected `KeyProvider`. It's sent only in the `X-API-KEY` header, over HTTPS to `v3.openstates.org`. It's never logged, stored, put in an address or put in an error. With no key, the connector returns `no_key` and sends nothing. Never commit a key (docs/security/README.md:15).
- **State:** WAITS L326's decision (P-1). No state is set in this module.
- **Bulk headers:** WAITS L325 (input 48). Until then the bulk path returns `bulk_unmapped`.
- **Tests:** `tests/test_open_states_model.py` (offline, synthetic fixtures in `fixtures/`, no network). The Kotlin tests are in `src/test/kotlin/` and run with BLD-1.
- **Not claimed:** at least 50 real bills, and the ten-identifier comparison on real data. Both need the owner's run (HA-20).
