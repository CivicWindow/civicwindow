// Not built by any role build yet.
//
// WAITS BLD-1: it registers :modules:data:state-legislative in settings.gradle.kts
// and adds the catalog entries named below. L331's commit edits neither file.
// Until BLD-1 and this file are both merged, no role build compiles this module.
//
// Plugin: civicwindow.kotlin-library, as the build plan lists for this module (an inference
// there: the connector names no Android API). Lines past the plan's row are marked [P].

plugins {
    id("civicwindow.kotlin-library")
}

group = "org.civicwindow"

dependencies {
    // [P] ConnectorRecord and ConnectorResult (L330). WAITS BLD-1: the normalization
    // module's own build file comes with the build setup.
    implementation(project(":modules:data:normalization"))

    // [P] Reads the API's JSON with the JSON element reader only (no @Serializable class, so no
    // serialization plugin). WAITS BLD-1: the catalog entry L362 needs.
    implementation(libs.kotlinx.serialization.json)

    // [P] WAITS the refresh module registered and OI-4: the SourceConnector adapter
    // (OpenStatesSourceConnector.kt) needs this line, left out until both close.
    // OpenStatesSourceConnector is held out of L331's commit until L334's branch exists.
    // implementation(project(":modules:data:refresh"))

    // No test lines here: civicwindow.base applies civicwindow.testing, which adds junit,
    // kotlin-test, mockk, turbine and kotlinx-coroutines-test (read at role head ffc24924).
    // The tests use runTest from kotlinx-coroutines-test. kotlinx-coroutines-core is not needed
    // here (main uses `suspend` only); at ffc24924 it is not in the catalog, and BLD-1 adds
    // it.
}
