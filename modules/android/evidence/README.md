# evidence

**Owner:** Android/Product lead. **Status:** The comparison and what the record screen holds exist, with unit tests; no screen uses them, and no module manifest exists yet.

**Purpose:** Shows official source links, excerpts and the distinction between source text and inference.

**What the module takes, gives and depends on.**

- **Inputs:** the shown excerpt and official link, and the stored source text and official page link (`official_page_link`) of the record. Either side can be without a link. For the record screen: the record's fields, its classifier result, the matcher results and the comparison's result.
- **Outputs:** a match, a mismatched excerpt or a broken link; both faults can be reported at once. Only a match is accepted. For the record screen: one value that keeps the source's own words apart from the model's inference, with the official link or that there is none, and the comparison unchanged.
- **Contract versions:** [civic record contract](../../../contracts/civic_record_contract.md) v0.2, a draft, and [ML result contract](../../../contracts/ml_result_contract.md) v0.1.
- **Dependencies:** no other project, and no library but the test libraries.
- **Failure behavior:** a record without stored text, or an empty or blank excerpt, is a mismatched excerpt. A link shown for a record that has none, or a link of the record that is not shown, is a broken link; no link on either side is not a fault. The module makes no network call. A value the record lacks stays absent. A model result that isn't `ok` is named with its status.
- **Checks:** `./gradlew :modules:android:evidence:testDebugUnitTest :modules:android:evidence:ktlintCheck :modules:android:evidence:lintDebug`. CI runs the full build for `dev` and `main`; its KDoc check covers this module's `src/main`, not its test code (#100).
- **Evidence:** unit tests with made-up texts; no device run.

`src/main` holds the comparison and what the record screen holds, and `src/test` their tests; `src/androidTest` is a reserved location. Build boundaries follow the actual dependency graph rather than the number of folders.
