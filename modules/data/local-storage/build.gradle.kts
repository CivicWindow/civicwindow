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
// Kotlin: the debug build runs the Room processor on this module. No coroutines dependency is
// named here.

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
    implementation(libs.androidx.room.runtime)
    ksp(libs.androidx.room.compiler)
    androidTestImplementation(libs.androidx.room.testing)
}
