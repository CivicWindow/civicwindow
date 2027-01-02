# semantic-matcher

**Status:** the source and its unit tests are written. **No model has run through it.** The module is in the Gradle build's project list.

- **Owner:** AI/ML lead.
- **Purpose:** rank civic records by closeness to a user's interest, on the device.
- **Inputs:**
  - `rank`: an interest's id and text, and the references of the records to rank.
  - `index`: up to `batchSize` record references, each with the words to embed: the record's title and nothing else. The default is 32, which is not measured.
- **Outputs:**
  - `rank` gives one `MatcherResult` (ML result contract v0.1, approved; what it marks proposed, and its section 8, stay open), with at most 1000 matches. Its unranked count says how many records had no vector from the loaded model.
  - `index` stores the records' vectors and returns a status.
- **Public interface:** `SemanticMatcher`, `DefaultSemanticMatcher`, `DEFAULT_BATCH_SIZE`, `InterestInput`, `RecordText`, `MatcherAssets`, `UnreadableAssets`, `TextTooLong`. Ports: `TextTokenizer` and `MatcherAssetsReader`, and `VectorIndex` from `:contracts`. Failure records: `Port`, `PortFailure` and `FailureRecorder`.
- **Dependencies:** `:contracts`, `:modules:ai:inference-runtime`; a `VectorIndex` implementation (the storage layer's). No network.
- **Failure behavior:**
  - A failure of `rank` is a result with a status and no matches. Two things throw instead, as programming errors: an interest id that is not valid in `rank`, and more than `batchSize` records in `index`. The one runtime case that the inference-runtime architecture names as an `IllegalArgumentException` also throws.
  - In `rank`, a blank interest text or one record id that is not valid gives `input_invalid` for the whole call.
  - In `index`, a record that cannot be embedded is left out and the others are stored. The status then says why.
  - A vector index that throws gives `index_failed`.
  - A JVM `Error` passes through.
  - For a failure of the tokenizer, the assets reader or the vector index, only the part's name and the cause's type are recorded.
  - Calls block, so keep them off the main thread.
- **Privacy:** an interest's text and vector are never stored, logged or put in a result.
- **Checks:** `testDebugUnitTest`, with a substitute model and index, and ktlint in the CI job `android-static-analysis`.
- **Acceptance criteria:** issue #38. Whether they are met is not judged here.
- **State:** there is no model, tokenizer or assets reader, and this module holds no vector index, so nothing can be ranked. No threshold is measured, so a match normally carries no uncertain mark.
- **More:** [ARCHITECTURE.md](ARCHITECTURE.md) for the design and [TESTING.md](TESTING.md) for the tests.

Before accepting work, define the real inputs/outputs, approved contract versions, dependencies, failure behavior, checks and evidence in a module manifest and architecture/testing documents. Build boundaries follow the actual dependency graph rather than the number of folders.
