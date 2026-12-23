# civic-classifier

**Status:** the source and its unit tests are written. **Nothing is compiled yet, and no test has run.** The module is not in the Gradle build's project list yet.

- **Owner:** AI/ML lead.
- **Purpose:** classify a civic record's title into topic labels on the device.
- **Inputs:** up to `batchSize` pairs of record reference and title. The default is 32, which is not measured.
- **Outputs:** one `ClassifierResult` for each input, in input order (ML result contract v0.1, a draft).
- **Public interface:** `CivicClassifier`, `DefaultCivicClassifier`, `DEFAULT_BATCH_SIZE`, `ClassifierInput`, `ClassifierParameters`, `Activation`, `ClassifierAssets`, `UnreadableAssets`. Ports: `TextTokenizer` and `ClassifierAssetsReader`. Failure records: `Port`, `PortFailure` and `FailureRecorder`.
- **Dependencies:** `:contracts` and `:modules:ai:inference-runtime`. It uses no inference library directly, and no network.
- **Failure behavior:**
  - A failure is a result with a status and no labels, never with some of them.
  - A blank text or a record id that is not valid gives `input_invalid` for that input only, and does not load the model.
  - More than `batchSize` inputs is a programming error and throws.
  - A JVM `Error` passes through.
  - For a failure of the tokenizer or the assets reader, only the part's name and the cause's type are recorded.
  - Calls block, so keep them off the main thread.
- **Checks:** `testDebugUnitTest`, with a substitute model (not run yet), and ktlint in the CI job `android-static-analysis` (not run on this module yet).
- **Acceptance criteria:** issue #38. Not met until it compiles and its tests pass in CI.
- **State:** there is no tokenizer, parameters reader or model, so no record can be classified. The threshold, the temperature and the labels come from a model's parameters file, and none is fixed in the code.
- **More:** [ARCHITECTURE.md](ARCHITECTURE.md) for the design and [TESTING.md](TESTING.md) for the tests.
