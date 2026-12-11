# ADR-0010: Supported jurisdiction set

- Status: Proposed
- Date: 2026-12-09
- Decision-makers: Data Integration/Platform lead, Android/Product lead, AI/ML lead
- Owner: Data Integration/Platform lead (see [ownership and coverage](../operations/OWNERSHIP_AND_COVERAGE.md))
- Supersedes: none
- Superseded by: none

## Context and problem statement

The [Software Design Document](../design/SOFTWARE_DESIGN_DOCUMENT.md), line 159, sets the release objective and leaves the set open:

```text
The release objective is four to six municipalities plus one state legislative source, as the pitch's objective states, conditional on connector validation. The supported set is not yet fixed: it is to be fixed during feasibility planning, from the research pool, and it should cover at least two publishing patterns, such as Legistar plus a PDF, RSS or HTML source. The state source is the Open States API or its bulk data.
```

The same line names the research pool (Madison, Seattle, Austin, Raleigh, Atlanta, Charlotte, Miami, Houston, New York City and Washington, DC) and says "These are integration candidates, not confirmed supported jurisdictions." It also says what counts:

```text
A source counts as supported only after validation of its access terms, authentication requirements, rate limits, supported formats and repeatable retrieval.
```

This record proposes the set and fixes the rule each entry must meet. Every entry now has its result: L361 validated Charlotte and Austin, and L324 recorded Houston's readability verdict. A proposed set is not an approved decision ([decision records](README.md)).

## Selection rule

The rule is stated before the remaining results come in, and it does not change when they do.

1. **A source counts only with a recorded successful retrieval** that meets its ticket's done-when: for a Legistar client, at least 50 matters, retrieved twice with the same IDs, and a terms row. A probe answer alone does not count.
2. **At least two publishing patterns:** the Legistar Web API (JSON), and at least one PDF, RSS or HTML source.
3. **One state legislative source:** the Open States API (version 3, with an API key), with its bulk downloads as the fallback ([Software Design Document](../design/SOFTWARE_DESIGN_DOCUMENT.md), line 785).
4. **Each failed source gets a named fallback, or "none: not supported".**
5. **Terms are recorded for each source.** Where no terms of use are found, the record says so, and it is not permission ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), line 79).
6. **The count is four to six municipalities.** If fewer than four pass, the record is not finalized and the count goes back to the owner, because the count is product scope.

## Considered options

| Option | Patterns | Count today | Held back by |
|---|---|---|---|
| **A. Legistar only:** Madison, Seattle, Charlotte, Austin | 1 (JSON API) | 4 validated | Fails rule 2: one publishing pattern |
| **B. Legistar plus one PDF archive:** Madison, Seattle, Charlotte, Austin, Houston (PDF agenda archive) | 2 (JSON API, PDF) | 5 validated | Nothing in the rules |
| **C. Wait for every result before writing the record** | — | — | Leaves the downstream work without a proposed set; the rule and the pending states can be written now |

Raleigh, Atlanta and New York City are not options: their Legistar probes failed (see "Failed sources and fallbacks"). Miami and Washington, DC were not Legistar probe candidates ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), line 27), and no validation ticket names them.

Two further Legistar clients answered but are not considered, because their newest records are old: `atlantaga` (Atlanta), newest matter 2023-06-21 and newest event 2022-07-19, and `miamidade` (Miami-Dade County), newest matter 2018-07-14 and newest event 2018-06-19 ([L361 recent run](../data/L361_recent/20261211T002112Z/run_report.json), lines 76, 84, 244 and 252).

Three more clients answered in that run and are recorded, not counted: `wake` ("Raleigh (Wake County)"), `harriscountytx` ("Harris County, TX") and `houstonisd` ("Houston ISD") (same file, lines 125, 181 and 209). Wake's client is the county's, Harris County is a county and Houston ISD is a school district. None was retrieved under rule 1.

## Decision outcome

**Option B, proposed:** five municipalities and one state source.

| Entry | Pattern | Validation state | Terms status |
|---|---|---|---|
| Madison | Legistar Web API, JSON (`madison`) | **Validated.** Two retrievals of 50 matters each, 50 unique IDs, the same ID set ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), lines 45-46) | No terms of use found; that is not permission (lines 73, 79) |
| Seattle | Legistar Web API, JSON (`seattle`) | **Validated.** Two retrievals of 50 matters each, 50 unique IDs, the same ID set (lines 45-46) | No terms of use found; that is not permission (lines 73, 79) |
| Houston | PDF agenda archive, houstontx.gov | **Validated.** Retrieved twice (L324), 20 of 20 readable ([agenda source terms](../data/AGENDA_SOURCE_TERMS.md), line 60; the rule is at least 18 of 20). Both runs succeeded: 20 agendas counted, 0 needing OCR, 0 failed extraction ([run 1](../data/L324_run/20261210T030008Z/run_report.json) and [run 2](../data/L324_run/20261210T030049Z/run_report.json), lines 7 and 29-31). The same agenda IDs and document hashes ([comparison](../data/L324_run/compare_20261210T030008Z_20261210T030049Z.json), lines 6-7) | No terms page found; privacy policy saved ([agenda source terms](../data/AGENDA_SOURCE_TERMS.md), line 17; run reports, line 10). That is not permission (line 20) |
| Charlotte | Legistar Web API, JSON (`charlottenc`) | **Validated (L361).** Two retrievals of 50 matters each, 50 unique IDs, the same ID set ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), lines 66-67). The run's failure case gave `network_error`, not the expected timeout (line 68); rule 1 names no failure-case step | No terms of use found; that is not permission (lines 73, 79). The city page search found no terms wording |
| Austin | Legistar Web API, JSON (`austintexas`) | **Validated (L361).** Two retrievals of 50 matters each, 50 unique IDs, the same ID set (lines 66-67) | No terms of use found; that is not permission (lines 73, 79). The city page search found no terms wording |
| State source: Open States, Wisconsin 2023-2024 | Open States API v3, with an API key; bulk downloads as the fallback | **Validated (L325).** Two runs on 2026-12-09, each 50 bills from the API, with the same identifiers. Ten sample bills compared with the bulk data: 30 fields the same, 20 different, none missing ([Open States source notes](../data/OPENSTATES_SOURCE_NOTES.md), lines 114-117, 119; [comparison](../data/L325_run/compare_20261209T165752Z_20261209T170040Z.json)) | Terms of Use, effective September 15, 2021: no copyright claim over the data, no attribution required. Bulk data dedicated to the public domain unless otherwise noted. No term forbidding this use was seen, which is not a finding that it is permitted ([Open States source notes](../data/OPENSTATES_SOURCE_NOTES.md), lines 21, 30, 33, 36) |

**Count today:** five municipalities validated (Madison, Seattle, Charlotte and Austin on the Legistar Web API; Houston on its PDF agenda archive), two publishing patterns, and the state source validated. The count is within four to six (rule 6). The record stays Proposed until its decision-makers accept it.

In both Legistar runs of 2026-12-11, the failure case (Madison, then Charlotte) gave `network_error` where a timeout was expected ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), "Failures"). That step tests the script's handling, not the source, and rule 1 does not name it.

### Failed sources and fallbacks

| Source | What failed | Fallback |
|---|---|---|
| Atlanta, Legistar client `atlantacityga` | Probe: HTTP 500 ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), line 19) | None: not supported |
| Raleigh, Legistar client `raleighnc` | Probe: HTTP 500 (line 21) | None: not supported |
| New York City, Legistar client `nyc` | Probe: HTTP 403 (line 23) | None: not supported |
| Houston, PrimeGov portal | Not requested: its `robots.txt` disallows every path (ticket L324) | The houstontx.gov PDF agenda archive (Houston row above) |
| Open States API | Not failed: validated (L325) | Open States bulk downloads (rule 3) |

The sources read do not say why a probe answered 500 or 403 (line 25 of the Legistar source terms records the same).

## Consequences

- Good: the rule is fixed before the remaining results, so a result can only move an entry between "validated" and "failed", never change what counts.
- Good: two publishing patterns are covered, as the Software Design Document asks.
- Bad: the pool holds five validated municipalities and no spare with planned validation work. Two later failures bring the count below four, and the count is the owner's to change.
- Bad: no terms of use were found for the Legistar Web API, so reuse and redistribution rest on no stated permission. Raw records stay outside the repository.
- Re-checked: a row whose source later fails a retrieval moves to "Failed sources and fallbacks".

## Affected modules and contracts

`connectors/` (the validated connectors and the approved-municipality list that L328 builds from this record; Houston's archive is not a Legistar entry), `docs/data/` (one terms file per source), `modules/data/` (the jurisdictions the data layer stores).

## Enforcement

A source joins the supported set only through this record. The approved-municipality list used by the Legistar connector takes its Legistar entries from the Decision outcome table, and review checks that the two agree. Until this record is Accepted, no list is final.

## More information

- [Software Design Document](../design/SOFTWARE_DESIGN_DOCUMENT.md), lines 155, 159, 216, 785 and 786.
- [Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md): the L323 validation run of 2026-12-01 and the L361 run of 2026-12-11 (`docs/data/L323_run/20261211T003739Z/`).
- [Agenda source terms](../data/AGENDA_SOURCE_TERMS.md) and `docs/data/L324_run/`: the L324 runs of 2026-12-10.
- [Open States source notes](../data/OPENSTATES_SOURCE_NOTES.md) and `docs/data/L325_run/`: the L325 runs of 2026-12-09.
- Validation tickets: L323 (Madison, Seattle), L324 (Houston's PDF archive), L325 (Open States), L361 (Charlotte, Austin).
- Related: [ADR-0007](0007-module-and-build-structure.md).
