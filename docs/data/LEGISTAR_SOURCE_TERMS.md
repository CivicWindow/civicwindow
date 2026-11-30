# Legistar source: terms and access

**Status:** Skeleton. No live run has been made, so no fact about the source is recorded here yet.

A fact with no source reads "not found in the sources read", never "none" or "no limit". "Pending" means the run that would give the fact has not been made. Saved terms are summarized and cited; only the short wording a fact depends on is quoted. Public access is recorded apart from permission to reuse or redistribute. A need for a token is not inferred beyond what a request showed.

## Research pool

The two municipalities come from the pitch's research pool, as quoted in `docs/design/SOFTWARE_DESIGN_DOCUMENT.md` line 159. These are integration candidates, not confirmed supported jurisdictions.

## Probe results

One row for each candidate, in probe order. A candidate qualifies if, with no token, it answers HTTP 200 with a list of at least one record. The first two that qualify are chosen.

| Order | Client | Municipality | HTTP status | Record count | Failure class | Qualifies | Probe time (UTC) |
|---|---|---|---|---|---|---|---|
| 1 | `madison` | Madison | pending | pending | pending | pending | pending |
| 2 | `seattle` | Seattle | pending | pending | pending | pending | pending |
| 3 | `atlantacityga` | Atlanta | pending | pending | pending | pending | pending |
| 4 | `charlottenc` | Charlotte | pending | pending | pending | pending | pending |
| 5 | `raleighnc` | Raleigh | pending | pending | pending | pending | pending |
| 6 | `austintexas` | Austin | pending | pending | pending | pending | pending |
| 7 | `nyc` | New York City | pending | pending | pending | pending | pending |

Washington, DC, Miami and Houston are not candidates and are never requested.

## Chosen municipalities

| Column | First municipality | Second municipality |
|---|---|---|
| Municipality | pending | pending |
| Pool citation | pending | pending |
| Base address | pending | pending |
| Access terms: public access | pending | pending |
| Access terms: reuse and redistribution | pending | pending |
| Authentication and token need | pending | pending |
| Rate limits | pending | pending |
| Formats | pending | pending |
| Query and selection rule | pending | pending |
| Link kind | pending | pending |
| Retrieval outcome: run 1 (time, result) | pending | pending |
| Retrieval outcome: run 2 (time, result) | pending | pending |
| Failures | pending | pending |
| Sources (address, fetch time, sha256) | pending | pending |
