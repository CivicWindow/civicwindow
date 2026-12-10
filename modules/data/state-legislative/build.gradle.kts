// DRAFT (L331 Phase A, T-018r2 AC 7). Written, never built.
//
// WAITS BLD-1 (T-026 PR 1): it registers :modules:data:state-legislative in settings.gradle.kts
// and adds the catalog entries named below (P11 AC 3). L331's commit edits neither file
// (T-018r2 C-6). Until BLD-1 and this file are both merged, no role build compiles this module.
//
// Plugin: civicwindow.kotlin-library, as P11 section 4a lists for this module (INFERENCE there:
// the connector names no Android API). Lines past P11 section 4a's row are marked [P].

plugins {
    id("civicwindow.kotlin-library")
}

group = "org.civicwindow"

dependencies {
    // [P] ConnectorRecord and ConnectorResult (L330). WAITS BLD-1 PR 1: the normalization
    // module's own build file is T-026's (P11 section 4).
    implementation(project(":modules:data:normalization"))

    // [P] Reads the API's JSON with the JSON element reader only (no @Serializable class, so no
    // serialization plugin). WAITS BLD-1: the catalog entry L362 needs (P11 AC 3, PLAN r4 G-1).
    implementation(libs.kotlinx.serialization.json)

    // [P] WAITS T-026 PR 2 (the refresh module registered) and OI-4: the SourceConnector adapter
    // (OpenStatesSourceConnector.kt) needs this line, left out until both close.
    // OpenStatesSourceConnector is held out of L331's commit until L334's branch exists (R-1 (b)).
    // implementation(project(":modules:data:refresh"))

    // No test lines here: civicwindow.base applies civicwindow.testing, which adds junit,
    // kotlin-test, mockk, turbine and kotlinx-coroutines-test (read at role head ffc24924).
    // The tests use runTest from kotlinx-coroutines-test. kotlinx-coroutines-core is not needed
    // here (main uses `suspend` only); at ffc24924 it is not in the catalog, and BLD-1 PR 1 adds
    // it (P11:45, "kotlinx-coroutines-core (T-021r8:254)"). (d1; reworded in FIX1, A-131 F-3.)
}
