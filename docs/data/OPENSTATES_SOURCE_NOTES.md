# State source: Open States API and bulk data (Wisconsin, Washington, Georgia, North Carolina, Texas, Florida)

**Status: two runs succeeded on 2026-12-09 with the same 50 identifiers (ticket L325, Phase C).** The results, and the secret scan, are under "Results". This is not a legal review and it grants no permission to reuse anything.

A fact with no source reads "not found in the sources read", never "none". The saved pages are the owner's saves; they are kept outside this repository. Their file names and sha256 are under "Sources". The date each was saved: not found in the sources read (the owner's address lists hold addresses only).

## State and session

- **Choice:** Wisconsin, "Wisconsin 2023-2024 Regular Session" (`openstates_session_csv_listing.html:6477`, under the Wisconsin heading at line 6441), as the bulk CSV.
- **Why this state:** Madison is a validated municipality (`docs/data/LEGISTAR_SOURCE_TERMS.md`), so one product set gets both sources. The selection criteria are the software design document's: the source (API and bulk) and access terms, authentication, rate limits, formats and repeatable retrieval (`docs/design/SOFTWARE_DESIGN_DOCUMENT.md` lines 155 and 159).
- **Why this session:** its files were last updated in early 2025. That points to a settled session; no page read says the session is finished.
- **Format:** CSV, which the standard library reads.
- **Ranked fallback states:** "Washington 2023-2024 Regular Session" (listing line 6215), then "Texas 88th Legislature (2023)" (listing line 5551). Outcome: Wisconsin was kept. Its session was found and both runs on 2026-12-09 succeeded, so the fallback states were not used and no state was dropped.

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
| Limit headers observed in a run | not recorded: the script keeps no response header except `Retry-After` on a 429. No 429 occurred, and `retry_after` is `null` in both run reports |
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
| Selection | offline, before the key is read: the session's identifiers from the bulk file, duplicates dropped, sorted as text; N is the count; positions `floor(i × N / 50)` for i = 0 to 49 |
| Retrieval | five `/bills` requests, ten identifiers each: the session, one `identifier` pair per bill, `per_page=10`, `page=1`; no `sort`, no `include`. Each answer must hold exactly the ten requested identifiers on one page |
| Page size default on `/bills` | 10 |
| Sort used | none |
| Sample | positions 1, 6, 11, 16, 21, 26, 31, 36, 41 and 46 of the 50 identifiers sorted as text |
| Tie order | not found in the sources read |

**Why the paged sort was dropped.** The documented `sort` options are `updated_asc`, `updated_desc`, `first_action_asc`, `first_action_desc`, `latest_action_asc` and `latest_action_desc` (`openstates_openapi.json`). Each names one date field and a direction. Tie order: not found in the sources read. On 2026-12-09 both runs of an earlier script, which paged `/bills` with `sort=first_action_asc`, stopped with `repeated_bill`: six of the ten page-3 rows repeated page-2 rows. The cause is not established. The selection above no longer depends on the API's order across pages.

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

How values are compared: a string stays as it is; `null` or an absent field is empty; any other value is compact JSON; a CSV cell is used as it is. A result is `same`, `differs`, `missing_in_bulk` or `missing_in_api`. In the API, `classification`, `subject` and `jurisdiction` hold list or object values. A difference of format shows as `differs`, and nothing is normalized. In the Wisconsin runs (ticket L325), `classification` and `jurisdiction` differ for all ten samples and `subject` is the same. The values are not kept here, but in review the cause of these two differences was read from their hashes. See "Further states".

Each entry of a run's `sample_comparison.json` holds exactly five keys: `identifier`, `field`, `result`, `live_sha256` (the sha256 of the API value) and `bulk_sha256` (the sha256 of the bulk cell, `null` when the bill is missing from the bulk data).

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
| Script sha256 | `512fe8277f94fce6c515becf07c3fe2fd1fde6f596fff2d150365007c09cdb42`, in both run reports |
| Run 1: stamp, result, bills | `20261209T165752Z`: success, all steps successful, 50 bills from the API, 2655 bulk identifiers, 7 requests |
| Run 2: stamp, result, bills | `20261209T170040Z`: success, all steps successful, 50 bills from the API, 2655 bulk identifiers, 9 requests |
| Same identifiers in both runs | yes: `compare_20261209T165752Z_20261209T170040Z.json` holds `"same_identifiers": true` and `"differing_identifiers": []`. Both `ids.txt` have sha256 `0eb6ac9943e67754850b0f23896e35d1f90ea5fe48c23f598cde6b321723759e` |
| Sample comparison summary | ten sample bills, five fields each: 30 `same`, 20 `differs`, none missing. `id`, `title` and `subject` are the same for all ten. `classification` and `jurisdiction` differ for all ten. Both runs' `sample_comparison.json` are byte-identical |
| Secret scan | passed: Gitleaks 8.30.1 with the repository's `.gitleaks.toml`, on the branch head `9bef3b8f` before its merge as pull request #182: a history scan (35 commits) and a directory scan, each "no leaks found" |
| Failures | none in the two runs above. Why run 2 made 9 requests against run 1's 7 is not recorded in its report |

**Earlier runs.** Earlier scripts were run on 2026-12-09 before these two. Two runs of the paged script (sha256 `5ecfe741ff931d28317dac88da97ee6a4f9f121fb69ed6fff02ab7ae34d2dd82`) failed with `repeated_bill` (see "Why the paged sort was dropped"). Two successful runs of the script before the digest key was renamed (sha256 `303c099f0a69b0cbf188df57a9a8aa0cd403563eb88b4cdde158992033521e27`) gave the same identifiers and the same result counts as the runs above. None of those runs' files is committed here; they are kept outside this repository as the owner's run evidence.

## What is committed

Under `docs/data/L325_run/`:
- each of the two runs' report, summary, identifiers and sample comparison;
- the comparison of the two runs.

They hold identifiers, field names, results, counts and hashes. No bill title or text, no person's name, no raw answer, no differing value and no bulk file is committed.

## Further states (ticket L365)

**Status: on 2026-12-23 each of the five states had two successful runs with the same 50 identifiers (ticket L365).** Each state has its own section below. Each run retrieves 50 bills by identifier and compares five fields of ten of them with the bulk file. The runs do not map bills to civic records, and they grant no permission to reuse anything.

The script holds one row per state (`STATES` in `connectors/validate_openstates.py`). Each of these five rows holds its own bulk file's size, sha256 and member sizes. The member read ends `_bills.csv`, except for Texas, where it ends `_88_bills.csv` because two Texas member names end `_bills.csv`. The columns are those under "Field mapping". Selection, retrieval and sample are as under "Retrieval", with each state's own name and session. A run passes the session step only where the bulk rows hold one `session_identifier` value and it equals the API session's identifier or name, with or without the state's name in front. The script has changed since the L325 runs, so the script sha256 under "Results" is the earlier script's.

Each run was followed by a search for the API key, made by a program outside this repository. It covered the run's printed output, the run's own folder of raw answers, and the files of the working copy that had changed since the run began. It found the key in nothing that it read. In each of the ten runs it could not read 1078 files, so those were not checked. The program keeps only their number, so it is not known which files they are or of what kind. In review, a second search of the 45 run files that are kept here found no key.

The `differs` counts below are given by field. The values are not kept here, but in review the cause for two fields was read from their hashes. For `classification` both sides hold the same list: the API text has double quotes and the bulk cell single quotes. For `jurisdiction` the API text is the whole object, and the bulk cell holds only the state's name. This was checked for every sample of the Wisconsin, Washington, Georgia, North Carolina, Texas and Florida runs. Where `subject` differs, no cause is established.

The sessions are read from `openstates_session_csv_listing.html`. A settled session is preferred, as for Wisconsin above. No page read says that any of these sessions is finished, and the listing gives no end date and no bill count.

| State (`--state`) | Session, listing line | Listing "updated", as saved | Why this session |
|---|---|---|---|
| Washington (`washington`) | "Washington 2023-2024 Regular Session", 6215 | 2025-06-11 | ranked first fallback above; 2025-2026 is listed separately (6224) |
| Georgia (`georgia`) | "Georgia 2023-2024 Regular Session", 1745 | 2024-12-11 | the latest regular session listed before 2025-2026 (1754) |
| North Carolina (`north_carolina`) | "North Carolina 2023-2024 Session", 4515 | 2025-01-14 | the latest session listed before 2025-2026 (4524) |
| Texas (`texas`) | "Texas 88th Legislature (2023)", 5551 | 2023-06-27 | ranked second fallback above; whether that date is well after the session ended is not established |
| Florida (`florida`) | "Florida 2023 Regular Session", 1542 | 2024-03-07 | same years as the other four; its update in 2024, the year after the session, points to a settled session, while the 2024 and 2025 regular sessions (1569, 1578) were each last updated within their own year (2024-08-16, 2025-08-22); no page read says when a Florida session ended |

Licence per listing entry: the bulk page says "public domain dedication unless otherwise noted". For each of the five entries, an "otherwise noted" text: none seen in the lines read. The Terms of Use above are not per state.

## Washington (ticket L365)

| Item | Value |
|---|---|
| Session in the API | "2023-2024 Regular Session", identifier `2023-2024` |
| Bulk file: listing entry | "Washington 2023-2024 Regular Session", updated 2025-06-11 as saved, not re-read live |
| Bulk file: size, sha256 | 47536140 bytes, `7957bb5d614246d7f5236a75aff605faa7abec7d1eb4713e9f9183199e158f3b` |
| Script sha256 | `fbe9c0c68b860354ef77dc3bde8695d1da08983a97e212cff06a33eb1ccb16fb`, in both run reports |
| Run 1: stamp, result, bills | `20261223T190314Z`: success, all steps successful, 50 bills from the API, 3093 bulk identifiers, 7 requests |
| Run 2: stamp, result, bills | `20261223T190459Z`: success, all steps successful, 50 bills from the API, 3093 bulk identifiers, 7 requests |
| Same identifiers in both runs | yes: `compare_20261223T190314Z_20261223T190459Z.json` holds `"same_identifiers": true` and `"differing_identifiers": []`. Both `ids.txt` have sha256 `8dcfa8e35b2a5032bc22dcadcb0e3266242ec76cd049248b13729f80e7811da8` |
| Sample comparison summary | ten sample bills, five fields each: 30 `same`, 20 `differs`, none missing. `id`, `title` and `subject` are the same for all ten. `classification` and `jurisdiction` differ for all ten. Both runs' `sample_comparison.json` are byte-identical |
| Failures | none in the two runs |

## Georgia (ticket L365)

| Item | Value |
|---|---|
| Session in the API | "2023-2024 Regular Session", identifier `2023_24` |
| Bulk file: listing entry | "Georgia 2023-2024 Regular Session", updated 2024-12-11 as saved, not re-read live |
| Bulk file: size, sha256 | 57060028 bytes, `da2dc819ae05a0af7b1f7b97445b6e205fa574b7339d6773ce542cec95e45b8a` |
| Script sha256 | `fbe9c0c68b860354ef77dc3bde8695d1da08983a97e212cff06a33eb1ccb16fb`, in both run reports |
| Run 1: stamp, result, bills | `20261223T190647Z`: success, all steps successful, 50 bills from the API, 4723 bulk identifiers, 6 requests |
| Run 2: stamp, result, bills | `20261223T190826Z`: success, all steps successful, 50 bills from the API, 4723 bulk identifiers, 6 requests |
| Same identifiers in both runs | yes: `compare_20261223T190647Z_20261223T190826Z.json` holds `"same_identifiers": true` and `"differing_identifiers": []`. Both `ids.txt` have sha256 `4f9dda90ceebd759c7c1f9849e2e8ae1670c1c58d607462c044654bd5e313037` |
| Sample comparison summary | ten sample bills, five fields each: 30 `same`, 20 `differs`, none missing. `id`, `title` and `subject` are the same for all ten. `classification` and `jurisdiction` differ for all ten. Both runs' `sample_comparison.json` are byte-identical |
| Failures | none in the two runs |

## North Carolina (ticket L365)

| Item | Value |
|---|---|
| Session in the API | "2023-2024 Session", identifier `2023` |
| Bulk file: listing entry | "North Carolina 2023-2024 Session", updated 2025-01-14 as saved, not re-read live |
| Bulk file: size, sha256 | 20691722 bytes, `22a26e28ad410e6075f1be3c5a59f57f26245e12ef3ded076922427c8c028002` |
| Script sha256 | `fbe9c0c68b860354ef77dc3bde8695d1da08983a97e212cff06a33eb1ccb16fb`, in both run reports |
| Run 1: stamp, result, bills | `20261223T191005Z`: success, all steps successful, 50 bills from the API, 2005 bulk identifiers, 6 requests |
| Run 2: stamp, result, bills | `20261223T191143Z`: success, all steps successful, 50 bills from the API, 2005 bulk identifiers, 6 requests |
| Same identifiers in both runs | yes: `compare_20261223T191005Z_20261223T191143Z.json` holds `"same_identifiers": true` and `"differing_identifiers": []`. Both `ids.txt` have sha256 `9029d41519641dc28c9c45fe19b55522b163c01c49e277f480a0fc16010e6156` |
| Sample comparison summary | ten sample bills, five fields each: 20 `same`, 30 `differs`, none missing. `id` and `title` are the same for all ten. `classification`, `subject` and `jurisdiction` differ for all ten. Both runs' `sample_comparison.json` are byte-identical |
| Failures | none in the two runs |

## Texas (ticket L365)

| Item | Value |
|---|---|
| Session in the API | "88th Legislature (2023)", identifier `88` |
| Bulk file: listing entry | "Texas 88th Legislature (2023)", updated 2023-06-27 as saved, not re-read live |
| Bulk file: size, sha256 | 56768783 bytes, `9712b355665973d9415e2da190029f0cfd2792154ef2d7dac5902aecdd704698` |
| Script sha256 | `fbe9c0c68b860354ef77dc3bde8695d1da08983a97e212cff06a33eb1ccb16fb`, in both run reports |
| Run 1: stamp, result, bills | `20261223T191323Z`: success, all steps successful, 50 bills from the API, 11809 bulk identifiers, 6 requests |
| Run 2: stamp, result, bills | `20261223T191502Z`: success, all steps successful, 50 bills from the API, 11809 bulk identifiers, 6 requests |
| Same identifiers in both runs | yes: `compare_20261223T191323Z_20261223T191502Z.json` holds `"same_identifiers": true` and `"differing_identifiers": []`. Both `ids.txt` have sha256 `f294ff7e2b59eff5f006ef0690bbb64a367c58ce91a5ee4446633d0323cbbd09` |
| Sample comparison summary | ten sample bills, five fields each: 20 `same`, 30 `differs`, none missing. `id` and `title` are the same for all ten. `classification`, `subject` and `jurisdiction` differ for all ten. Both runs' `sample_comparison.json` are byte-identical |
| Failures | none in the two runs |

## Florida (ticket L365)

| Item | Value |
|---|---|
| Session in the API | "2023 Regular Session", identifier `2023` |
| Bulk file: listing entry | "Florida 2023 Regular Session", updated 2024-03-07 as saved, not re-read live |
| Bulk file: size, sha256 | 30013509 bytes, `29e7079937a2c4919e66652bbe9d1d3521c989d822152b779861b3d286dea2a8` |
| Script sha256 | `fbe9c0c68b860354ef77dc3bde8695d1da08983a97e212cff06a33eb1ccb16fb`, in both run reports |
| Run 1: stamp, result, bills | `20261223T191642Z`: success, all steps successful, 50 bills from the API, 1867 bulk identifiers, 6 requests |
| Run 2: stamp, result, bills | `20261223T191822Z`: success, all steps successful, 50 bills from the API, 1867 bulk identifiers, 6 requests |
| Same identifiers in both runs | yes: `compare_20261223T191642Z_20261223T191822Z.json` holds `"same_identifiers": true` and `"differing_identifiers": []`. Both `ids.txt` have sha256 `e22ee0cba9031ae77b61e7944ba2e2c6e1da7756ea4646d89860fcb585cc9a07` |
| Sample comparison summary | ten sample bills, five fields each: 20 `same`, 30 `differs`, none missing. `id` and `title` are the same for all ten. `classification`, `subject` and `jurisdiction` differ for all ten. Both runs' `sample_comparison.json` are byte-identical |
| Failures | none in the two runs |

## What is committed for the further states

Under `docs/data/L365_run/<state>/`:

- each of the two runs' report, summary, identifiers and sample comparison;
- the comparison of the two runs.

They hold bill identifiers, field names, results, counts, hashes, times, state and session names and the Python version. No bill title or text, no person's name, no raw answer, no differing value and no bulk file is committed.

## Sources

| File | Address | Date saved | sha256 |
|---|---|---|---|
| `openstates_api_v3_docs.html` | `https://docs.openstates.org/api-v3/` | not found in the sources read | `60d794fef8e3e6f6a14df91f65e109cf77281f8115e174f51b86a46f540b2de0` |
| `openstates_bulk_page.html` | `https://open.pluralpolicy.com/data/` | not found in the sources read | `0de1f9c805fc518deec62f460a04e59e2c8a9da2a07d93df47306cdf9324a518` |
| `openstates_terms_1.html` | `https://open.pluralpolicy.com/tos/` | not found in the sources read | `047d4e6a2d6391498b84849b4fe9db57d4b5abe9bda095a51a1dfcf500a989e9` |
| `openstates_session_csv_listing.html` | `https://open.pluralpolicy.com/data/session-csv/` | not found in the sources read | `7d98233c8480eda906b8ca59ac622eac6f2576f6c1dd6911b0c0d1c6bfbd9db7` |
| `openstates_api_changelog.html` | `https://docs.openstates.org/api-v3/changelog/` | not found in the sources read | `f19aa8d95084f753cfcdf8b7c8890a2a15dede6045d89075bcc3246964b2c729` |
| `openstates_openapi.json` | `https://v3.openstates.org/openapi.json` | not found in the sources read | `6d7f86636f9d4e4fe9fdb7623eb8090800121fd0f1fde825fd7e6409b111c9af` |

The addresses are those in the owner's `saved_addresses.txt` and `saved_addresses_bulk2.txt`; which line belongs to which file is read from the names. The `Bill` field names and the paging members the script reads are those of `openstates_openapi.json`.
