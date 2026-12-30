// The normalization module: turns one connector result into stored records and one fetch
// event. An Android library, because it depends on the local-storage module, which is
// one (Room). Every version comes from the version catalog (ADR-0007, rule 1), so none is
// written here.
//
// Enforcement: the build fails if this project or its dependency on local-storage is missing
// from a role build that selects it (settings.gradle.kts); the base plugin's rules (warnings as
// errors, locking, toolchain) apply as written there.

plugins {
    id("civicwindow.android-library")
}

group = "org.civicwindow"

android {
    namespace = "org.civicwindow.data.normalization"
}

dependencies {
    // Normalizer's public constructor and results name local-storage types, so callers need them.
    api(project(":modules:data:local-storage"))
}

// Prints one line per unit test with its result, so the CI log shows which tests ran.
// Gradle prints only failed tests by default.
tasks.withType<Test>().configureEach {
    testLogging {
        events("passed", "skipped", "failed")
    }
}
