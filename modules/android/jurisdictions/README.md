# jurisdictions

**Owner:** Android/Product lead. **Status:** A build file exists; no source, no test and no module manifest yet. The first code comes with [issue #465](https://github.com/CivicWindow/civicwindow/issues/465).

**Purpose:** Lets users select supported jurisdictions and exposes unsupported or unavailable coverage.

**What the module takes, gives and depends on.** None of it is built yet; it comes with #465.

- **Inputs:** the list of supported places, the user's choice, the answer to the location permission, and a typed ZIP code.
- **Outputs:** the chosen places; for a ZIP code, its supported places (marked if one covers only a part of the ZIP code), "no supported place", "not a ZIP code", or that the lookup cannot be used.
- **Contract versions:** none; no contract describes the choice. The supported places are the eleven of [`zip_lookup.json`](../../../connectors/registry/zip_lookup.json).
- **Dependencies:** no other project, and no library but the test libraries. The match of a ZIP code is reached through an interface of this module.
- **Failure behavior:** only a place on the list can be chosen; a denied permission or an unusable lookup leaves the list and the choice as they were; no result holds the typed text.
- **Checks:** `./gradlew :modules:android:jurisdictions:testDebugUnitTest :modules:android:jurisdictions:ktlintCheck :modules:android:jurisdictions:lintDebug`. CI runs the full build for `dev` and `main`; its KDoc check does not cover this module yet (#100).
- **Evidence:** none yet.

The `src/` subfolders are reserved locations until the code comes. Build boundaries follow the actual dependency graph rather than the number of folders.
