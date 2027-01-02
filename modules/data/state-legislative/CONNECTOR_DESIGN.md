# Open States connector: design (L331, issue #120)

Method: `/engineering:system-design`; tests by `/engineering:testing-strategy`.

**State:** Lines marked **WAITS** depend on an open input; lines marked **[P]** are a proposal of this design.

## 1. What it does

It gets up to *n* bills of one state's session from the Open States API v3 and hands them on as civic records (L327 v0.2) to L330's normalization step. When the API answers HTTP 429, it reads the same bills from a bulk file it was handed as bytes.

```
KeyProvider -> ApiClient --(limited)--> BulkReader -> mapper -> L327 records -> L330 step
```

| part | file | job |
|---|---|---|
| ports | `OpenStatesPorts.kt` | `KeyProvider`, `HttpTransport`, `UtcClock`, `BulkFile`, `OpenStatesEntry`, `BulkColumns` |
| client | `OpenStatesClient.kt` | paging, key header, redirect refusal, 429 fallback, `BulkReader` (CSV) |
| mapper | `OpenStatesMapper.kt` | bill → `ConnectorRecord` (L330's input) |
| errors | `OpenStatesErrors.kt` | the failure class names |
| adapter | `OpenStatesSourceConnector.kt` | L334's `SourceConnector` port; **WAITS OI-4**. OpenStatesSourceConnector is held out of L331's commit until L334's branch exists |
| model | `open_states_model.py` | the same rules in standard-library Python, for the offline tests |

## 2. Requirements

**Functional** (the ticket's rules):

- No key (absent, empty or whitespace only): the named error `no_key`, no crash, and **no request**.
- The key goes only in the `X-API-KEY` header, only over HTTPS to `v3.openstates.org`. It's never in an address, a log, a stored record or an error text.
- Redirects are refused, not followed.
- HTTP 429 means "limited": no retry; the bulk bytes supply the records. With no bulk bytes, the result is `http_429` with path `none`.
- HTTP 401 and 403 are key faults and never fall back.
- An empty answer is a success with no records. Fewer bills than wanted is a success.
- The result is `(records, failure class or none, path)`, where path is `api`, `bulk` or `none`.

**Non-functional:**

- No network code in `src/main`: the transport is injected. `src/test` has some, for the real-data check (`livecheck/LiveTransport.kt`). No HTTP library is in the catalog.
- No retry or back-off of any kind [P]. The ticket names no retry rule other than "no retry of 429", so a timeout or a 5xx ends the run with its class.

**Constraints:**

- Android library (`civicwindow.android-library`), namespace `org.civicwindow.data.statelegislative`.
- Nobody working on this module reads, receives or types the key.

## 3. Calls

`GET https://v3.openstates.org/bills?jurisdiction=…&session=…&page=…&per_page=…`, with header `X-API-KEY`.

- Pages start at 1.
- `per_page` = min(the entry's page size, wanted). The API's default is 10 and it states no maximum.
- The connector reads `results` (a list) and `pagination.max_page`.
- It stops when:
  - it has *wanted* records;
  - a page is empty;
  - `max_page` is reached;
  - or `max_page` is missing.
- A page longer than `per_page` is `unexpected_shape`.

Each address is checked before sending. It must be `https`, with host `v3.openstates.org`, no port, no user part and no `apikey` query.

## 4. Mapping (L327 v0.2)

| record field | from | rule |
|---|---|---|
| `municipality` | the entry's `state_name` | "Wisconsin" in the settled entry, `WISCONSIN_2023_2024` (ADR 0010) |
| `source_id` | bill `id` | `^\S+$`; must start `ocd-bill/` (**OI-5**: the shape is taken from the record address `/bills/ocd-bill/{uuid}`) |
| `source_link` | `https://v3.openstates.org/bills/` + `id` | built, never fetched, no key part |
| `retrieved_at` | API: the clock after each reply. Bulk: `obtained_at`, when the file was obtained, never when parsed | UTC to the second |
| `jurisdiction_kind` | the constant `state` | |
| `item_identifier` | bill `identifier` | `^\S+( \S+)*$` (settled by ADR 0011) |
| `title` | bill `title` | cleaned by L373's shared rule; left out, record kept, when missing; a non-string title stops with `unexpected_shape` |
| `official_page_link` | never written | `openstates_url` is Open States' page, not the government's |

**Only a title is cleaned (L373's shared rule); nothing else is stripped or repaired.** A single space between non-space parts of an identifier is kept as written. An identifier with any other whitespace (a leading, trailing or repeated space, a tab, a no-break space or another whitespace character) ends the run with `identifier_whitespace`.

**OP-1, settled:** a string title is cleaned by L373's shared rule. A title that is still missing is left out, and the record is kept. A title that isn't a string stops the run with `unexpected_shape`, because the source's format has changed.

## 5. Bulk

- The bulk file is a CSV per session.
- **Headers:** `id`, `identifier` and `title`, in the member whose name ends `_bills.csv` (`docs/data/OPENSTATES_SOURCE_NOTES.md`, lines 82, 84 and 85). `BULK_COLUMNS` (Python) and `BulkColumns.OPEN_STATES_CSV` (Kotlin) hold them and are the default. A file without one of them fails `bulk_unmapped`.
- Most tests pass a synthetic column map with synthetic header names; the default-column tests pass none.
- The first *wanted* rows are taken in file order.
- **Malformed rows [P]:** read as the model's `csv.DictReader` reads them, in both the model and the Kotlin. The ticket has no rule for them, so the model's reading is taken:
  - an empty line is skipped;
  - a short row's missing cells are absent: no `id` or `identifier` gives `missing_field`, and no title is left out;
  - cells past the header are ignored.
- **Parsing [P]:** both sides read the file as Python's non-strict `csv` reader does, and both read the whole file before mapping any row. No ticket line asks for a strict reader.
  - A quote left open takes in the rest of the text, line breaks included, and is saved as the last field. It is not a failure.
  - A field longer than 131072 code points (`csv.field_size_limit()`'s default) is `bad_data`. Model: `BULK_FIELD_LIMIT`; Kotlin: `BulkReader.FIELD_LIMIT`. Because both sides read the whole file first, such a field after the wanted rows also gives `bad_data`.
  - The header is read inside the same `try` as the rows, so a `csv.Error` there is `bad_data` too.
  - **[GK]:** the field limit is the one `csv.Error` known to both sides. Whether Python's non-strict reader raises any other `csv.Error` on decoded text is not known here. If it does, the model gives `bad_data` where the Kotlin parses the file. The model docstring (`read_bulk`) says the same. Confirm at the first test run.
- **Header names [P]:** each mapped name must appear exactly once in the header. A missing or repeated mapped name is `bulk_unmapped`. Other names may repeat.
- A bulk read that fails returns no records, with path `bulk` [P].
- Who downloads the file, and when, is **OI-2** (the owner, within HA-20).

## 6. Failure classes

`no_key`, `http_<status>`, `redirect_refused`, `network_error`, `bad_data`, `unexpected_shape`, `missing_field`, `duplicate_ids`, `identifier_whitespace`, `bulk_unmapped`, `bad_entry`.

- An error's text is its class name only.
- A transport's own exception text is never read.

## 7. Adapter (WAITS OI-4)

OpenStatesSourceConnector is held out of L331's commit until L334's branch exists. As designed, `OpenStatesSourceConnector` implements L334's `SourceConnector`:

- `supportsMark = false`, because the tie order is not stated;
- `since` is accepted and unused.

It returns `OpenStatesBatch(ConnectorResult, path)` as the `CollectedBatch`.

**Source:** L334's `RefreshPorts.kt:13` (`interface CollectedBatch`, no members) and `:19-34`. L334 is not on role/data-platform at `ffc24924`, so OI-4 stays open until L334 is merged. The build file names the `:modules:data:refresh` project line in a comment, to be added once that module is a project.

**[P]:** the adapter asks its `BulkSource` for the file before the API call, since the file is handed over as bytes and isn't fetched.

## 8. Trade-offs

- **Injected transport, no HTTP library.**
  - For: the catalog has none; tests need no network; the app chooses the client.
  - Against: the binding must refuse redirects itself. That's stated on `HttpTransport` and tested only through the fake.
- **JSON element reader instead of `@Serializable` classes.**
  - For: no serialization plugin is needed; unknown fields are ignored.
  - Against: the field checks are hand-written, and the same checks sit in the model.
- **Hand-written CSV reader in Kotlin.**
  - For: no CSV library in the catalog.
  - Against: it covers RFC 4180 quoting only, and follows Python's non-strict reader by hand (§5).
  - The real Wisconsin header line reads with it. Revisit if a bulk file needs more than RFC 4180.
- **No retry.**
  - For: simple, and it matches "no retry of 429".
  - Against: one network fault ends the run.
  - Revisit when more runs show how often faults happen.

## 9. Open inputs and waits

| id | what | owner | here |
|---|---|---|---|
| P-1 | the state and session | L326 | settled by ADR 0010: `WISCONSIN_2023_2024` |
| input 48 | bulk CSV headers | L325 | settled: `BULK_COLUMNS`, `BulkColumns.OPEN_STATES_CSV` |
| OI-1 | key source on a device | Android | `KeyProvider` binding |
| OI-2 | bulk download | owner (HA-20) | `BulkSource` binding |
| OI-3 | whitespace in identifiers | L325 | settled by ADR 0011: single inner spaces are accepted; any other whitespace is an `identifier_whitespace` stop |
| OI-4 | `CollectedBatch` fields | L331 at dev start | `OpenStatesSourceConnector.kt`; OpenStatesSourceConnector is held out of L331's commit until L334's branch exists |
| OI-5 | the `id` shape | L325 | `ocd-bill/` check |
| OP-1 | a title the schema refuses | settled | cleaned; left out when missing |
| HA-20 | ≥ 50 real bills; ten-identifier comparison on real data | owner | met by the run of 2026-12-23 |
| HA-21 | secret scan before any push | owner | AC 3 |

## 10. Tests

- **`tests/test_open_states_model.py`** (pytest, offline). It covers the ticket's test list:
  - no key, and a whitespace-only key;
  - header only;
  - no key in error text;
  - redirect refused;
  - 429 to bulk, no retry;
  - 401 and 403 no fallback;
  - 429 with no bulk;
  - fewer than wanted;
  - empty answer;
  - ten identifiers equal;
  - records pass the L327 checker.

  Beyond that list, it adds:
  - stop at the wanted count;
  - the default column map, with the real headers and with other headers;
  - identifiers never repaired (OI-3, OI-5): an identifier such as "AB 1" is accepted as written, and one with a repeated, leading or trailing space, a no-break space or U+001F is refused ([GK]);
  - line breaks other than `\n` (`\r`, U+2028, U+0085) in a title become one space (L373);
  - duplicate ids;
  - malformed bulk rows, an open quote, and the field limit before and after the wanted row;
  - a repeated mapped header name;
  - the field limit is Python's default;
  - the address guard;
  - the Kotlin text carries the same names.
- **`src/test/kotlin/.../OpenStatesClientTest.kt`**: the same cases in JUnit 4 with `runTest`. Two are left out because only Python can run them: the L327 checker test and the Kotlin-text test.
- **Regex parity [GK]:** the Kotlin patterns spell Python's `\S` out as a class of escapes (`ITEM_ID_CHAR` in `OpenStatesMapper.kt`), with no regex flag, and write Python's `.` as `[^\n]`. Confirm at the first compile and test run.

**A green run would show only that the rules agree with synthetic data.** It wouldn't show anything about the real API, the real bulk file or the Kotlin.
