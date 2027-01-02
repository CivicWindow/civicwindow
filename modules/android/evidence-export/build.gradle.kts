// Enforcement: the build fails if a convention plugin below or the library is missing; ktlint and
// Android Lint check this module in `check` and in the `android-static-analysis` job of CI, which
// runs for `dev` and `main`.
//
// The evidence-export feature module: an Android library with no screen and no Jetpack Compose. It
// depends on no other project and on the catalog's JSON library. Versions come from the version
// catalog, so none is written here.

plugins {
    id("civicwindow.android-library")
}

android {
    namespace = "org.civicwindow.evidenceexport"
}

dependencies {
    implementation(libs.kotlinx.serialization.json)
}
