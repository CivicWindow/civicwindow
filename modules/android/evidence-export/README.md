# evidence-export

**Owner:** Android/Product lead. **Status:** A build file exists; no source, no test and no module manifest yet. The first code comes with [issue #467](https://github.com/CivicWindow/civicwindow/issues/467).

**Purpose:** Creates user-directed portable Evidence Pack output with labeled source and model material.

**What the module takes, gives and depends on.** None of it is built yet; it comes with #467.

- **Inputs:** the selected records, each with its model results and its excerpt.
- **Outputs:** an Evidence Pack as JSON or Markdown text, with a format name and a version.
- **Contract versions:** [civic record contract](../../../contracts/civic_record_contract.md) v0.2 and [ML result contract](../../../contracts/ml_result_contract.md) v0.1, both drafts.
- **Dependencies:** no other project; `kotlinx-serialization-json` from the version catalog, and the test libraries.
- **Failure behavior:** a record without a model result says so; an optional field that a record lacks is not made up.
- **Checks:** `./gradlew :modules:android:evidence-export:testDebugUnitTest :modules:android:evidence-export:ktlintCheck :modules:android:evidence-export:lintDebug`. CI runs the full build for `dev` and `main`; its KDoc check does not cover this module yet (#100).
- **Evidence:** none yet.

The `src/` subfolders are reserved locations until the code comes. Build boundaries follow the actual dependency graph rather than the number of folders.
