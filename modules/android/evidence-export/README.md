# evidence-export

**Owner:** Android/Product lead. **Status:** The writer of the pack and its unit tests exist; no screen uses it, and no module manifest exists yet.

**Purpose:** Creates user-directed portable Evidence Pack output with labeled source and model material.

**What the module takes, gives and depends on.**

- **Inputs:** the selected records, each with its model results and its excerpt.
- **Outputs:** an Evidence Pack as JSON text, which names its format and version, or as Markdown text, which doesn't.
- **Contract versions:** [civic record contract](../../../contracts/civic_record_contract.md) v0.2 and [ML result contract](../../../contracts/ml_result_contract.md) v0.1; each contract's own status line says where it stands.
- **Dependencies:** no other project; `kotlinx-serialization-json` from the version catalog, and the test libraries.
- **Failure behavior:** a record without a model result says so; an optional field that a record lacks is not made up.
- **Checks:** `./gradlew :modules:android:evidence-export:testDebugUnitTest :modules:android:evidence-export:ktlintCheck :modules:android:evidence-export:lintDebug`. CI runs the full build for `dev` and `main`; its KDoc check covers this module's `src/main`, not its test code (#100).
- **Evidence:** unit tests with made-up records; no device run.

The JSON names the format `civicwindow-evidence-pack`, version 0.1; no contract describes the pack.

`src/main` holds the writer and `src/test` its tests; `src/androidTest` is a reserved location. Build boundaries follow the actual dependency graph rather than the number of folders.
