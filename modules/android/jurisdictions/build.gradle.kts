// Enforcement: the build fails if a convention plugin below is missing; ktlint and Android Lint
// check this module in `check` and in the `android-static-analysis` job of CI, which runs for
// `dev` and `main`.
//
// The jurisdictions feature module: an Android library with no screen and no Jetpack Compose. It
// depends on no other project. Versions come from the version catalog, so none is written here.

plugins {
    id("civicwindow.android-library")
}

android {
    namespace = "org.civicwindow.jurisdictions"
}
