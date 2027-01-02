# civic-classifier

**Status:** the source and its unit tests are written. **No model has run through it.** The module is in the Gradle build's project list.

- **Owner:** AI/ML lead.
- **Purpose:** Produces civic topic labels and confidence from approved record inputs; training/evaluation provenance and uncertainty must be explicit. It classifies a record's title into topic labels on the device.
- **Inputs:** up to `batchSize` pairs of record reference and title. The default is 32, which is not measured.
- **Outputs:** one `ClassifierResult` for each input, in input order (ML result contract v0.1, approved; what it marks proposed, and its section 8, stay open).
- **Public interface:** `CivicClassifier`, `DefaultCivicClassifier`, `DEFAULT_BATCH_SIZE`, `ClassifierInput`, `ClassifierParameters`, `Activation`, `ClassifierAssets`, `UnreadableAssets`, `TextTooLong`. Ports: `TextTokenizer` and `ClassifierAssetsReader`. Failure records: `Port`, `PortFailure` and `FailureRecorder`.
- **Dependencies:** `:contracts` and `:modules:ai:inference-runtime`. It uses no inference library directly, and no network.
- **Failure behavior:**
  - A failure is a result with a status and no labels, never with some of them.
  - A blank text or a record id that is not valid gives `input_invalid` for that input only, and does not load the model.
  - More than `batchSize` inputs is a programming error and throws. The one runtime case that the inference-runtime architecture names as an `IllegalArgumentException` also throws.
  - A JVM `Error` passes through.
  - For a failure of the tokenizer or the assets reader, only the part's name and the cause's type are recorded.
  - Calls block, so keep them off the main thread.
- **Checks:** `testDebugUnitTest`, with a substitute model, and ktlint in the CI job `android-static-analysis`.
- **Acceptance criteria:** issue #38. Whether they are met is not judged here.
- **State:** there is no tokenizer, parameters reader or model, so no record can be classified. The threshold, the temperature and the labels come from a model's parameters file, and none is fixed in the code.
- **More:** [ARCHITECTURE.md](ARCHITECTURE.md) for the design and [TESTING.md](TESTING.md) for the tests.

Before accepting work, define the real inputs/outputs, approved contract versions, dependencies, failure behavior, checks and evidence in a module manifest and architecture/testing documents. Build boundaries follow the actual dependency graph rather than the number of folders.
