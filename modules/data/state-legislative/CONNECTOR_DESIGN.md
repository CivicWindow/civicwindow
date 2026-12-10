# Open States connector: design (L331, issue #120)

Method: `/engineering:system-design`; tests by `/engineering:testing-strategy`.

**State: DRAFT, L331 Phase A.** Written in exec_2's `candidate_drafts/L331/`, not in the repository. Nothing was compiled or run. Rules: T-018r1 (sha256 `1cdc2ea6…`) as T-018r2 (`4b906580…`, audit A-119) amends it. Lines marked **WAITS** depend on an open input; marked **[P]** is a proposal of this draft.

## 1. What it does

It gets up to *n* bills of one state's session from the Open States API v3 and hands them on as civic records (L327 v0.1) to L330's normalization step. When the API answers HTTP 429, it reads the same bills from a bulk file it was handed as bytes.

```
KeyProvider -> ApiClient --(limited)--> BulkReader -> mapper -> L327 records -> L330 step
```

| part | file | job |
|---|---|---|
| ports | `OpenStatesPorts.kt` | `KeyProvider`, `HttpTransport`, `UtcClock`, `BulkFile`, `OpenStatesEntry`, `BulkColumns` |
| client | `OpenStatesClient.kt` | paging, key header, redirect refusal, 429 fallback, `BulkReader` (CSV) |
| mapper | `OpenStatesMapper.kt` | bill → `ConnectorRecord` (L330's input) |
| errors | `OpenStatesErrors.kt` | the failure class names |
| adapter | `OpenStatesSourceConnector.kt` | L334's `SourceConnector` port; **WAITS OI-4**. OpenStatesSourceConnector is held out of L331's commit until L334's branch exists (R-1 (b)) |
| model | `open_states_model.py` | the same rules in standard-library Python, for the offline tests |

## 2. Requirements

**Functional** (T-018r1:20-33):

- No key: the named error `no_key`, no crash, and **no request**.
- The key goes only in the `X-API-KEY` header, only over HTTPS to `v3.openstates.org`. It's never in an address, a log, a stored record or an error text.
- Redirects are refused, not followed.
- HTTP 429 means "limited": no retry; the bulk bytes supply the records. With no bulk bytes, the result is `http_429` with path `none`.
- HTTP 401 and 403 are key faults and never fall back.
- An empty answer is a success with no records. Fewer bills than wanted is a success.
- The result is `(records, failure class or none, path)`, where path is `api`, `bulk` or `none`.

**Non-functional:**

- No network code in the module: the transport is injected. No HTTP library is in the catalog (PLAN r4 G-1: "HTTP stays no entry").
- No retry or back-off of any kind [P]. The ticket names no retry rule other than "no retry of 429", so a timeout or a 5xx ends the run with its class.

**Constraints:**

- Kotlin JVM library (`civicwindow.kotlin-library`, P11 §4a).
- Uncompiled until BLD-1 and this module's build file are both merged (T-018r2 AC 6).
- No seat reads, receives or types the key (T-018r1:61).

## 3. Calls

`GET https://v3.openstates.org/bills?jurisdiction=…&session=…&page=…&per_page=…`, with header `X-API-KEY`.

- Pages start at 1.
- `per_page` = min(the entry's page size, wanted). The API's default is 10 and it states no maximum (T-003r9:91).
- The connector reads `results` (a list) and `pagination.max_page`.
- It stops when:
  - it has *wanted* records;
  - a page is empty;
  - `max_page` is reached;
  - or `max_page` is missing.
- A page longer than `per_page` is `unexpected_shape`.

Each address is checked before sending. It must be `https`, with host `v3.openstates.org`, no port, no user part and no `apikey` query.

## 4. Mapping (L327 v0.1)

| record field | from | rule |
|---|---|---|
| `municipality` | the entry's `state_name` | **WAITS P-1** (the state, L326) |
| `source_id` | bill `id` | `^\S+$`; must start `ocd-bill/` (**OI-5**: the shape is taken from the record address, T-003r9:90) |
| `source_link` | `https://v3.openstates.org/bills/` + `id` | built, never fetched, no key part |
| `retrieved_at` | API: the clock after each reply. Bulk: `obtained_at`, when the file was obtained, never when parsed | UTC to the second |
| `jurisdiction_kind` | the constant `state` | |
| `item_identifier` | bill `identifier` | `^\S+$` (**OI-3**) |
| `title` | bill `title` | `^\S.*$`; left out when absent or empty |
| `official_page_link` | never written | `openstates_url` is Open States' page, not the government's (T-018r1:31) |

**Nothing is stripped or repaired.** An identifier with whitespace ends the run with `identifier_whitespace`. For real data, the lead stops `question` (T-018r1:32, OI-3).

**OP-1 [P], new in this draft:** a `title` the schema refuses (leading whitespace, or a line break, since `.` does not match one and a final `$` is the end of text in the checker) ends the run with `title_shape`. T-018r1 doesn't name this case. The alternative is to leave such a title out. That loses data silently, so it isn't taken without a ruling.

## 5. Bulk

- The bulk file is a CSV per session (T-003r9:102, :124).
- **WAITS input 48:** its headers are unknown until L325 reads them, so `BULK_COLUMNS` (Python) and `BulkColumns.EMPTY` (Kotlin) are empty. The bulk path fails `bulk_unmapped` until then.
- The tests pass a synthetic column map with synthetic header names.
- The first *wanted* rows are taken in file order.
- **Malformed rows (FIX1, A-131 F-2) [P]:** read as the model's `csv.DictReader` reads them, in both the model and the Kotlin. T-018r1 and T-018r2 have no rule for them (grep of both for "row", "blank", "malformed", "csv": none). So the model's reading is taken:
  - an empty line is skipped;
  - a short row's missing cells are absent: no `id` or `identifier` gives `missing_field`, and no title is left out;
  - cells past the header are ignored.
- **Parsing (FIX2, A-135 F-1 to F-3) [P]:** both sides read the file as Python's non-strict `csv` reader does, and both read the whole file before mapping any row. No ticket line asks for a strict reader.
  - A quote left open takes in the rest of the text, line breaks included, and is saved as the last field. It is not a failure.
  - A field longer than 131072 code points (`csv.field_size_limit()`'s default) is `bad_data`. Model: `BULK_FIELD_LIMIT`; Kotlin: `BulkReader.FIELD_LIMIT`. Because both sides read the whole file first, such a field after the wanted rows also gives `bad_data`.
  - The header is read inside the same `try` as the rows, so a `csv.Error` there is `bad_data` too.
  - **[GK] (FIX3, A-137 N-1):** the field limit is the one `csv.Error` known to both sides. Whether Python's non-strict reader raises any other `csv.Error` on decoded text is not known here. If it does, the model gives `bad_data` where the Kotlin parses the file. The model docstring (`read_bulk`) says the same. Confirm at the first test run.
- **Header names (FIX2 F-2) [P]:** each mapped name must appear exactly once in the header. A missing or repeated mapped name is `bulk_unmapped`. Other names may repeat.
- A bulk read that fails returns no records, with path `bulk` [P].
- Who downloads the file, and when, is **OI-2** (the owner, within HA-20).

## 6. Failure classes

`no_key`, `http_<status>`, `redirect_refused`, `network_error`, `bad_data`, `unexpected_shape`, `missing_field`, `duplicate_ids`, `identifier_whitespace`, `title_shape`, `bulk_unmapped`, `bad_entry`.

- An error's text is its class name only.
- A transport's own exception text is never read.

## 7. Adapter (WAITS OI-4)

OpenStatesSourceConnector is held out of L331's commit until L334's branch exists (R-1 (b)). As drafted, `OpenStatesSourceConnector` implements L334's `SourceConnector`:

- `supportsMark = false`, because the tie order is not stated (T-003r9:92);
- `since` is accepted and unused.

It returns `OpenStatesBatch(ConnectorResult, path)` as the `CollectedBatch`.

**Source:** exec_2's L334 Phase A draft `RefreshPorts.kt:13` (`interface CollectedBatch`, no members) and `:19-34`. L334 A2 is not on role/data-platform at `ffc24924`. So OI-4 stays open until the L334 head is merged and quoted in the step 0 report. The build line for `:modules:data:refresh` is commented out until T-026 PR 2.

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
  - Revisit when the real file's headers are read (input 48).
- **No retry.**
  - For: simple, and it matches "no retry of 429".
  - Against: one network fault ends the run.
  - Revisit after HA-20's run shows how often faults happen.

## 9. Open inputs and waits

| id | what | owner | here |
|---|---|---|---|
| P-1 | the state and session | L326 | `OpenStatesEntry` values; none set |
| BLD-1 | module registered; catalog entries | T-026 PR 1 | `build.gradle.kts`; all Kotlin uncompiled |
| input 48 | bulk CSV headers | exec_1 (L325) | `BULK_COLUMNS` empty |
| OI-1 | key source on a device | conductor → Android | `KeyProvider` binding |
| OI-2 | bulk download | owner (HA-20) | `BulkSource` binding |
| OI-3 | whitespace in identifiers | exec_1 (L325) | `identifier_whitespace` stop |
| OI-4 | `CollectedBatch` fields | exec_2 at dev start | `OpenStatesSourceConnector.kt`; OpenStatesSourceConnector is held out of L331's commit until L334's branch exists (R-1 (b)) |
| OI-5 | the `id` shape | exec_1 (L325) | `ocd-bill/` check |
| OP-1 | a title the schema refuses | conductor ruling [P] | `title_shape` stop |
| HA-20 | ≥ 50 real bills; ten-identifier comparison on real data | owner | AC 2 (real), AC 4 |
| HA-21 | secret scan before any push | owner | AC 3 |

## 10. Tests

- **`tests/test_open_states_model.py`** (pytest, offline, never run in Phase A). It covers T-018r1:44's list:
  - no key;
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
  - the bulk wait (input 48);
  - nothing repaired (OI-3, OI-5, OP-1), with a no-break space and U+001F in an identifier (FIX1 F-1 [GK]);
  - line breaks other than `\n` (`\r`, U+2028, U+0085) kept in a title (FIX1 F-1 [GK]);
  - duplicate ids;
  - malformed bulk rows (FIX1 F-2), an open quote, and the field limit before and after the wanted row (FIX2 F-1, F-3);
  - a repeated mapped header name (FIX2 F-2);
  - the field limit is Python's default (FIX2 F-3);
  - the address guard;
  - the Kotlin text carries the same names.
- **`src/test/kotlin/.../OpenStatesClientTest.kt`**: the same cases in JUnit 4 with `runTest`, never compiled. Two are left out because only Python can run them: the L327 checker test and the Kotlin-text test (FIX1 F-4).
- **Regex parity (FIX1 F-1) [GK]:** the Kotlin patterns use `(?U)`, `[^\s\x1C-\x1F]` for Python's `\S` (Java's Unicode `\s` lacks U+001C to U+001F) and `[^\n]` for Python's `.`. Confirm at the first compile and test run.

**A green run would show only that the rules agree with synthetic data.** It wouldn't show anything about the real API, the real bulk file or the Kotlin.
