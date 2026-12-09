# State source: Open States API and bulk data (Wisconsin)

**Status: script and field mapping in, no run yet (ticket L325, Phase B).** No run has happened, so no result is claimed here. Rows marked "Phase B" are not yet filled; rows marked "Phase C" are filled after the runs. This is not a legal review and it grants no permission to reuse anything.

A fact with no source reads "not found in the sources read", never "none". The saved pages are the owner's saves; they are kept outside this repository. Their file names and sha256 are under "Sources". The date each was saved is not yet recorded here (Phase B).

## State and session

- **Choice:** Wisconsin, "Wisconsin 2023-2024 Regular Session" (`openstates_session_csv_listing.html:6477`, under the Wisconsin heading at line 6441), as the bulk CSV.
- **Why this state:** Madison is a validated municipality (`docs/data/LEGISTAR_SOURCE_TERMS.md`), so one product set gets both sources. The selection criteria are the software design document's: the source (API and bulk) and access terms, authentication, rate limits, formats and repeatable retrieval (`docs/design/SOFTWARE_DESIGN_DOCUMENT.md` lines 155 and 159).
- **Why this session:** its files were last updated in early 2025. That points to a settled session; no page read says the session is finished.
- **Format:** CSV, which the standard library reads.
- **Ranked fallback states:** "Washington 2023-2024 Regular Session" (listing line 6215), then "Texas 88th Legislature (2023)" (listing line 5551). Outcome of the ranked list and any dropped state, with its reason: Phase C.

## What was read from the saved pages

| Fact | Where |
|---|---|
| The API's root address is `https://v3.openstates.org/` | `openstates_api_v3_docs.html:978` |
| An API key is required, sent in the `X-API-KEY` header or an `apikey` query parameter | `openstates_api_v3_docs.html:979-982` |
| Bulk data: public domain dedication unless otherwise noted; attribution appreciated | `openstates_bulk_page.html:103` |
| CSV files of all bills and votes, per session | `openstates_bulk_page.html:130` |
| CSV and JSON documentation is "TBD"; both are updated monthly | `openstates_bulk_page.html:137-139`, `:145-154` |
| The database dump: no guarantees about internal schema changes or availability; updated regularly through the month | `openstates_bulk_page.html:184-187` |
| Downloads need a login | `openstates_session_csv_listing.html:96` |
| The changelog says "add rate limiting" | `openstates_api_changelog.html:1244` |

## Terms and permission to reuse, apart from public access

"Terms of Use & Privacy Policy", effective September 15, 2021 (`openstates_terms_1.html:124`).

- It covers the API, the bulk downloads and the website (line 131).
- No attribution is required; Open States makes no copyright claim over the data it collects and publishes; no affiliation or endorsement may be implied (line 139).
- Use may be limited, and exceeding or circumventing a limit may get the user blocked (line 143). No number is given there.
- Open States may refuse the API or end access at its discretion (line 147).
- A term forbidding this use: none seen in the lines read. This is not a finding that the use is permitted.

## Rate limits and quotas

| Item | Value |
|---|---|
| Documented limit | rate limiting exists (changelog 2020.10.13, `openstates_api_changelog.html:1244`); numbers not found in the sources read |
| Documented window or response header | not found in the sources read |
| Largest `per_page` | not found in the sources read |
| Limit headers observed in a run | Phase C |
| The script's own limits | at most 20 requests in a run, at least 6 seconds apart; the spacing has no source |
| A 429 | not retried; the run stops |

## Update schedule

| Data | Value |
|---|---|
| Bulk CSV and JSON | "monthly" (`openstates_bulk_page.html:139`, `:154`) |
| Database dump | regularly through the month (`openstates_bulk_page.html:187`) |
| API | not found in the sources read |

## How the key is used

The owner keeps their own key. The script reads one environment variable, removes it from its own process, and sends the key only in the `X-API-KEY` header to `v3.openstates.org` over HTTPS. It follows no redirect. No key is in this repository.

## Retrieval

| Item | Value |
|---|---|
| Jurisdiction lookup | `/jurisdictions` with `classification=state` and `include=legislative_sessions`; default page size |
| Session | the one session whose name, with a leading `Wisconsin ` removed, equals `2023-2024 Regular Session` |
| Selection | `/bills` with the session, `sort=first_action_asc`, `per_page=10`, pages 1 to 5 |
| Page size default on `/bills` | 10 |
| Sample | positions 1, 6, 11, 16, 21, 26, 31, 36, 41 and 46 of the 50 identifiers sorted as text |
| Tie order | not found in the sources read |

## Field mapping

**Fixed from the listing of the pinned bulk file's members and header rows** (one listing, read from the zip's central directory and each CSV's first line; no other row was read). The bulk file has 14 members. The script reads the one member whose name ends `_bills.csv`; no whole member name is kept in this repository. The table is in the script as `MEMBER_SUFFIX`, `IDENTIFIER_COLUMN`, `SESSION_COLUMN` and `COMPARED_FIELDS`.

| Bulk member | Column | `Bill` field | Rule |
|---|---|---|---|
| ends `_bills.csv` | `identifier` | `identifier` | the key that joins a bulk row to an API bill |
| ends `_bills.csv` | `session_identifier` | none | the session check: every row must hold one value, equal to the API session's identifier or name |
| ends `_bills.csv` | `id` | `id` | compared |
| ends `_bills.csv` | `title` | `title` | compared |
| ends `_bills.csv` | `classification` | `classification` | compared |
| ends `_bills.csv` | `subject` | `subject` | compared |
| ends `_bills.csv` | `jurisdiction` | `jurisdiction` | compared |
| ends `_bills.csv` | `organization_classification` | none | not mapped: no `Bill` field has this name |

A column is compared only where its name is a `Bill` field name; no other pairing is guessed. `session_identifier` is not compared with `Bill.session`, because the names differ.

**Limits on the zip:** at most 14 members and 22475102 unpacked bytes, the listed count and the sum of the listed sizes (`MEMBER_SIZES` in the script). A zip outside them is refused.

How values are compared: a string stays as it is; `null` or an absent field is empty; any other value is compact JSON; a CSV cell is used as it is. A result is `same`, `differs`, `missing_in_bulk` or `missing_in_api`. In the API, `classification`, `subject` and `jurisdiction` hold list or object values. How the CSV writes those cells is not known until a run; a difference of format shows as `differs`, and nothing is normalized.

## The bulk file

| Item | Value |
|---|---|
| Listing entry | "Wisconsin 2023-2024 Regular Session", updated 2025-01-10 as saved, not re-read live |
| Size | 22477044 bytes |
| sha256 | `d97e29a3e6ac0990060abc0c9b769a734530409595be07c29acb04b753894c4d` |

Differences between the bulk rows and the API may come from timing.

## Results

| Item | Value |
|---|---|
| Script sha256 | Phase C |
| Run 1: stamp, result, bills | Phase C |
| Run 2: stamp, result, bills | Phase C |
| Same identifiers in both runs | Phase C |
| Sample comparison summary | Phase C |
| Secret scan (run by the owner) | Phase C |
| Failures | Phase C |

## What is committed

Under `docs/data/L325_run/`: each run's report, summary, identifiers and sample comparison, and the comparison of two runs. They hold identifiers, field names, results, counts and hashes. No bill title or text, no person's name, no raw answer, no differing value and no bulk file is committed.

## Sources

| File | Address | Date saved | sha256 |
|---|---|---|---|
| `openstates_api_v3_docs.html` | `https://docs.openstates.org/api-v3/` | Phase B | `60d794fef8e3e6f6a14df91f65e109cf77281f8115e174f51b86a46f540b2de0` |
| `openstates_bulk_page.html` | `https://open.pluralpolicy.com/data/` | Phase B | `0de1f9c805fc518deec62f460a04e59e2c8a9da2a07d93df47306cdf9324a518` |
| `openstates_terms_1.html` | `https://open.pluralpolicy.com/tos/` | Phase B | `047d4e6a2d6391498b84849b4fe9db57d4b5abe9bda095a51a1dfcf500a989e9` |
| `openstates_session_csv_listing.html` | `https://open.pluralpolicy.com/data/session-csv/` | Phase B | `7d98233c8480eda906b8ca59ac622eac6f2576f6c1dd6911b0c0d1c6bfbd9db7` |
| `openstates_api_changelog.html` | `https://docs.openstates.org/api-v3/changelog/` | Phase B | `f19aa8d95084f753cfcdf8b7c8890a2a15dede6045d89075bcc3246964b2c729` |
| `openstates_openapi.json` | `https://v3.openstates.org/openapi.json` | Phase B | `6d7f86636f9d4e4fe9fdb7623eb8090800121fd0f1fde825fd7e6409b111c9af` |

The addresses are those in the owner's `saved_addresses.txt` and `saved_addresses_bulk2.txt`; which line belongs to which file is read from the names. The `Bill` field names and the paging members the script reads are those of `openstates_openapi.json`.
