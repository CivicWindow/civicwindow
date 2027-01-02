// Enforcement: the build fails if a convention plugin below is missing; ktlint and Android Lint
// check this module in `check` and in the `android-static-analysis` job of CI, which runs for
// `dev` and `main`.
//
// The interests feature module: an Android library with no screen and no Jetpack Compose. It
// depends on no other project. Versions come from the version catalog, so none is written here.

plugins {
    id("civicwindow.android-library")
}

android {
    namespace = "org.civicwindow.interests"
}

// The unit tests read the contract's examples. As a declared input, a change of that file alone
// runs them again.
tasks.withType<Test>().configureEach {
    inputs
        .file(rootProject.file("contracts/src/test/resources/interest_profile_examples.tsv"))
        .withPropertyName("interestExamples")
        .withPathSensitivity(PathSensitivity.RELATIVE)
}
