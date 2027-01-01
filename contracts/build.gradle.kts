// Enforcement: the build fails if this project or the convention plugin below is missing from a
// role build that requires it (ADR-0007, rule 4); ktlint checks this module in `check` and in the
// `android-static-analysis` job of CI, which runs for `dev` and `main`; detekt is added later.
//
// The contracts project has no code under src/main by design. Its README says that no contract is
// implemented until its producer and consumers have reviewed one, so no interface is
// declared here. The module graph follows ADR-0007, rule 5.

plugins {
    id("civicwindow.kotlin-library")
}

group = "org.civicwindow"
