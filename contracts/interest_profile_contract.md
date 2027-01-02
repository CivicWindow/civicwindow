# Interest profile contract, v0.1

**Status:** approved. The AI/ML lead approved v0.1 on pull request #414 at head `f54986d1`, and the Data Integration/Platform lead read it against the storage (issue #65).
**Author:** Android/Product lead. **Required reviewers:** Android/Product and AI/ML leads, and the Data Integration/Platform lead as a consumer (`contracts/README.md`, `.github/CODEOWNERS`).
**Examples:** `contracts/src/test/resources/interest_profile_examples.tsv`. **Test:** `contracts/src/test/kotlin/org/civicwindow/contracts/InterestProfileContractTest.kt`.

## 1. Parties
| Part | Module |
|---|---|
| Producer | `modules/android/interests`, the interest screen (not built) |
| Consumers | `modules/data/local-storage`, which keeps the profile; `modules/ai/semantic-matcher`, which ranks records against it |

## 2. An interest
The interest profile is the list of the interests the user entered ([design document](../docs/design/SOFTWARE_DESIGN_DOCUMENT.md), "Interest profile"). A length below counts Unicode code points, as the matcher result's schema and checker do.

| Field | Type | Required | Rule |
|---|---|---|---|
| `interest_id` | text | yes, once stored | The storage module assigns it when the interest is stored; a new interest has none until then. A change keeps it, and the id of a removed interest is never given to another one. It is text of 1 to 2048 characters with no whitespace (what `schemas/ml_result/matcher_result.schema.json` accepts), unique on the device, holds no part of the interest's text, and a reader does not parse it. A number that storage uses is passed on as text |
| `kind` | text | yes | one of `topic`, `organization`, `project`, `address`, `radius` (issue #65) |
| `text` | text | yes | what the user entered, in plain language. 1 to 2048 characters (the text limit of the [ML result contract](ml_result_contract.md), section 2); no space at either end, no two spaces together, no whitespace other than the space, no unpaired surrogate (as `docs/ai-ml/L118_labelling-guide.md` asks of an interest's text) |

`null` is not a value, and a reader refuses an unknown field, as the [ML result contract](ml_result_contract.md), section 2, does for a result. This contract asks two things more: every field is present, `interest_id` from the moment the interest is stored, and a reader refuses an unknown kind.

v0.1 has no separate field for a center or a distance. A `radius` interest says both in `text`. The matcher compares the meaning of the text and computes no distance. The same holds for an `address`.

## 3. Behavior
- The user creates, changes and removes interests. The next ranking uses the changed profile (design document, use case 4.1.3).
- Two interests with the same kind and text may exist, each with its own id. The storage design adds a row for each store (`modules/data/local-storage/STORAGE_DESIGN.md`).
- An interest whose `kind` or `text` breaks a rule of section 2 is not stored, and the screen says why.
- A matcher that cannot use an interest answers `input_invalid` ([ML result contract](ml_result_contract.md), section 3).
- An interest is made, stored and read on the device, and needs no network.

## 4. Privacy and deletion
- **The profile stays on the device** (design document: "Interest profile", story A5, use case 4.1.3). No network request carries an interest.
- **It is deleted with all local data** (design document, use case 4.1.3, subflow II, and use case 8). The storage module's one `deleteAll` call deletes it.
- A matcher result holds the interest's id, never its text ([ML result contract](ml_result_contract.md), sections 2 and 5).
- No log line, error message or crash report holds an interest's text.
- A vector made from an interest's text stays on the device too (design document, "Where the indexes are stored"), and is deleted when its interest changes or is removed, and with all local data.
- The examples are made up.

## 5. What the code has today
`modules/data/local-storage` keeps an interest's `kind` and `text` in `interest_profile` (columns `interest_kind` and `interest_text`). The `id` column of that table, `AUTOINCREMENT` in the exported Room schema, is the `interest_id`, passed on as text. Its interface (`LocalStorage.kt`) has the three things this contract needs from the storage: `listInterests` gives each interest with its id, `changeInterest` changes one interest and `removeInterest` removes one. The storage checks the rules of section 2 for `kind` and `text` when an interest is stored or changed, and names the broken rule without any part of the text. Unit tests cover these calls with a stand-in for the database; the device tests are written and haven't been run.

## 6. Open
Whether a later version gives a `topic` interest a field for a topic id of `ml/taxonomy/`; whether the profile has an order; which ticket stores an interest's vector (`modules/data/local-storage/SEARCH_DESIGN.md`, OI-2); what happens to a stored match result when its interest changes or is removed; the model's own limit: the converted files that `ml/conversion/README.md` describes take 64 tokens and refuse a longer text, so the text limit of section 2 is what may be stored, not what the model reads. Which length ships is the AI/ML lead's to decide.

## 7. Versioning
This is v0.1. A change needs the affected roles' review; a breaking change also needs an ADR, migration expectations for stored data or exports when relevant, and an adoption plan ([schema versioning](../governance/SCHEMA_VERSIONING.md)).
