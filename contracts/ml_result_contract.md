# ML result contract (classifier and matcher), v0.1

**Status:** draft. Not approved, not built, not run. It needs both leads' approval on its pull request (#31), and the Android/Product lead's review as consumer before the modules that use it merge.
**Author:** AI/ML lead. **Required reviewers:** Android/Product and AI/ML leads; `contracts/` is reviewed by all three teams (`.github/CODEOWNERS`).
**Builds on:** the civic record contract (`contracts/civic_record_contract.md`), itself a draft.

Schemas: `schemas/ml_result/classifier_result.schema.json`, `schemas/ml_result/matcher_result.schema.json`. Examples: `schemas/ml_result/examples/`. Checker: `schemas/ml_result/check_ml_result.py`. Test: `ml/tests/test_ml_result_contract.py`. Bracketed codes ("AC A2") name the acceptance items of the audit checklist.

## 1. Parties (AC C10)
Producers: `modules/ai/civic-classifier` and `modules/ai/semantic-matcher`. Consumers: the app screens, the refresh worker, storage. Version: the last part of each schema's `$id` and the `contract_version` field (AC A6, C14). A result is made and read on the device and needs no network. Compatibility: a reader accepts any `contract_version` of its own major (`v0.<n>`, n a whole number without leading zeros). A minor version may only clarify the documentation or narrow a constraint (remove an enum value, tighten a bound, a size or a pattern). It adds, removes or retypes no field, and it widens no value set: no new enum value, no wider bound, size or pattern. So a reader of an older minor reads a newer-minor result in full. Any other change is a new major.

## 2. Common rules (AC C1, C14, S4)
- Unknown fields are rejected at every level. An optional field is absent or holds a value; `null` is invalid. A repeated name is invalid. Numbers are finite; a boolean is not a number.
- A result holds ids and model output only: no title, record text or interest text (AC S2, C12).
- Limits: a text at most 2048 characters, a record id 1 to 256, `labels` at most 64, `matches` at most 1000.

**`record`** (AC C11; PM ruling `handoff/pm_rulings/PM_RULINGS_AI_L114_record_shape.md` items 1, 4 and 5, option B): `{"id": "<the L327 record id>"}`, exactly: `{"type": "object", "required": ["id"], "additionalProperties": false, "properties": {"id": {"type": "string", "minLength": 1, "maxLength": 256}}}`. `id` is required and opaque: no pattern, no parsing, no case folding, no trimming (RS item 5). **The 256 is ours, not L327's:** L327's schema at dev d048ed4 has no record-id field and sets no `maxLength` on any field (`schemas/civic_record/civic_record.schema.json:16-21`, `source_id`, a pattern only; T-020 r3 R4-1). An empty id is `too_short` (AC S4). No other record field travels in a result: a field that must is named, with its reason, in T-021, and the PM rules on it. A record's own fields come from the storage layer by id, at the use site. A record appears once in `matches`.

**`model`** (AC C8):
| field | rule |
|---|---|
| `name` | the runtime's model id, `^[A-Za-z0-9._-]{1,128}$`; the model manifest's name must equal it |
| `sha256` | the SHA-256 of the one model file, 64 lowercase hex characters, equal to the manifest's artifact hash |
| `companions_sha256` | required with `model`: the SHA-256 of the UTF-8 text made of one line `<name>:<sha256>` plus a line feed per verified companion file (tokenizer files; the parameters file with threshold, temperature and label order), sorted by `name`. With no companion it is the SHA-256 of the empty text, `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |

`sha256` covers the model file only. It does not cover the tokenizer, temperature, threshold or label order; `companions_sha256` does. The values in the examples are placeholders.

## 3. Status (AC C9)
| value | meaning |
|---|---|
| `ok` | the model ran. The list is present and may be empty |
| `model_missing` | no model file for the task |
| `model_incompatible` | the file is for another runtime |
| `model_hash_mismatch` | a model **or companion** file's size or hash differs from the manifest |
| `model_load_failed` | loading failed otherwise, or a companion could not be read |
| `input_invalid` | the record or interest cannot be used |
| `inference_failed` | the run or the tokenizer failed, or the output cannot be used |
| `index_failed` | **matcher only:** reading or writing the local vector index failed |

- When `status` is `ok`, `model` and the list are required (and, for the classifier, `taxonomy_version`). Otherwise the list is **absent**, never empty.
- `model` is **absent** for `model_missing`, `model_incompatible`, `model_hash_mismatch` and `model_load_failed`; optional for `input_invalid`, `inference_failed` and `index_failed`. It always comes from the loaded model, never from the manifest alone.
- A JVM `Error` is not turned into a result. No result carries a failure's message or type.

**Runtime errors (informative; the runtime is itself a draft):** `NoManifestEntry`, `ModelFileMissing`, `InvalidModelPath`, `InvalidModelId` (proposed) → `model_missing`. `IncompatibleModel` → `model_incompatible`. `SizeMismatch`, `HashMismatch` → `model_hash_mismatch`. `LoadFailed`, `ManifestUnavailable` (proposed), `UnloadFailed` (after one retry) → `model_load_failed`. `BadInput` → `input_invalid`. `RunFailed` → `inference_failed`. `ModelNotLoaded` inside `withModel` → `inference_failed` straight away (proposed: no other caller can unload there). Whatever a **run** throws gives only `input_invalid` (`BadInput`) or `inference_failed`; the load statuses come only from loading.

**Outputs:** a `NaN` or infinite model output gives `inference_failed` and no list. A `confidence` outside [0, 1] gives `inference_failed`; the classifier has no clamp.

**Precision (proposed):** every written `confidence`, `score` and `threshold` is rounded to **6 decimals, half to even**. **The rounding comes after the clamp** (section 5): a score within the tolerance is first set to the bound, and the bound is then written. **Compare as written:** `uncertain`, order, ties and rank follow the rounded numbers the result writes. The schema and the checker do not check the decimal count; the producers' tests do.

## 4. Classifier result (AC A2, A4, C2 to C5)
| field | type | required | rule |
|---|---|---|---|
| `contract_version` | text | yes | `"v0.1"` |
| `status` | text | yes | section 3, without `index_failed` |
| `record` | object | yes | section 2 |
| `model` | object | when `ok` | section 2 |
| `taxonomy_version` | text | when `ok` | the taxonomy file's version |
| `labels` | array | when `ok`, else absent | highest confidence first, equal ones by `label_id`, in UTF-16 code-unit order (as record ids, :98); no `label_id` twice |
| `labels[].label_id` | text | yes | no whitespace or `\|`; in the taxonomy version's set |
| `labels[].confidence` | number | yes | 0 to 1. A model score, not called a probability unless calibration is shown |
| `labels[].threshold` | number | yes | 0 to 1: the cut applied to this label. v0.1 repeats one value |
| `labels[].uncertain` | boolean | yes | `true` exactly when `confidence < threshold`; equal is not uncertain |
| `labels[].chunk_index` | integer | no | 0 or more; absent means the whole text |

An uncertain label is shown as uncertain or withheld from automated topic claims, and the source record stays inspectable. No screen recomputes `uncertain`. `labels: []` with `ok` means the model ran and reports no topic.

**Waiting:** the label set is a parameter until the taxonomy exists (#28); the examples' `topic_a`, `topic_b`, `topic_c` and `pending-L111` are placeholders. **No threshold value is fixed:** it comes from evaluation (#34); `0.5` in the examples is a placeholder (AC A5).

Example:
```json
{"contract_version":"v0.1","status":"ok",
 "record":{"id":"record-1001"},
 "model":{"name":"example-classifier","sha256":"0000000000000000000000000000000000000000000000000000000000000000","companions_sha256":"3333333333333333333333333333333333333333333333333333333333333333"},
 "taxonomy_version":"pending-L111",
 "labels":[
  {"label_id":"topic_a","confidence":0.91,"threshold":0.5,"uncertain":false},
  {"label_id":"topic_b","confidence":0.12,"threshold":0.5,"uncertain":true}]}
```

## 5. Matcher result (AC A3, C6, C7)
One result answers one interest.

| field | type | required | rule |
|---|---|---|---|
| `contract_version` | text | yes | `"v0.1"` |
| `status` | text | yes | section 3 |
| `interest_id` | text | yes | no whitespace. Never the interest's text |
| `model` | object | when `ok` | section 2 |
| `matches` | array | when `ok`, else absent | in rank order; no record twice |
| `matches[].record` | object | yes | section 2 |
| `matches[].score` | number | yes | -1 to 1, higher is closer (proposed: cosine similarity) |
| `matches[].rank` | integer | yes | 1, 2, 3, ... equal to the position |
| `matches[].threshold` | number | no | -1 to 1; only together with `uncertain` |
| `matches[].uncertain` | boolean | no | only with `threshold`; `true` exactly when `score < threshold`; equal is not uncertain (AC A4, C7) |
| `matches[].chunk_index` | integer | no | as in section 4 |
| `unranked_count` | integer | no | **CH-10, proposed.** 0 or more: records asked for but not ranked for want of a vector from the loaded model. Absent means zero, and appears only with `status` `ok` (`count_on_failure`; T-020 r3 R4-6) |

- **Order:** score descending; equal scores by `record.id`, ascending in **UTF-16 code-unit order**, Kotlin's `String.compareTo` (the PM's "ordinal", RS item 5 as amended by `PM_RULINGS_AI_L114_record_shape_a1.md`:6-7; code-point order is not used). The checker's key is the id's UTF-16BE bytes. The checker refuses, as `id_not_scalar`, any string at a path in its `SCALAR_ID_PATHS` list that holds an unpaired UTF-16 surrogate. The list names every record id and every label id; a test keeps it equal to the schemas. A deterministic tiebreak only: no seat parses an id or reads meaning into its order. Ranks stay distinct.
- **Uncertain match:** possible in the shape. No cut is measured yet, so a producer leaves both fields out. **Absent means "not assessed", not confident.**
- **Clamp (producer rule):** a score within **1e-4** outside [-1, 1] is set to the bound; further out is `inference_failed`. A written score is always inside [-1, 1].
- **Vectors (producer rule):** each stored record vector carries both `sha256` and `companions_sha256` of what made it. Only vectors whose pair equals the loaded model's pair are ranked; others are re-embedded or left unranked, never ranked under the new hashes. The schema cannot check this; the matcher's and the index's tests do.

Example:
```json
{"contract_version":"v0.1","status":"ok","interest_id":"interest-example-1",
 "model":{"name":"example-matcher","sha256":"1111111111111111111111111111111111111111111111111111111111111111","companions_sha256":"4444444444444444444444444444444444444444444444444444444444444444"},
 "matches":[
  {"record":{"id":"record-2001"},"score":0.82,"rank":1},
  {"record":{"id":"record-2002"},"score":0.64,"rank":2}]}
```

## 6. Checking (AC T1 to T4)
The checker's first layer supports `type`, `properties`, `required`, `additionalProperties: false`, `items`, `minimum`, `maximum`, `maxItems`, `minLength`, `maxLength`, `pattern` and `enum`, and fails on any other keyword; it also applies `id_not_scalar` on the `SCALAR_ID_PATHS` (:98). Its second layer runs only on a result that passed the first, and holds the status (including `count_on_failure`), `uncertain`, pair, order, rank, repeat and label-set rules. Examples are synthetic (`example.invalid`; AC S1, S3).

**Not covered by any check here:** the clamp, the value of `companions_sha256`, and the vector rule.

## 7. Versioning (AC C10)
A breaking change needs affected-role review, an ADR and an adoption plan (`governance/SCHEMA_VERSIONING.md`). Because unknown fields are rejected, producer and consumer move together.

## 8. Open
Whether `labels` holds every scored label or only those over a floor; how chunk scores combine; the record key; the form of `interest_id`; whether `unranked_count` (CH-10) is what the app needs. **Closed by T-020 r3 R4-6:** `unranked_count` appears only with `status` `ok` (:96); the checker names any other as `count_on_failure`.

## 9. Run state (AC T5, T6)
**Nothing has been run.** Into role/ai-ml, this test's proof is exec_1's local pytest and Ruff logs on Windows and WSL, cited in the PR (PM ruling BR row 1). CI runs it first at the integration PR from role/ai-ml into dev. T5 and T6 are NOT SHOWN by CI until then.
