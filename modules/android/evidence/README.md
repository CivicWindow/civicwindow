# evidence

**Owner:** Android/Product lead. **Status:** A build file exists; no source, no test and no module manifest yet. The first code comes with [issue #466](https://github.com/CivicWindow/civicwindow/issues/466).

**Purpose:** Shows official source links, excerpts and the distinction between source text and inference.

**What the module takes, gives and depends on.** None of it is built yet; it comes with #466.

- **Inputs:** the shown excerpt and official link, and the stored source text and link of the record.
- **Outputs:** a match, a mismatched excerpt or a broken link; both faults can be reported at once. Only a match is accepted.
- **Contract versions:** [civic record contract](../../../contracts/civic_record_contract.md) v0.2, a draft.
- **Dependencies:** no other project, and no library but the test libraries.
- **Failure behavior:** a record without stored text, or an empty excerpt, is a mismatched excerpt. The module makes no network call.
- **Checks:** `./gradlew :modules:android:evidence:testDebugUnitTest :modules:android:evidence:ktlintCheck :modules:android:evidence:lintDebug`. CI runs the full build for `dev` and `main`; its KDoc check does not cover this module yet (#100).
- **Evidence:** none yet.

The `src/` subfolders are reserved locations until the code comes. Build boundaries follow the actual dependency graph rather than the number of folders.
