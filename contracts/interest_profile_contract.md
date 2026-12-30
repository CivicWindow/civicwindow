# Interest profile contract, v0.1

**Status:** draft. Not approved. It needs the AI/ML lead's approval on its pull request (issue #65).
**Author:** Android/Product lead. **Required reviewers:** Android/Product and AI/ML leads.
**Examples:** `contracts/src/test/resources/interest_profile_examples.tsv`. **Test:** `contracts/src/test/kotlin/org/civicwindow/contracts/InterestProfileContractTest.kt`.

A rule marked **Proposed** is the drafter's, not a decision; the reviewers settle it.

## 1. Parties
| Part | Module |
|---|---|
| Producer | `modules/android/interests`, the interest screen (not built) |
| Consumers | `modules/data/local-storage`, which keeps the profile; `modules/ai/semantic-matcher`, which ranks records against it |

## 2. An interest
The interest profile is the list of the interests the user entered ([design document](../docs/design/SOFTWARE_DESIGN_DOCUMENT.md), "Interest profile").

| Field | Type | Required | Rule |
|---|---|---|---|
| `interest_id` | text | yes | 1 to 2048 characters, no whitespace: what a matcher result accepts (`schemas/ml_result/matcher_result.schema.json`). **Proposed:** unique on the device; it holds no part of the interest's text, and a reader does not parse it |
| `kind` | text | yes | one of `topic`, `organization`, `project`, `address`, `radius` (issue #65) |
| `text` | text | yes | what the user entered, in plain language. **Proposed:** 1 to 2048 characters (the text limit of the [ML result contract](ml_result_contract.md), section 2); no space at either end, no two spaces together, no whitespace other than the space, no unpaired surrogate (as `docs/ai-ml/L118_labelling-guide.md` asks of an interest's text) |

**Proposed:** every field is present, `null` is not a value, and a reader refuses an unknown field or kind (the [ML result contract](ml_result_contract.md), section 2, asks the same of a result).

**Proposed:** v0.1 has no separate field for a center or a distance. A `radius` interest says both in `text`.

## 3. Behavior
- The user creates, changes and removes interests. The next ranking uses the changed profile (design document, use case 4.1.3).
- **Proposed:** two interests with the same kind and text may exist, each with its own id. The storage design adds a row for each store (`modules/data/local-storage/STORAGE_DESIGN.md`).
- **Proposed:** an interest that breaks a rule of section 2 is not stored, and the screen says why.
- A matcher that cannot use an interest answers `input_invalid` ([ML result contract](ml_result_contract.md), section 3).
- An interest is made, stored and read on the device, and needs no network.

## 4. Privacy and deletion
- **The profile stays on the device** (design document: "Interest profile", story A5, use case 4.1.3). No network request carries an interest.
- **It is deleted with all local data** (design document, use case 4.1.3, subflow II, and use case 8). The storage module's one `deleteAll` call deletes it.
- A matcher result holds the interest's id, never its text ([ML result contract](ml_result_contract.md), sections 2 and 5).
- **Proposed:** no log line, error message or crash report holds an interest's text.
- The examples are made up.

## 5. What the code has today
`modules/data/local-storage` keeps an interest's `kind` and `text` in `interest_profile` (columns `interest_kind` and `interest_text`). Its `Interest` type carries no id (`LocalStorage.kt`). Giving a caller the id is a change for that module's owner.

## 6. Open
The form of `interest_id` beyond section 2; how a `radius` or an `address` is read; which topic ids of `ml/taxonomy/` a `topic` interest may name; whether the text limit fits the matcher's model; whether the profile has an order.

## 7. Versioning
This is v0.1. A change needs the affected roles' review; a breaking change also needs an ADR, migration expectations for stored data or exports when relevant, and an adoption plan ([schema versioning](../governance/SCHEMA_VERSIONING.md)).
