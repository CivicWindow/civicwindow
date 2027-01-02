// The local-storage module: the Room database of stored records, fetch events and filters. An
// Android library, because Room's runtime is one. Every version comes from the version catalog
// (ADR-0007, rule 1), so none is written here. The test libraries come from the testing
// convention plugin, which the base plugin applies.
//
// Enforcement: the build fails if this project is missing from a role build that selects it
// (settings.gradle.kts), or if the Room processor finds an entity, DAO or query it cannot
// compile. The Room processor writes the schema JSON to schemas/ in this folder.
//
// KSP and Room, at the catalog's versions, build with the Android Gradle Plugin's built-in
// Kotlin: the debug build runs the Room processor on this module. The coroutines library is
// named as api, because RetrievalLog gives a Flow: a module that depends on this one needs that
// type.

plugins {
    id("civicwindow.android-library")
    alias(libs.plugins.ksp)
}

group = "org.civicwindow"

android {
    namespace = "org.civicwindow.data.localstorage"
}

ksp {
    arg("room.schemaLocation", "$projectDir/schemas")
}

dependencies {
    api(libs.kotlinx.coroutines.core)
    implementation(libs.androidx.room.runtime)
    ksp(libs.androidx.room.compiler)
    androidTestImplementation(libs.androidx.room.testing)
}

// Prints one line per unit test with its result, so the CI log shows which tests ran.
// Gradle prints only failed tests by default.
tasks.withType<Test>().configureEach {
    testLogging {
        events("passed", "skipped", "failed")
    }
}

// ZipLookupTest reads the shared case file in contracts. As a declared input, a change of the
// cases alone runs the tests again.
tasks.withType<Test>().configureEach {
    inputs
        .file(rootProject.file("contracts/src/test/resources/zip_lookup_cases.tsv"))
        .withPropertyName("zipLookupCases")
        .withPathSensitivity(PathSensitivity.RELATIVE)
}

// InterestStorageTest reads the interest contract's examples, for the same reason.
tasks.withType<Test>().configureEach {
    inputs
        .file(rootProject.file("contracts/src/test/resources/interest_profile_examples.tsv"))
        .withPropertyName("interestExamples")
        .withPathSensitivity(PathSensitivity.RELATIVE)
}
