# notifications

**Owner:** Android/Product lead. **Status:** The rule that says when a notification is due exists, with unit tests; nothing is posted, no screen uses it, and no module manifest exists yet.

**Purpose:** Delivers eligible local alerts after successful retrieval and matching when permitted.

**What the module takes, gives and depends on.**

- **Inputs:** for each record not told yet, its id, the ids of the interests it matched and whether an earlier version was told with a match; the notification switch, the permission, and whether a changed record is told again.
- **Outputs:** the ids of the records a notification is due for, or the name of the reason that none is due.
- **Contract versions:** none; no contract describes the input. It was agreed on issue #123.
- **Dependencies:** no other project, and no library but the test libraries.
- **Failure behavior:** the rule reads only what it is given; an empty list gives no notification. Whether a changed record is told again has no default.
- **Checks:** `./gradlew :modules:android:notifications:testDebugUnitTest :modules:android:notifications:ktlintCheck :modules:android:notifications:lintDebug`. CI runs the full build for `dev` and `main`; its KDoc check covers this module's `src/main`, not its test code (#100).
- **Evidence:** unit tests; no device run.

`src/main` holds the rule and `src/test` its tests; `src/androidTest` is a reserved location. Build boundaries follow the actual dependency graph rather than the number of folders.
