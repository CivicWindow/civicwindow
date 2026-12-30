# Legistar registry entry format (draft, ticket L328)

**Status:** Draft, version v0.1 of the entry format. Not approved. The approved list holds the supported Legistar rows of [ADR 0010](../../docs/adr/0010-supported-jurisdiction-set.md) and is not final until ADR 0010 is Accepted. The one example, `legistar_registry_example.json`, is synthetic.

**Where it comes from.** `connectors/registry/README.md` says what the registry records: "source identity, authority, jurisdiction coverage, access method, version, owner and health policy for approved connectors" (at commit `93babca`). This format gives each of those a key. A fact with a source line comes from it; **[P]** is the drafter's proposal.

## The approved list

`legistar_approved_municipalities.json` holds one value, `approved_municipalities`: a list [P]. **It is the one place that names the municipalities for the connector. It holds the supported Legistar rows of ADR 0010 and is not final until ADR 0010 is Accepted.** A test compares the two. Each element is one registry entry in the format below and must pass the model's `check_entry`. The connector's code names no municipality. An entry written in a test is not an approval.

## One entry

One JSON object. It holds exactly these keys. The model (`connectors/legistar_connector_model.py`, `check_entry`) refuses an entry with a missing or an extra key, so an entry can never carry a token.

| Key | Type | What it holds | Registry README item |
|---|---|---|---|
| `client` | text, lowercase letters and digits | The Legistar client id in the address, such as `madison` (L323's candidate table: `validate_legistar.py`, `CANDIDATES`). The code names no client | source identity |
| `api_root` | text, starts with `https://`, no slash at the end | The Web API root. `https://webapi.legistar.com/v1` for a real entry (L323: `API_ROOT`). The synthetic example uses `https://example.invalid/v1` | source identity |
| `municipality` | non-empty text | The name stored as the record's `municipality`. It comes from the entry and not from the reply (the schema requires it; L323 took it from its own table) | jurisdiction coverage |
| `authority` | non-empty text | Who runs the source and why it counts as official. For a real entry: the city, what the repository shows about the feed, and the ADR. The example holds a synthetic placeholder [P] | authority |
| `access_method` | non-empty text | `legistar-web-api-no-token` for the method L323 showed: requests with no token succeeded for Madison and Seattle (`docs/data/LEGISTAR_SOURCE_TERMS.md`, "Chosen municipalities"). It names no token and no variable [P] | access method |
| `version` | non-empty text | The entry's version, `v` and a major and minor number, starting at `v0.1` [P] | version |
| `owner` | non-empty text | `Data Integration/Platform` (`connectors/README.md`: "Data/Platform owns source registration, approved fixtures and connector checks here") | owner |
| `health_policy` | object | The request limits below | health policy |

## The health policy

Exactly these keys. The values are L323's limits as defaults (`validate_legistar.py`: `PAUSE_SECONDS`, `MAX_RETRIES`, `TIMEOUT_SECONDS`, `MAX_BODY_BYTES`); an entry may set its own within the bounds.

| Key | Default | Bound the model checks |
|---|---|---|
| `pause_seconds` | 1.0 | a number of at least 1.0 [P]: one request at a time with a pause before each request but the first, as L323 did |
| `max_retries` | 2 | a whole number from 0 to 10 |
| `timeout_seconds` | 30.0 | a number above 0 |
| `max_body_bytes` | 20000000 | a whole number of at least 1. **Not modeled:** the model is given bodies, so the size cap is a rule of the real connector only |
| `page_size` | 50 [P] | a whole number from 1 to 1000. 1000 is the most one reply may hold (`LEGISTAR_SOURCE_TERMS.md`, "Usage notes": "queries replies are limited to 1000 responses"). 50 is the size of L323's one request. **The synthetic example sets 3** to keep the fixtures short |

**The retry rule is not a key.** It is the same for every entry: a timeout, a network error, an incomplete reply, HTTP 429 and any status of 500 or more are retried, up to `max_retries`; HTTP 401 and 403 never are (`validate_legistar.py`, `is_retryable`). Paging uses `$top` and `$skip`, as L323 did (ruling OI-7).

## What an entry never holds

- A token, a key or the name of a variable that holds one. If an approved municipality ever needs a token, E-0015's rule applies word for word and this format is revised first (ruling OI-5).
- `official_page_link` or any other record field. The entry says where records come from; the connector builds each record.
- A real municipality, in the example entry: the example is synthetic. The test file builds entries for L323's two validated municipalities, Madison and Seattle, and the `client` row above uses `madison` as its example; both names are already on `dev`.

## The example

`legistar_registry_example.json` wraps one entry under the key `entry`, with a `synthetic` note beside it: the client `examplecity`, the reserved host `example.invalid`, the municipality "Synthetic Example City". It is not an approved municipality, it is not in the approved list, and it copies no source.
