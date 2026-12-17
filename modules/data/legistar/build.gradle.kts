// DRAFT (L362 Phase A, draft-ahead, P00:48). Not in the clone, not compiled, not run.
// Target path: modules/data/legistar/build.gradle.kts, in L362's commit (T-020r3 C-1;
// P07 §4a 362-4).
// Lead: LEAD_EXEC_2 (executor/dev_team/ROSTER.md:8, as P07 §4a and P11 §4a:58 cite it).
//
// Enforcement: the build fails if this project or a plugin or library alias below is missing
// (the root build's note: "the Gradle build fails on a plugin alias that is not in the catalog");
// the base plugin's rules (warnings as errors, dependency locking, toolchain) apply through
// civicwindow.kotlin-library. Review is the check until the first build.
//
// WAITS BLD-1 (T-026 PR 1): the module is not a project until settings.gradle.kts registers
// :modules:data:legistar (P11 AC 1, row 1), and the two serialization aliases below do not exist
// until T-026's catalog lines are merged (P11 AC 3; T-020r3 C-2). Until both are merged, L362's
// Kotlin reads "merged, uncompiled by any role build, declared" (362-3).
//
// Test libraries: none are named here. civicwindow.base applies civicwindow.testing, which adds
// junit, kotlin-test, mockk, turbine and kotlinx-coroutines-test as testImplementation to every
// project with the Kotlin JVM plugin (build-logic at ffc24924, civicwindow.testing.gradle.kts
// unitTestLibraries).

plugins {
    // The convention plugin: Kotlin JVM plus the base rules (P11 §4a:58, INFERENCE there:
    // no Android API is named for L362).
    id("civicwindow.kotlin-library")
    // WAITS BLD-1: T-026's catalog line `kotlin-serialization` (T-020r2:34). Alias name
    // unverified [GK] (T-020r3 C-1:35). See open point L362-B1 on the root build's alias line.
    alias(libs.plugins.kotlin.serialization)
}

group = "org.civicwindow"

dependencies {
    // WAITS BLD-1: T-026's catalog line `kotlinx-serialization-json` (T-020r2:30). Alias name
    // unverified [GK] (T-020r3 C-1:35). Coordinate "checked at the first build" (T-020r2:29).
    implementation(libs.kotlinx.serialization.json)
}
