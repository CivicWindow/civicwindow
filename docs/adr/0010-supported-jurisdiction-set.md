# ADR-0010: Supported jurisdiction set

- Status: Proposed
- Date: 2026-12-11
- Decision-makers: Data Integration/Platform lead, Android/Product lead, AI/ML lead
- Owner: Data Integration/Platform lead (see [ownership and coverage](../operations/OWNERSHIP_AND_COVERAGE.md))
- Supersedes: none
- Superseded by: none

## Context and problem statement

The [Software Design Document](../design/SOFTWARE_DESIGN_DOCUMENT.md), line 159, sets the release objective and leaves the set open:

```text
The release objective is four to six municipalities plus one state legislative source, as the pitch's objective states, conditional on connector validation. The supported set is not yet fixed: it is to be fixed during feasibility planning, from the research pool, and it should cover at least two publishing patterns, such as Legistar plus a PDF, RSS or HTML source. The state source is the Open States API or its bulk data.
```

The same line names the research pool (Madison, Seattle, Austin, Raleigh, Atlanta, Charlotte, Miami, Houston, New York City and Washington, DC) and says "These are integration candidates, not confirmed supported jurisdictions." The owner's set of 2026-12-13 (rule 6) counts all 11 Legistar candidate feeds; [Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), line 27, records the candidates. So the set also counts clients outside this pool: Florida's Orange County Comptroller (`occompt`), Seminole County, Harris County, Houston ISD, and two county clients where the pool names a city, Wake County (`wake`, for Raleigh) and Miami-Dade County (`miamidade`, for Miami). The Software Design Document also says what counts:

```text
A source counts as supported only after validation of its access terms, authentication requirements, rate limits, supported formats and repeatable retrieval.
```

This record uses two words. An entry is **counted** when it is in the owner's set, which is the product scope; being counted says nothing about whether its source works or may be used. An entry is **supported** only after its validation passes, which this record measures by rule 1. The entries the Decision outcome table marks Validated are the supported ones today. The count covers the 11 Legistar feeds and Houston's PDF agenda archive (rule 6). The state sources stand beside it, and of these only Wisconsin is validated. Only supported Legistar entries go on the connector's approved-municipality list.

This record proposes the set and fixes the rule each entry must meet. Five entries have a rule 1 result: Madison and Seattle (validated by L323), Charlotte and Austin (L361), and Houston's PDF agenda archive (readability verdict recorded by L324). The other seven Legistar feeds do not meet rule 1 yet. A proposed set is not an approved decision ([decision records](README.md)).

## Selection rule

The count is the owner's set (rule 6). Rules 1 to 5 are the evidence standard each entry is reported against, and meeting rule 1 is what makes an entry supported. A result changes what an entry's row reports, including whether the entry is supported. It does not remove the entry from the count.

1. **The evidence standard is a recorded successful retrieval** that meets its ticket's done-when: for a Legistar client, at least 50 matters, retrieved twice with the same IDs, and a terms row. A probe answer alone does not meet it. Each row reports its source against this standard and states any gap as a fact.
2. **At least two publishing patterns:** the Legistar Web API (JSON), and at least one PDF, RSS or HTML source.
3. **State legislative sources:** the Open States API (version 3, with an API key), with its bulk downloads as the fallback ([Software Design Document](../design/SOFTWARE_DESIGN_DOCUMENT.md), line 785). Wisconsin is validated. The owner added Washington, Georgia, North Carolina, Texas and Florida on 2026-12-13.
4. **Each failed source gets a named fallback, or "none: not supported".**
5. **Terms are recorded for each source.** Where no terms of use are found, the record says so, and it is not permission ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), line 79).
6. **The count is the owner's set: all 11 Legistar feeds, plus Houston's PDF agenda archive.** The owner set it on 2026-12-13, in place of four to six municipalities, because the count is product scope. Every one of the 11 is counted. Where a feed lacks rule 1's evidence, its row says so, and the feed is counted but not supported until it has that evidence.

## Considered options

| Option | Patterns | Count today | Held back by |
|---|---|---|---|
| **A. Legistar only:** Madison, Seattle, Charlotte, Austin | 1 (JSON API) | 4 validated | Fails rule 2: one publishing pattern |
| **B. Legistar plus one PDF archive:** the 11 Legistar feeds of the owner's set, and Houston (PDF agenda archive) | 2 (JSON API, PDF) | 12 counted, 5 supported (rule 1's evidence) | Nothing in the rules |
| **C. Wait for every result before writing the record** | — | — | Leaves the downstream work without a proposed set; the rule and the pending states can be written now |

The Legistar clients `atlantacityga`, `raleighnc` and `nyc` are not options: their probes failed (see "Failed sources and fallbacks"). Washington, DC is not a Legistar candidate ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), line 27).

Two counted clients have old newest records: `atlantaga` (Atlanta), newest matter last modified 2023-06-21 and newest event dated 2022-07-19, and `miamidade` (Miami-Dade County), newest matter last modified 2018-07-14 and newest event dated 2018-06-19 ([L361 recent run](../data/L361_recent/20261211T002112Z/run_report.json), lines 76, 84, 244 and 252). In the run of stamp 20261211T050047Z their events counts were 29 and 7, below 50 ([run report](../data/L361_recent/20261211T050047Z/run_report.json), lines 81 and 277). The cause is unknown.

Some counted clients are not cities. `wake` is labelled "Raleigh (Wake County)" and its client is the county's. `harriscountytx` is Harris County, a county. `houstonisd` is Houston ISD, a school district. `occompt` is the Orange County Comptroller's client, labelled Orange County, FL (Comptroller). The event bodies in its recorded run are Board of County Commissioners (34 events), Transportation Mobility Advisory Commission (13) and Value Adjustment Board (3) ([event body counts](../data/L361_recent/20261211T050047Z/event_body_counts.md)); these fit a county government. The run report, the connector files and the Legistar source terms still label it Winter Park, FL; the run report stays as the record of that run, and the other files are corrected in a separate change. `seminolecountyfl` is Seminole County, and `miamidade` is Miami-Dade County.

## Decision outcome

**Option B, proposed:** the owner's set (the 11 Legistar feeds and Houston's PDF agenda archive), plus state sources for Wisconsin (validated) and the five states the owner added on 2026-12-13.

| Entry | Pattern | Validation state | Terms status |
|---|---|---|---|
| Madison | Legistar Web API, JSON (`madison`) | **Validated.** Two retrievals of 50 matters each, 50 unique IDs, the same ID set ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), lines 45-46) | No terms of use found; that is not permission (lines 73, 79) |
| Seattle | Legistar Web API, JSON (`seattle`) | **Validated.** Two retrievals of 50 matters each, 50 unique IDs, the same ID set (lines 45-46) | No terms of use found; that is not permission (lines 73, 79) |
| Houston | PDF agenda archive, houstontx.gov | **Validated.** Retrieved twice (L324), 20 of 20 readable ([agenda source terms](../data/AGENDA_SOURCE_TERMS.md), line 60; the rule is at least 18 of 20). Both runs succeeded: 20 agendas counted, 0 needing OCR, 0 failed extraction ([run 1](../data/L324_run/20261210T030008Z/run_report.json) and [run 2](../data/L324_run/20261210T030049Z/run_report.json), lines 7 and 29-31). The same agenda IDs and document hashes ([comparison](../data/L324_run/compare_20261210T030008Z_20261210T030049Z.json), lines 6-7) | No terms page found; privacy policy saved ([agenda source terms](../data/AGENDA_SOURCE_TERMS.md), line 17; run reports, line 10). That is not permission (line 20) |
| Charlotte | Legistar Web API, JSON (`charlottenc`) | **Validated (L361).** Two retrievals of 50 matters each, 50 unique IDs, the same ID set ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), lines 66-67). The run's failure case gave `network_error`, not the expected timeout (line 68); rule 1 names no failure-case step | No terms of use found; that is not permission (lines 73, 79). The city page search found no terms wording |
| Austin | Legistar Web API, JSON (`austintexas`) | **Validated (L361).** Two retrievals of 50 matters each, 50 unique IDs, the same ID set (lines 66-67) | No terms of use found; that is not permission (lines 73, 79). The city page search found no terms wording |
| Atlanta | Legistar Web API, JSON (`atlantaga`) | **Counted (owner's set). Not yet supported.** Two recorded retrievals: 10 matters in the L361 recent run ([run report](../data/L361_recent/20261211T002112Z/run_report.json), line 75), and 50 matters, 29 events, every request HTTP 200, in the run of stamp 20261211T050047Z ([run report](../data/L361_recent/20261211T050047Z/run_report.json), lines 66-93). Does not meet rule 1 yet: the first has 10 matters, and no ID comparison was made. Newest matter last modified 2023-06-21 (see "Considered options") | No terms row for this client; it is named only as a candidate ([validation script](../../connectors/validate_legistar.py), line 71). No terms of use were found for the Legistar Web API; that is not permission ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), lines 73, 79) |
| Wake County (Raleigh) | Legistar Web API, JSON (`wake`) | **Counted (owner's set). Not yet supported.** Two recorded retrievals: 10 matters in the L361 recent run ([run report](../data/L361_recent/20261211T002112Z/run_report.json), line 131), and 50 matters, 50 events, every request HTTP 200, in the run of stamp 20261211T050047Z ([run report](../data/L361_recent/20261211T050047Z/run_report.json), lines 122-149). Does not meet rule 1 yet: the first has 10 matters, and no ID comparison was made | No terms row for this client; it is named only as a candidate ([validation script](../../connectors/validate_legistar.py), line 73). No terms of use were found for the Legistar Web API; that is not permission ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), lines 73, 79) |
| Orange County, FL (Comptroller) | Legistar Web API, JSON (`occompt`) | **Counted (owner's set). Not yet supported.** One recorded retrieval, the run of stamp 20261211T050047Z ([run report](../data/L361_recent/20261211T050047Z/run_report.json), lines 178-205): 50 matters, 50 events, every request HTTP 200. Its event bodies fit a county government ([event body counts](../data/L361_recent/20261211T050047Z/event_body_counts.md)). Does not meet rule 1 yet: no second retrieval with the same IDs | No terms row for this client; it is named only as a candidate ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), line 27). No terms of use were found for the Legistar Web API; that is not permission (lines 73, 79) |
| Harris County, TX | Legistar Web API, JSON (`harriscountytx`) | **Counted (owner's set). Not yet supported.** Two recorded retrievals: 10 matters in the L361 recent run ([run report](../data/L361_recent/20261211T002112Z/run_report.json), line 187), and 50 matters, 50 events, every request HTTP 200, in the run of stamp 20261211T050047Z ([run report](../data/L361_recent/20261211T050047Z/run_report.json), lines 206-233). Does not meet rule 1 yet: the first has 10 matters, and no ID comparison was made | No terms row for this client; it is named only as a candidate ([validation script](../../connectors/validate_legistar.py), line 76). No terms of use were found for the Legistar Web API; that is not permission ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), lines 73, 79) |
| Houston ISD | Legistar Web API, JSON (`houstonisd`) | **Counted (owner's set). Not yet supported.** Two recorded retrievals: 10 matters in the L361 recent run ([run report](../data/L361_recent/20261211T002112Z/run_report.json), line 215), and 50 matters, 50 events, every request HTTP 200, in the run of stamp 20261211T050047Z ([run report](../data/L361_recent/20261211T050047Z/run_report.json), lines 234-261). Does not meet rule 1 yet: the first has 10 matters, and no ID comparison was made | No terms row for this client; it is named only as a candidate ([validation script](../../connectors/validate_legistar.py), line 77). No terms of use were found for the Legistar Web API; that is not permission ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), lines 73, 79) |
| Miami-Dade County | Legistar Web API, JSON (`miamidade`) | **Counted (owner's set). Not yet supported.** Two recorded retrievals: 10 matters in the L361 recent run ([run report](../data/L361_recent/20261211T002112Z/run_report.json), line 243), and 50 matters, 7 events, every request HTTP 200, in the run of stamp 20261211T050047Z ([run report](../data/L361_recent/20261211T050047Z/run_report.json), lines 262-289). Does not meet rule 1 yet: the first has 10 matters, and no ID comparison was made. Newest matter last modified 2018-07-14 (see "Considered options") | No terms row for this client; it is named only as a candidate ([validation script](../../connectors/validate_legistar.py), line 78). No terms of use were found for the Legistar Web API; that is not permission ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), lines 73, 79) |
| Seminole County, FL | Legistar Web API, JSON (`seminolecountyfl`) | **Counted (owner's set). Not yet supported.** One recorded retrieval, the run of stamp 20261211T050047Z ([run report](../data/L361_recent/20261211T050047Z/run_report.json), lines 290-317): 50 matters, 50 events, every request HTTP 200. Does not meet rule 1 yet: no second retrieval with the same IDs | No terms row for this client; it is named only as a candidate ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), line 27). No terms of use were found for the Legistar Web API; that is not permission (lines 73, 79) |
| State source: Open States, Wisconsin 2023-2024 | Open States API v3, with an API key; bulk downloads as the fallback | **Validated (L325).** Two runs on 2026-12-09, each 50 bills from the API, with the same identifiers. Ten sample bills compared with the bulk data: 30 fields the same, 20 different, none missing ([Open States source notes](../data/OPENSTATES_SOURCE_NOTES.md), lines 114-117, 119; [comparison](../data/L325_run/compare_20261209T165752Z_20261209T170040Z.json)) | Terms of Use, effective September 15, 2021: no copyright claim over the data, no attribution required. Bulk data dedicated to the public domain unless otherwise noted. No term forbidding this use was seen, which is not a finding that it is permitted ([Open States source notes](../data/OPENSTATES_SOURCE_NOTES.md), lines 21, 30, 33, 36) |
| State source: Open States, Washington | Open States API v3, with an API key; bulk downloads as the fallback | **Owner-added 2026-12-13, not yet validated.** No recorded retrieval. Session not chosen | Not recorded for this state. The Open States Terms of Use are recorded in the Wisconsin row |
| State source: Open States, Georgia | Open States API v3, with an API key; bulk downloads as the fallback | **Owner-added 2026-12-13, not yet validated.** No recorded retrieval. Session not chosen | Not recorded for this state. The Open States Terms of Use are recorded in the Wisconsin row |
| State source: Open States, North Carolina | Open States API v3, with an API key; bulk downloads as the fallback | **Owner-added 2026-12-13, not yet validated.** No recorded retrieval. Session not chosen | Not recorded for this state. The Open States Terms of Use are recorded in the Wisconsin row |
| State source: Open States, Texas | Open States API v3, with an API key; bulk downloads as the fallback | **Owner-added 2026-12-13, not yet validated.** No recorded retrieval. Session not chosen | Not recorded for this state. The Open States Terms of Use are recorded in the Wisconsin row |
| State source: Open States, Florida | Open States API v3, with an API key; bulk downloads as the fallback | **Owner-added 2026-12-13, not yet validated.** No recorded retrieval. Session not chosen | Not recorded for this state. The Open States Terms of Use are recorded in the Wisconsin row |

**Count today:** 12 entries counted, matching the owner's set (rule 6), across two publishing patterns. There are also six state sources: Wisconsin, validated, and Washington, Georgia, North Carolina, Texas and Florida, owner-added 2026-12-13 and not yet validated. The 12 are the 11 Legistar feeds and Houston's PDF agenda archive. Five of them have rule 1's evidence: Madison, Seattle, Charlotte and Austin on the Legistar Web API, and Houston on its PDF agenda archive. So five of the 12 are supported today and seven are counted and not yet supported. Of the Legistar entries, the approved list takes four: Madison, Seattle, Charlotte and Austin. The other seven do not meet rule 1 yet: none has 50 matters retrieved twice with the same IDs, and none has a terms row. Five of them (`atlantaga`, `wake`, `harriscountytx`, `houstonisd` and `miamidade`) have two recorded retrievals, of 10 and of 50 matters; `occompt` and `seminolecountyfl` have one, of 50 (their rows above). The recorded retrievals of those seven used the script's recent-records option, which asks for the most recently modified matters, so a second such run can return other IDs. The run that can show the same 50 IDs twice is the MatterId-ordered one ([Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md), "Selection rule"). The record stays Proposed until its decision-makers accept it.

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

- Good: the owner fixes the count, so a result never changes what counts. It changes what an entry's row reports and whether the entry is supported.
- Good: two publishing patterns are covered, as the Software Design Document asks.
- Bad: seven of the 12 counted entries do not meet rule 1 yet (no second retrieval of 50 matters with the same IDs, and no terms row), so they are not supported and the approved list does not take them. Two of them, `atlantaga` and `miamidade`, have old newest records and events below 50, for an unknown cause. The count is the owner's to change.
- Bad: no terms of use were found for the Legistar Web API, so reuse and redistribution rest on no stated permission. Raw records stay outside the repository. Counting a feed gives no permission to reuse its text, and the seven feeds that do not meet rule 1 have no terms row.
- Re-checked: if a source later fails a retrieval, its row records the failure and "Failed sources and fallbacks" names a fallback. The entry stays counted until the owner changes the set. It is supported only while it passes rule 1: one that no longer does comes off the approved list.
- Bad: the AI/ML model's coverage is Legistar matters only; its sample corpus is built from them ([ml/corpus](../../ml/corpus/README.md)). Houston's PDF agenda archive and the six state sources need their own issue.
- Follow-up (Data; all three teams review it on the pull request into `dev`): the [Software Design Document](../design/SOFTWARE_DESIGN_DOCUMENT.md), lines 159 and 216, and the [Application Build Plan](../architecture/APPLICATION_BUILD_PLAN.md), lines 58 and 100, still give four to six municipalities. Issue #238 tracks it. This record does not edit those documents.

## Affected modules and contracts

`connectors/` (the validated connectors and the approved-municipality list that L328 builds from this record, with supported Legistar entries only; Houston's archive is not a Legistar entry), `docs/data/` (one terms file per source), `modules/data/` (the jurisdictions the data layer stores), `ml/corpus/` (builds the sample corpus from Legistar matter records, one folder per client).

## Enforcement

A source joins the supported set only through this record, and only when it meets rule 1. The approved-municipality list used by the Legistar connector takes only the supported Legistar entries of the Decision outcome table (today Madison, Seattle, Charlotte and Austin), not every counted entry, and review checks that the two agree. Until this record is Accepted, no list is final.

## More information

- [Software Design Document](../design/SOFTWARE_DESIGN_DOCUMENT.md), lines 155, 159, 216, 785 and 786.
- [Legistar source terms](../data/LEGISTAR_SOURCE_TERMS.md): the L323 validation run of 2026-12-01 and the L361 run of 2026-12-11 (`docs/data/L323_run/20261211T003739Z/`).
- [Agenda source terms](../data/AGENDA_SOURCE_TERMS.md) and `docs/data/L324_run/`: the L324 runs of 2026-12-10.
- [Open States source notes](../data/OPENSTATES_SOURCE_NOTES.md) and `docs/data/L325_run/`: the L325 runs of 2026-12-09.
- Validation tickets: L323 (Madison, Seattle), L324 (Houston's PDF archive), L325 (Open States), L361 (Charlotte, Austin).
- Run of stamp 20261211T050047Z (`validate_legistar.py --recent --top 50`, 11 clients, every client a success): one retrieval of the 11 feeds ([run report](../data/L361_recent/20261211T050047Z/run_report.json)).
- [Event body counts](../data/L361_recent/20261211T050047Z/event_body_counts.md): the event body names and counts per feed in the run of stamp 20261211T050047Z.
- Related: [ADR-0007](0007-module-and-build-structure.md).
