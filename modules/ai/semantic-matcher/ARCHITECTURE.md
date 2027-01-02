# semantic-matcher: architecture

**Status:** The source and its unit tests are written. No model has run through it. The module is in the Gradle build's project list. There is no model, tokenizer or assets reader, and this module holds no vector index, so nothing can be ranked yet.

## Parts

```
app                               supplies the interest, the records and the ports
  | rank, index
  v
SemanticMatcher                   public interface
DefaultSemanticMatcher            embedding, status, the cache of one model's assets
  |-- Ranking                     scores, order, rounding (internal)
  |-- ModelRuntime                :modules:ai:inference-runtime; loads and runs the model
  |-- MatcherAssetsReader         port: reads the model's companion files
  |     `-- TextTokenizer         port: text to input tensors
  |-- VectorIndex                 port in :contracts; the storage layer is to implement it
  `-- FailureRecorder             port: notes a failed part; does nothing by default
```

The module is an Android library, because the inference runtime is one. It imports no civic-record type: a record is an opaque id.

## Words to embed

- **For an interest:** its text. The matcher embeds it on every `rank` call.
- **For a record:** its title and nothing else. A record whose title is missing or blank is left out, even if it has a text.

The caller applies the rule for records: it passes the title to `index` as the `text` of a `RecordText`. The matcher can't tell a title from other words. It only skips a record whose words are blank.

The price of the rule: a vague title gives a weak match, and a record with a text but no title is never matched.

## Ranking, in order

1. An interest id that the result contract doesn't allow throws `IllegalArgumentException`. No result can carry such an id.
2. A blank interest text, or any record id that is not valid, gives `input_invalid`. No model is used.
3. Inside one `withModel` block: load the model, get its assets, and embed the interest.
4. After the block: ask the index for the records' vectors made by this model pair. A slow index query holds up no other user of the model.
5. Drop any vector of another pair or of a record that wasn't asked for, and keep one vector for each record.
6. Score, sort, and keep the first 1000.
7. Return `ok` with the matches. `unrankedCount` is the number of different records asked for that had no vector from this model. It is absent when there are none.

An empty record list still embeds the interest, and gives `ok` with no matches.

## Indexing, in order

1. More than `batchSize` records throws `IllegalArgumentException`. The default is 32, which is not measured. The matcher doesn't split a larger list.
2. A record with blank words or an id that is not valid is skipped.
3. Inside one `withModel` block: embed every remaining record, one run each. The model is held for the whole batch.
4. After the block: store the vectors in one `put`, each with the model's pair. The index stores all of them or none.
5. Return the first failure that is not `input_invalid`; if there is none, `input_invalid` when a record was refused or left out; else `ok`.

A record that cannot be embedded is left out, and the others are stored.

## Scores and order

- A score is the cosine of the two vectors, from -1 to 1. A value past a bound by at most 0.0001 is set to the bound. A value further out, a value that is not finite, or two vectors of different lengths give `inference_failed` for the whole call.
- Scores and the threshold are written with six decimals, half to even. Order, ties and the uncertain mark use the written values.
- The highest score comes first. Equal scores are ordered by record id in UTF-16 code-unit order. That only makes the order repeatable; an id's value means nothing.
- With a threshold, a match is uncertain when its score is below it. No threshold is measured, so a match normally carries neither a threshold nor an uncertain mark.

## Model identity

A `ModelPair` is the SHA-256 of the model file and the SHA-256 over its companion files. Two vectors can be compared only when both match. Every stored vector carries its pair, and the matcher asks for one pair and checks it again on what it gets back. After a model or tokenizer change, old vectors are not ranked: their records count as unranked until they are indexed again.

## Assets cache

The matcher keeps the assets (tokenizer and threshold) of one loaded model. The key is the `LoadedModel` object itself: the runtime returns the same object while that model stays loaded and its manifest entry is unchanged. After another model has been loaded, after an unload, or after a change of the entry's file, size, hash, version or companions, the next load that succeeds gives a new object, and the assets are read again. The cache is read and written only inside `withModel`, so the runtime's lock guards it.

## Errors

| Cause | Status | Names the model |
|---|---|---|
| no manifest entry, no model or companion file, or a bad model name or path | `model_missing` | no |
| the model is for another runtime | `model_incompatible` | no |
| wrong size or SHA-256 | `model_hash_mismatch` | no |
| the manifest can't be read, a file or the engine fails to load, or the previous model fails to close twice | `model_load_failed` | no |
| the assets reader throws | `model_load_failed` | no |
| blank interest text, or a record id that is not valid | `input_invalid` | no |
| the runtime or the engine refuses the input of a run | `input_invalid` | yes |
| the tokenizer refuses the text as too long, with `TextTooLong`. Nothing is noted | `input_invalid` | yes |
| the tokenizer throws any other exception, or a run fails | `inference_failed` | yes |
| the first output is missing, is not a float tensor, is empty, is all zeros or has a value that is not finite | `inference_failed` | yes |
| the index throws, also for a wrong vector length | `index_failed` | yes |

- The last column is for `rank`. `index` returns a status only.
- When closing the previous model fails, the matcher tries once more.
- A failed `rank` has no matches and no unranked count.
- A JVM `Error` is not caught, nor is the `IllegalArgumentException` that the inference-runtime architecture names for one kind of manifest source.
- Calls block, so the caller keeps them off the main thread.

## Privacy

- An interest's text and vector are never stored, logged or put in a result. A result holds the interest's id only.
- A failure of the tokenizer, the assets reader or the index is recorded as the part's name and the cause's type. The message and the cause itself are dropped, because either could quote the text.
- A failure of the runtime is turned into a status by its type alone.
- `InterestInput.toString()` gives the interest's id only. The property `text` still holds the interest's text, so nobody logs that.

## Open

- The model, its tokenizer and the format of its companion files.
- The uncertain threshold and the batch size: neither is measured.
- Whether `InterestInput` takes over the fields of the interest-profile contract v0.1, which is approved.
- Whether a title or an interest text longer than the model's input limit is cut or refused. A tokenizer that refuses it gives `input_invalid` for that text.
- The ML result contract v0.1 is approved; what it marks proposed, and its section 8, stay open.
