# jurisdictions

**Owner:** Android/Product lead. **Status:** The supported places, the choice and what a ZIP code gives exist, with unit tests; `app` holds the adapter to Data's ZIP lookup; no screen uses them, and no module manifest exists yet.

**Purpose:** Lets users select supported jurisdictions and exposes unsupported or unavailable coverage.

**What the module takes, gives and depends on.**

- **Inputs:** the list of supported places, the user's choice, the answer to the location permission, and a typed ZIP code.
- **Outputs:** the chosen places; for a ZIP code, its supported places (marked if one covers only a part of the ZIP code), "no supported place", "not a ZIP code", or that the lookup cannot be used; the type for the lookup file's three texts.
- **Contract versions:** none; no contract describes the choice. The supported places are the eleven of [`zip_lookup.json`](../../../connectors/registry/zip_lookup.json).
- **Dependencies:** no other project, and no library but the test libraries. The match of a ZIP code is reached through an interface of this module, which an adapter in `app` fulfils.
- **Failure behavior:** only a place on the list can be chosen; a denied permission or an unusable lookup leaves the list and the choice as they were; no result holds the typed text.
- **Checks:** `./gradlew :modules:android:jurisdictions:testDebugUnitTest :modules:android:jurisdictions:ktlintCheck :modules:android:jurisdictions:lintDebug`. CI runs the full build for `dev` and `main`; its KDoc check covers this module's `src/main`, not its test code (#100).
- **Evidence:** unit tests with a stand-in for the ZIP match, and the adapter's tests in `app`; no device run.

`src/main` holds the choice and `src/test` its tests; `src/androidTest` is a reserved location. Build boundaries follow the actual dependency graph rather than the number of folders.
