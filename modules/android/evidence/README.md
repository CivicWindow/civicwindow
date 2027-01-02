# evidence

**Owner:** Android/Product lead. **Status:** The comparison and its unit tests exist; no screen uses them, and no module manifest exists yet.

**Purpose:** Shows official source links, excerpts and the distinction between source text and inference.

**What the module takes, gives and depends on.**

- **Inputs:** the shown excerpt and official link, and the stored source text and official page link (`official_page_link`) of the record. Either side can be without a link.
- **Outputs:** a match, a mismatched excerpt or a broken link; both faults can be reported at once. Only a match is accepted.
- **Contract versions:** [civic record contract](../../../contracts/civic_record_contract.md) v0.2, a draft.
- **Dependencies:** no other project, and no library but the test libraries.
- **Failure behavior:** a record without stored text, or an empty or blank excerpt, is a mismatched excerpt. A link shown for a record that has none, or a link of the record that is not shown, is a broken link; no link on either side is not a fault. The module makes no network call.
- **Checks:** `./gradlew :modules:android:evidence:testDebugUnitTest :modules:android:evidence:ktlintCheck :modules:android:evidence:lintDebug`. CI runs the full build for `dev` and `main`; its KDoc check does not cover this module yet (#100).
- **Evidence:** unit tests with made-up texts; no device run.

`src/main` holds the comparison and `src/test` its tests; `src/androidTest` is a reserved location. Build boundaries follow the actual dependency graph rather than the number of folders.
