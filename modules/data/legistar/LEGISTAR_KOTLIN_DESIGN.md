# Legistar connector in Kotlin (ticket L328)

**Status:** Kotlin source written; `compileKotlin`, `compileTestKotlin` and `test` of `:modules:data:legistar` ran in job `android-unit-tests` of workflow run `51423178435`. It follows the Python model `connectors/legistar_connector_model.py`.

## 1. Requirements and constraints

- Page through one registry entry's matters, map each to a record, retry, and name each failure.
- No new dependency and no build, catalog or settings file. The version catalog at `dev` `9800129a` lists JUnit 4.13.2 and `kotlin-test` and, as far as I read it, no JSON library.
- The code names no source. Every value comes from the entry.
- `java.time` is used; the catalog's `minSdk` is 26.

## 2. Parts

```
RegistryEntry --> LegistarConnector --> LegistarResult(records, failure, attempts)
                    |        |       |        |
             Transport   ReplyParser  Clock  Pause      (interfaces, LegistarPorts.kt)
```

| File | Holds |
|---|---|
| `RegistryEntry.kt` | the entry, the health policy, the entry check (`bad_entry`) |
| `LegistarRecord.kt` | the four observed fields |
| `FailureClass.kt` | the error table's names and the retry rule |
| `LegistarPorts.kt` | transport, reply parser, clock and pause |
| `LegistarConnector.kt` | page address, paging, redirects, retries, checks, result |
| `LegistarConnectorTest.kt` | offline tests over fake ports |

## 3. Redirect, timeout and read cap: who enforces what

| Rule | Enforced by |
|---|---|
| HTTPS only, for the first address and every redirect target (`not_https`) | `LegistarConnector.attempt` |
| Which statuses are redirects (301, 302, 303, 307, 308), at most 10 | `LegistarConnector.attempt` |
| A pause before every request, redirected ones included | `LegistarConnector.send` |
| Body over the cap is refused (`response_too_large`) | `LegistarConnector.attempt` |
| Stop reading one byte past the cap | **the `LegistarTransport` contract**; `send` passes the limit |
| The timeout value | `LegistarConnector.send` |
| Giving up at the timeout (`timeout`) | **the `LegistarTransport` contract** |
| A cut reply (`incomplete_response`), no credential, no environment proxy, no redirect followed by the transport | **the `LegistarTransport` contract** |

The rules marked as the contract are written down in `LegistarPorts.kt`. L362's `UrlConnectionTransport` is the class meant to keep them; its limits are in `TRANSPORT_DESIGN.md` section 3. It was compiled, and the module's tests ran, in job `android-unit-tests` of workflow run `51423178435`. Only the rules its passing tests check are shown to hold, and only for the cases those tests cover; the rest are not shown to hold yet.

## 4. Choices and trade-offs

1. **The transport follows no redirect.** The connector then applies the HTTPS rule and the pause to every request, and fakes can test both. The cost is that an implementation must switch off its library's redirect handling.
2. **Ports report failures as values and do not throw.** Records mapped before a failure are kept. A port that throws anyway loses them; the connector does not catch it.
3. **Calls block; no coroutines.** No dependency is added. A caller keeps `collect` off the main thread. `collect` is `@Synchronized`, so one instance sends one request at a time. Two instances are not coordinated.
4. **The parser returns a reduced item** (`NotAnObject`, `NoMatterId`, `OtherMatterId`, `WholeMatterId`), so the connector decides every failure class without a JSON type. A parser must report a flag, a decimal, a text or a number too large for `Long` as `OtherMatterId`, and a UTF-8 byte order mark is allowed.
5. **`attempts` counts tries of a page.** Redirects inside a try are not counted.
6. **A redirect to another HTTPS host is followed**, as the L323 script does. The record's link still uses the entry's root. Revisit when a real redirect is seen.
7. **Redirect past the limit, or with no usable target:** `http_<status>`.

## 5. Differences from the Python model

- `empty_list` exists as a class, since the error table has it, and is never returned: the connector makes no probe.
- The redirect, HTTPS and size rules are here; the model did not model them.
- Stricter entry check: `pauseSeconds` and `timeoutSeconds` must be finite, and `maxBodyBytes` is an `Int` below `Int.MAX_VALUE`.
- The timeout is rounded up to at least 1 millisecond, because 0 means "no limit" to many HTTP clients.
- Refusing an entry with an extra key (such as a token) is not possible in a typed class. It belongs to whatever loads the registry JSON, which is not in this ticket. The class has no field that could hold a token.
- The model passes the entry's `max_body_bytes` to nobody; here the transport gets that value plus one.

## 6. Tests

One test per fixture (eleven; the one for `legistar_connector_empty_first_page.json` is `anEmptyFirstPageIsAnsweredWithNothing`), one per row of the empty-answer table (three, the first of them that same test, and one more for a failure with no records), the error table's names and retry decisions, the retry count, the pause, the page address, the record's fields and time, the HTTPS, redirect and size rules, unusable replies and unusable entries. Tests feed parsed pages that mirror each fixture; they do not read the fixture files. If a fixture changes, nothing here notices.

**Gaps:** the connector's tests use fake ports, plus one test over L362's `JsonReplyParser`. The transport is tested in L362 (`TRANSPORT_DESIGN.md` section 6). `@Synchronized` is not tested.

## 7. Open checks

| ID | What | Unblocker |
|---|---|---|
| NR-1 | Compile and run the Kotlin and its tests | the module registered in the build. **Closed:** `compileKotlin`, `compileTestKotlin` and `test` of `:modules:data:legistar` ran in job `android-unit-tests` of workflow run `51423178435`. |
| NR-2 | ktlint | the same. **Closed:** `ktlintMainSourceSetCheck` and `ktlintTestSourceSetCheck` ran in job `android-static-analysis` of workflow run `51423178435`. |
| NR-3 | A JSON reply parser | done: L362 `JsonReplyParser.kt` |
| NR-4 | A network transport | done: L362 `UrlConnectionTransport.kt` |
| NR-5 | "At least 50 records per approved municipality" | a live run, after L326 |

The module was compiled and its tests ran in job `android-unit-tests` of workflow run `51423178435`.

## 8. What to revisit as it grows

A total time limit for one collection (the retry and redirect limits bound requests, not time), backoff or a `Retry-After` header on HTTP 429, paging by ID instead of `$skip` if the source's guidance is confirmed, cancellation, and coordination between instances that read the same source.
