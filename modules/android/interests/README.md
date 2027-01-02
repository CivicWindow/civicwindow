# interests

**Owner:** Android/Product lead. **Status:** The interest list, its rules and their unit tests exist; `app` holds the adapter to Data's storage; no screen uses them, nothing opens the database yet, and no module manifest exists yet.

**Purpose:** Maintains local user interest profiles and their editing behavior.

**What the module takes, gives and depends on.**

- **Inputs:** an interest's `kind` and `text`, as the user enters them.
- **Outputs:** the list of interests, each with its id, and a named reason when one is refused.
- **Contract versions:** [interest profile contract](../../../contracts/interest_profile_contract.md) v0.1.
- **Dependencies:** no other project, and no library but the test libraries. The storage is reached through an interface of this module; an adapter in `app` fulfils it. Opening the database, the screen and a test across a restart are still open (#68, #66).
- **Failure behavior:** a kind or text that breaks a rule of section 2 of the contract is refused, the list stays as it was, and no reason holds any part of the text.
- **Checks:** `./gradlew :modules:android:interests:testDebugUnitTest :modules:android:interests:ktlintCheck :modules:android:interests:lintDebug`. CI runs the full build for `dev` and `main`; its KDoc check covers this module's `src/main`, not its test code (#100).
- **Evidence:** unit tests with a stand-in for the storage; no device run.

`src/main` holds the list and `src/test` its tests; `src/androidTest` is a reserved location. Build boundaries follow the actual dependency graph rather than the number of folders.
