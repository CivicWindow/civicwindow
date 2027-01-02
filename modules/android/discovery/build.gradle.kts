// Enforcement: the build fails if this project, its dependencies on the contracts and
// local-storage projects or a convention plugin below is missing from a role build that requires
// it (ADR-0007, rule 4); ktlint and Android Lint check this module in `check` and in the
// `android-static-analysis` job of CI, which runs for `dev` and `main`; detekt is added later.
//
// The discovery feature module: an Android library with Jetpack Compose. It depends on the
// contracts project and on Data's local-storage module, for the status of a source and the search
// of the stored records. Every version comes from the version catalog and the Compose Bill of
// Materials (ADR-0007, rule 1), so none is written here.

plugins {
    id("civicwindow.android-library")
    id("civicwindow.compose")
}

android {
    namespace = "org.civicwindow.discovery"
}

dependencies {
    implementation(project(":contracts"))
    implementation(project(":modules:data:local-storage"))
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.foundation)
    implementation(libs.androidx.compose.material3)
    testImplementation(libs.kotlinx.serialization.json)
}

// The unit tests read the shared fixtures. As a declared input, a change of a fixture alone runs
// them again.
tasks.withType<Test>().configureEach {
    inputs
        .dir(rootProject.file("tests/fixtures/discovery"))
        .withPropertyName("discoveryFixtures")
        .withPathSensitivity(PathSensitivity.RELATIVE)
}
