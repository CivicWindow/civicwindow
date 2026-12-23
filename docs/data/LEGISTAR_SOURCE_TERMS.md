# Legistar source: terms and access

**Status:** Filled from the validation run of 2026-12-01, stamp `20261201T033943Z` (outcome: success), run with `connectors/validate_legistar.py` sha256 `19347807921861ed524d4cf7be22f14755ef19f3d22c6a7c31e8e1a82df5e05f`. An earlier run, stamp `20261201T000118Z`, failed and is recorded under "Failures". The facts describe what these runs and saved pages showed at those times. This is not a legal review and it grants no permission to reuse anything.

A fact with no source reads "not found in the sources read", never "none" or "no limit". Saved pages are summarized and cited; only the short wording a fact depends on is quoted. Public access is recorded apart from permission to reuse or redistribute. A need for a token is not inferred beyond what a request showed. Source keys such as [S1] are listed under "Sources".

## Research pool

The two municipalities come from the pitch's research pool, as quoted in `docs/design/SOFTWARE_DESIGN_DOCUMENT.md` line 159. These are integration candidates, not confirmed supported jurisdictions.

## Probe results

One row for each candidate, in probe order [S6]. Each probe requested `https://webapi.legistar.com/v1/<client>/bodies?$top=1` with no token. A candidate qualifies if it answers HTTP 200 with a list of at least one record. The first two that qualify are chosen.

| Order | Client | Municipality | HTTP status | Record count | Failure class | Qualifies | Probe time (UTC) |
|---|---|---|---|---|---|---|---|
| 1 | `madison` | Madison | 200 | 1 | - | yes, chosen | 2026-12-01T03:39:43Z |
| 2 | `seattle` | Seattle | 200 | 1 | - | yes, chosen | 2026-12-01T03:39:43Z |
| 3 | `atlantacityga` | Atlanta | 500 | not recorded | `http_500` | no | 2026-12-01T03:39:45Z |
| 4 | `charlottenc` | Charlotte | 200 | 1 | - | yes, not chosen | 2026-12-01T03:39:49Z |
| 5 | `raleighnc` | Raleigh | 500 | not recorded | `http_500` | no | 2026-12-01T03:39:50Z |
| 6 | `austintexas` | Austin | 200 | 1 | - | yes, not chosen | 2026-12-01T03:39:54Z |
| 7 | `nyc` | New York City | 403 | not recorded | `http_403` | no | 2026-12-01T03:39:55Z |

The sources read do not say why a candidate answered 500 or 403, and no token need is inferred from those answers. The earlier run's probe gave the same status for all seven [R2]. Charlotte and Austin qualified but were not used: the rule takes the first two and never moves to another city.

Washington, DC is not on Legistar and is never requested. Candidates are the owner-verified clients (owner, 2026-12-10), 11 since the owner removed `nyc` and added `occompt` (Orange County, FL (Comptroller)) in its place and `seminolecountyfl` (Seminole County, FL) (owner, 2026-12-11, ticket L361). `nyc` is the first candidate for a later phase that works with cities needing a token (owner, 2026-12-11).

**Note on recorded times (audit finding F-1 of A-003).** In this run's records, the times in `probe.json` (`time`), in each `run_summary.json` (request `time`) and in `sources.json` (`fetched_at`) were read before the request's pause. For every request after the first they run early by at least 1 second, and by more after a retry. `retrieved_at` in the held `matters.jsonl` files was read after the reply and is right. The script was later changed (ticket L358) to record the time the request is sent, after the pause, and for a retried request the first attempt's time. L323's runs were not repeated, so these committed records keep the early times. This covers the records of both L323 runs, including `probe.json` of the earlier failed run (stamp `20261201T000118Z`). The changed script's sha256 is `c050fe355666156dea4d7d6c688c160acc1ca751507de2b8c6f3342792b69fcb`.

## Chosen municipalities

| Column | First municipality | Second municipality |
|---|---|---|
| Municipality | Madison [S5] | Seattle [S5] |
| Pool citation | `docs/design/SOFTWARE_DESIGN_DOCUMENT.md` line 159 | `docs/design/SOFTWARE_DESIGN_DOCUMENT.md` line 159 |
| Base address | `https://webapi.legistar.com/v1/madison` [S7] | `https://webapi.legistar.com/v1/seattle` [S8] |
| Access terms: public access | No terms of use found (see "Access terms"). Requests with no token succeeded [S6, S7] | No terms of use found (see "Access terms"). Requests with no token succeeded [S6, S8] |
| Access terms: reuse and redistribution | Permission to reuse or redistribute: not found in the sources read | Permission to reuse or redistribute: not found in the sources read |
| Authentication and token need | The probe, both retrievals and one record request succeeded with no token [S5, S6, S7]. Other operations: not tested. See "Usage notes" on tokens | The probe, both retrievals and one record request succeeded with no token [S5, S6, S8]. Other operations: not tested. See "Usage notes" on tokens |
| Rate limits | Not found in the sources read. A cap on the size of one reply is under "Usage notes" | Not found in the sources read. A cap on the size of one reply is under "Usage notes" |
| Formats | The run parsed the replies as JSON: a list for list requests and one object for a record request [S5, S7]. Other formats: not found in the sources read | The run parsed the replies as JSON: a list for list requests and one object for a record request [S5, S8]. Other formats: not found in the sources read |
| Query and selection rule | `matters?$filter=MatterId gt 0&$orderby=MatterId asc&$top=50&$skip=0` (URL-encoded in the request); one request per retrieval [S7]. See "Selection rule" | `matters?$filter=MatterId gt 0&$orderby=MatterId asc&$top=50&$skip=0` (URL-encoded in the request); one request per retrieval [S8]. See "Selection rule" |
| Link kind | API record address, `.../v1/madison/matters/<MatterId>`, not a public web page. The link for ID 556 returned the same matter; the other links were not requested [S5] | API record address, `.../v1/seattle/matters/<MatterId>`, not a public web page. The link for ID 1785 returned the same matter; the other links were not requested [S5] |
| Retrieval outcome: run 1 (time, result) | 2026-12-01T03:40:03Z: success, 50 records, 50 unique IDs [S7] | 2026-12-01T03:40:07Z: success, 50 records, 50 unique IDs [S8] |
| Retrieval outcome: run 2 (time, result) | 2026-12-01T03:40:05Z: success, 50 records, 50 unique IDs, same ID set as run 1 [S5, S7] | 2026-12-01T03:40:09Z: success, 50 records, 50 unique IDs, same ID set as run 1 [S5, S8] |
| Failures | Earlier run: stopped before retrieval, `terms_link_not_found`. Successful run: the deliberate timeout was handled [S9]. See "Failures" | Earlier run: stopped before retrieval, `terms_link_not_found`. Successful run: no failure recorded; the timeout case was not made for this city [S5]. See "Failures" |
| Sources (address, fetch time, sha256) | [S1], [S2], [S3] | [S1], [S2], [S4] |

## Additional municipalities (L361)

**Status: filled from the L361 run of 2026-12-11, stamp `20261211T003739Z`**, run with `--client charlottenc --client austintexas` and `connectors/validate_legistar.py` sha256 `57bc059c5503a8f294aee8bb3fbc6f0420fb9e7a44b96a395c4b3209c34f05e2` [L1]. The run's outcome is `failure`, for the failure case only: probe, pages and retrieval succeeded [L1] (see "Failures"). When the script finds no terms link on the API's Help page, the status "no terms of use found" and the evidence it records with it are a default for its output: they come from the Help page search and L323's read, and are not a finding about Charlotte's or Austin's own terms. Each city's terms rows are filled from a search of that city's saved pages.

| Column | Third municipality | Fourth municipality |
|---|---|---|
| Municipality | Charlotte [L1, L2] | Austin [L1, L2] |
| Pool citation | `docs/design/SOFTWARE_DESIGN_DOCUMENT.md` line 159 | `docs/design/SOFTWARE_DESIGN_DOCUMENT.md` line 159 |
| Base address | `https://webapi.legistar.com/v1/charlottenc` [L3] | `https://webapi.legistar.com/v1/austintexas` [L4] |
| Access terms: public access | No terms of use found (see "Access terms"). Requests with no token succeeded [L2, L3] | No terms of use found (see "Access terms"). Requests with no token succeeded [L2, L4] |
| Access terms: reuse and redistribution | Permission to reuse or redistribute: not found in the sources read | Permission to reuse or redistribute: not found in the sources read |
| Authentication and token need | The probe, both retrievals and one record request succeeded with no token [L1, L2, L3]. Other operations: not tested. See "Usage notes" on tokens | The probe, both retrievals and one record request succeeded with no token [L1, L2, L4]. Other operations: not tested. See "Usage notes" on tokens |
| Rate limits | Not found in the sources read. A cap on the size of one reply is under "Usage notes" | Not found in the sources read. A cap on the size of one reply is under "Usage notes" |
| Formats | The run parsed the replies as JSON [L1, L3]. Other formats: not found in the sources read | The run parsed the replies as JSON [L1, L4]. Other formats: not found in the sources read |
| Query and selection rule | `matters?$filter=MatterId gt 0&$orderby=MatterId asc&$top=50&$skip=0` (URL-encoded in the request); one request per retrieval [L3]. See "Selection rule" | `matters?$filter=MatterId gt 0&$orderby=MatterId asc&$top=50&$skip=0` (URL-encoded in the request); one request per retrieval [L4]. See "Selection rule" |
| Link kind | API record address, `.../v1/charlottenc/matters/<MatterId>`, not a public web page. The link for ID 1626 returned the same matter; the other links were not requested [L1] | API record address, `.../v1/austintexas/matters/<MatterId>`, not a public web page. The link for ID 1637 returned the same matter; the other links were not requested [L1] |
| Retrieval outcome: run 1 (time, result) | 2026-12-11T00:37:53Z: success, 50 records, 50 unique IDs [L3] | 2026-12-11T00:37:56Z: success, 50 records, 50 unique IDs [L4] |
| Retrieval outcome: run 2 (time, result) | 2026-12-11T00:37:54Z: success, 50 records, 50 unique IDs, same ID set as run 1 [L1, L3] | 2026-12-11T00:37:58Z: success, 50 records, 50 unique IDs, same ID set as run 1 [L1, L4] |
| Failures | The deliberate timeout was not shown: `network_error` [L5]. See "Failures" | No failure recorded; the timeout case was not made for this city [L1]. See "Failures" |
| Sources (address, fetch time, sha256) | [L6], [L7], [L8]; the city page search is under "Sources" | [L6], [L7], [L9]; the city page search is under "Sources" |

## Access terms

**Status: no terms of use found.**

- The run found no link mentioning "term" on the saved Help page: `terms_links_found` is empty [S1, S5].
- `run_report.json` records `terms_status` "no terms of use found" and `terms_evidence` "PM planner read read_legistar_terms.md sha256 d5cb08eeedfe38593a5fc1f06bc8156ae28a06ea65f6e6c994ac7bda5597c811" [S5]. That read is `read_legistar_terms.md`, sha256 `d5cb08eeedfe38593a5fc1f06bc8156ae28a06ea65f6e6c994ac7bda5597c811`. It is kept outside this repository and was not opened when this table was filled. The script holds this text as a constant: it records it whenever its link search finds nothing.
- When this table was filled, the saved Help page showed a list of API operations with short descriptions, one introductory sentence and no terms text [S1]. The usage-notes page states no terms of use [S2]. The two city site pages were searched for terms, privacy, legal, licence and copyright wording, not read in full; the search showed no terms of use [S3, S4].
- The same PM planner read, as recorded in the team's decision ledger E-0028, also looked at Granicus's own site and found its contracts page and the Terms of Use of granicus.com only. The ledger does not record either as covering the Legistar Web API, and neither was found to.
- **"No terms found" is not permission.** It does not show that retrieval, reuse or redistribution is allowed. Permission to reuse or redistribute is not found in the sources read.
- The usage-notes page has the footer "© 2026 - Granicus" [S2]. The sources read do not say what it covers.

## Usage notes

From the API's Examples page [S2], saved in place of a terms page. It states these for the API in general, not for one city.

| Subject | What the page says |
|---|---|
| Size of a reply | "queries replies are limited to 1000 responses". It suggests paging with `$top` and `$skip` |
| Tokens | "Some clients require use of an API Token". For an unauthorized reply to a read operation, it refers the reader to that client for its token policy |
| What reading returns | Items "marked as public and available for view on InSite" |
| Load | It says that limiting queries by paging and filtering reduces server load and response time. It gives no number of requests per period |
| Paging stability | For "an especially busy site", it says ordering by item IDs and paging with a greater-than filter "may be more stable" |

## Selection rule

The run took the first 50 matters with `MatterId` above 0 in ascending `MatterId` order. For each city, both retrievals gave the same 50 IDs [S5, and the `ids.txt` files]. The two retrievals were seconds apart, so they do not show that the set stays the same over a longer time. That it stays the same when new matters are published rests on an assumption not verified by the sources read: new matters get higher IDs. Each retrieval needed one request, so paging past the first page was not exercised. The script pages with `$skip`, not with the greater-than filter that the Examples page mentions.

## Failures

| Run (stamp) | Step | Result |
|---|---|---|
| `20261201T000118Z` | `page:terms` | `terms_link_not_found`: the Help page had no terms link, and the script of that time (sha256 `298769c09ad05af1cc8f31ea9d4e4531b7a163fc32d88e488d57fe9b85338c74`) stopped before retrieval. The probe had chosen Madison and Seattle. Retrieval and the failure case were not run [R1] |
| `20261201T033943Z` | failure case, Madison | A request made on purpose with a 0.001 second timeout and no retry. It timed out and was reported as `timeout`, outcome `handled` [S9]. It shows handling of a client-side timeout only |
| `20261211T000520Z` | failure case, Madison | The same request. It did not time out: `failure_class` `network_error`, outcome `not_shown`, so the step and the run's outcome are `failure` (`L323_run/20261211T000520Z/run_report.json`, lines 46-52) |
| `20261211T003739Z` | failure case, Charlotte | The same request. It did not time out: `failure_class` `network_error`, `error_type` `URLError`, `reason_type` `OSError`, outcome `not_shown`, so the step and the run's outcome are `failure` [L5]. The script counts only `timeout` as handled (`connectors/validate_legistar.py`, lines 735-746). Retrieval succeeded for both cities [L1], and the validation rule of ADR-0010 (rule 1) names no failure-case step |

On 2026-12-11 the 0.001 second request gave `network_error`, not `timeout`, in 2 of 2 runs (`fail_timeout/run_summary.json` of each). The later run records `URLError` and `OSError`; the earlier run's record has no error type field. The sources read do not say why.

A token refusal (HTTP 401 or 403) on a matters request did not occur in these runs. The offline tests use made-up responses and show nothing about the real service.

## Held records

For each retrieval, `matters.jsonl` (municipality, source ID, source link and retrieval time) is held on disk and not committed. Each `run_summary.json` gives its sha256. The source IDs are committed in `ids.txt`.

## Sources

Pages are third-party text. The whole pages are kept outside this repository. Their entries are in `docs/data/L323_sources/20261201T033943Z/sources.json` (sha256 `99079ff712abbea2e13b79c3650aae79e628a32230f82bfcfe8acefdb3f5ec92`). All answered HTTP 200.

| Key | Address | Fetch time (UTC) | sha256 |
|---|---|---|---|
| S1 | `https://webapi.legistar.com/Help` (`help.page`) | 2026-12-01T03:39:57Z | `9f2193296fc70184f30822d0a021508bb64d8d428dc0d42d67c1484acb98df64` |
| S2 | `https://webapi.legistar.com/Home/Examples` (`examples.page`) | 2026-12-01T03:39:58Z | `8a8b8b46f0ba5681835203a6bd6fb1601f943d0c3ed29901394e4dac22219109` |
| S3 | `https://madison.legistar.com/`, which ended at `https://madison.legistar.com/Calendar.aspx` (`site_madison.page`) | 2026-12-01T03:39:59Z | `286575e1f2e455974f482e038984b694aac0e8468498bafafcaf80d43defdd96` |
| S4 | `https://seattle.legistar.com/` (`site_seattle.page`) | 2026-12-01T03:40:02Z | `e00e216366c292c6087a2f0c586b82c69f7310c447b5dc3356f57224eea1d381` |

Run records, under `docs/data/`:

| Key | File |
|---|---|
| S5 | `L323_run/20261201T033943Z/run_report.json`, sha256 `092d1650d86007663398c3d5bbe994f733c5c24663afa804c5348bd93165b7a3` |
| S6 | `L323_run/20261201T033943Z/probe.json`, sha256 `2fc9d9c1d7822ad6743c2692842ebcfbed89495f5bdb0e202be80cc91fe420b3` |
| S7 | `L323_run/20261201T033943Z/madison/run1/run_summary.json` and `madison/run2/run_summary.json` |
| S8 | `L323_run/20261201T033943Z/seattle/run1/run_summary.json` and `seattle/run2/run_summary.json` |
| S9 | `L323_run/20261201T033943Z/fail_timeout/run_summary.json` |
| R1 | `L323_run/20261201T000118Z/run_report.json`, sha256 `da4bae7929ea223a87332ef4cc2fed0d3b680c698d86a650f8df499274543a58` |
| R2 | `L323_run/20261201T000118Z/probe.json` |

L361 run records and pages (the "Additional municipalities (L361)" rows), under `docs/data/`:

| Key | Source |
|---|---|
| L1 | `L323_run/20261211T003739Z/run_report.json` |
| L2 | `L323_run/20261211T003739Z/probe.json` |
| L3 | `L323_run/20261211T003739Z/charlottenc/run1/run_summary.json` and `charlottenc/run2/run_summary.json` |
| L4 | `L323_run/20261211T003739Z/austintexas/run1/run_summary.json` and `austintexas/run2/run_summary.json` |
| L5 | `L323_run/20261211T003739Z/fail_timeout/run_summary.json` |
| L6 | `https://webapi.legistar.com/Help` (`help.page`), 2026-12-11T00:37:41Z, `9f2193296fc70184f30822d0a021508bb64d8d428dc0d42d67c1484acb98df64` |
| L7 | `https://webapi.legistar.com/Home/Examples` (`examples.page`), 2026-12-11T00:37:43Z, `8a8b8b46f0ba5681835203a6bd6fb1601f943d0c3ed29901394e4dac22219109` |
| L8 | `https://charlottenc.legistar.com/`, which ended at `https://charlottenc.legistar.com/Calendar.aspx` (`site_charlottenc.page`), 2026-12-11T00:37:44Z, `df0863d12f9db599da72bfb276f99652c4b858849b2cede24b3ba751686394a8` |
| L9 | `https://austintexas.legistar.com/`, which ended at `https://austintexas.legistar.com/Calendar.aspx` (`site_austintexas.page`), 2026-12-11T00:37:48Z, `9da6a970028bce43d7f3335de1661529b6be5dee72d015ce91357ddf28515180` |

The entries L6 to L9 are in `L323_sources/20261211T003739Z/sources.json`. All answered HTTP 200. The whole pages are kept outside this repository. L6 and L7 have the same sha256 as S1 and S2. The two city pages, L8 and L9, were searched for "terms of use", "terms of service", "terms and conditions", "privacy", "legal", "licen" and "copyright", case-insensitive, not read in full: each search found 0 matching lines.
