# Legistar transport and reply parser (ticket L362, Phase A)

**Status:** Draft, written by LEAD_EXEC_1 under `DISPATCH_L362_PHASEA.md` and ticket T-020r2 (sha256 `cedaba1acca766c6cf0689be0eb5e6d1791b59e4d2e555934d04eaa36424a10f`). The code compiles, and its unit tests ran in job `android-unit-tests` of workflow run 51423178435. They use a fake connection and made-up replies, so library and platform behavior marked **unverified** still comes from general knowledge, unless its line names a test.

## 1. Requirements and constraints

- Implement the two ports of `LegistarPorts.kt`: `LegistarTransport` and `LegistarReplyParser`. The connector that calls them is L328 part 2's, not this ticket's.
- Both report failures as values and throw nothing; no body is logged.
- The code names no source, host or token.
- No new dependency for the transport. The parser uses kotlinx-serialization-json 1.13.0 (PM rulings of 2026-12-03). Its catalog lines are in the ticket and are not part of this ticket's commit; the module's build file has to apply the serialization plugin and the library.

## 2. Parts

```
LegistarConnector (L328 part 2) --get(url, timeout, limit)--> UrlConnectionTransport --> HttpURLConnection
        |                                               |
        |<------------- Reply(status, body, location) or Failed(failure)
        |
        +--parse(body)--> JsonReplyParser --> Page(items) | NotAList | NotJson
```

## 3. Transport

| Rule | How |
|---|---|
| HTTPS only | another scheme, no host or user information: no connection, `NETWORK_ERROR` |
| No redirect followed | `instanceFollowRedirects = false`; status and `Location` returned |
| No environment proxy | `Proxy.NO_PROXY` |
| No credential | no `Authorization` or `Cookie` header is set |
| Headers | `Accept: */*`, `Accept-Encoding: identity`, `User-Agent: civicwindow-legistar-connector` |
| Timeout | one deadline from the start; connect and read timeouts set to the time left; checked after connecting, after the status and after each chunk |
| Read cap | never reads past `readLimit` |
| Cut reply | fewer bytes than the declared length, below the cap: `INCOMPLETE_RESPONSE`; also when the platform throws `EOFException` or `ProtocolException` then |
| Other statuses | no body read |
| Failures | socket timeout: `TIMEOUT`; TLS, name, connection, other I/O and runtime errors: `NETWORK_ERROR` |
| Certificates | the platform's checks; no custom trust manager or host name verifier. The platform's socket factory is wrapped only to give one socket |

**Limits.**

- One blocking step can overrun the deadline by at most its own timeout. Whether the name lookup is bounded is unverified.
- Whether a read timeout set after connecting takes effect is unverified. If not, the read timeout is the one set before connecting, and the bound above still holds.
- A process-wide `java.net.Authenticator` or `CookieHandler`, if some other code installs one, could add a credential or a cookie. This class installs none and cannot switch them off for one connection.
- Java's own connection sends a GET a second time when the server closes the connection without an answer. The transport prevents it: each request gets a socket factory that gives one socket, and the second GET needs another. A test with a local TLS server shows it on Java 17: two requests without this, one with it.
- **Unverified on Android,** whose connection is a different implementation: whether it sends a GET twice, whether it takes every socket from this factory, and whether it ever needs a second one for a single request. If it does need one, that request is expected to end as `NETWORK_ERROR`, which the connector counts as a failed try.

## 4. Parser

Settings: `ignoreUnknownKeys = true`, `isLenient = false`, `coerceInputValues = false`. The reply model is `MatterId` alone, required, with no default; the other three record fields come from the registry entry and the clock.

Order: strict UTF-8 decode with one leading byte order mark allowed; refuse nesting deeper than 64; parse to a tree; refuse any unquoted value that is not `true`, `false`, `null` or a JSON number; the top value must be an array; each element is checked and then decoded.

| Input | Result | Connector's failure (L328 part 2) |
|---|---|---|
| bad UTF-8, malformed JSON, trailing text, too deep | `NotJson` | `bad_data` |
| valid JSON, not an array | `NotAList` | `unexpected_shape` |
| element not an object | `NotAnObject` | `unexpected_shape` |
| no `MatterId` | `NoMatterId` | `missing_field` |
| `MatterId` a text, flag, null, object, array, fraction, exponent or beyond `Long` | `OtherMatterId` | `unexpected_shape` |
| whole number | `WholeMatterId` | the connector (L328 part 2) checks it |
| extra fields | ignored | none |

**Unverified library behavior:** the API names used; that trailing text, trailing commas, comments and unquoted keys are refused; that a repeated key keeps the last value.

## 5. Choices and trade-offs

1. **`HttpURLConnection`, not an HTTP library.** No dependency; the cost is weaker control of timeouts (section 3).
2. **Tree first, then decode.** A missing `MatterId` is not confused with a wrong type or bad JSON. The cost is that the whole body is held as text and as a tree: with the cap of the connector (L328 part 2) of 20,000,000 bytes, several times that in memory. Not measured.
3. **Our own depth and literal checks** beside the library's parse, so those two refusals do not depend on its behavior.
4. **The stream is not closed after a capped read;** `disconnect()` ends the exchange without draining it (unverified). The cost is no connection reuse for that request.
5. **`open` and `nanoTime` are constructor arguments,** so all tests but the two with a local server open no socket, and none waits for the clock.

## 6. Tests

Unit tests over a fake connection and a fake time source; parser tests over synthetic bodies. The connector-over-parser test is L328 part 2's. Two tests use a local TLS server: one request for each call, and the refusal of a wrong certificate or name. **Not covered:** a connection to a real source, any connection on Android, the platform's timeout, redirect and cut-reply behavior, and memory use on a large body.

## 7. What to revisit

Cancellation; a total time limit for a collection; `Retry-After` on HTTP 429; a streaming parse if pages grow; an HTTP library if the limits in section 3 matter in use.
