// Build file of the Legistar connector module, a Kotlin JVM library.
// CI builds the module and runs its tests through the testDebugUnitTest task below.
//
// The base rules (warnings as errors, dependency locking, toolchain) apply through
// civicwindow.kotlin-library.
//
// Test libraries: none are named here. civicwindow.base applies civicwindow.testing, which adds
// junit, kotlin-test, mockk, turbine and kotlinx-coroutines-test as testImplementation to every
// project with the Kotlin JVM plugin.

plugins {
    // The convention plugin: Kotlin JVM plus the base rules.
    id("civicwindow.kotlin-library")
    alias(libs.plugins.kotlin.serialization)
}

group = "org.civicwindow"

dependencies {
    implementation(libs.kotlinx.serialization.json)
}

// CI runs the Android task name testDebugUnitTest unqualified (android.yml). A Kotlin JVM
// project has no such task, so this alias makes the android-unit-tests job compile and run
// legistar's tests. Android's workflow is not edited.
tasks.register("testDebugUnitTest") {
    dependsOn(tasks.named("test"))
}

// Prints one line per test with its result, so the CI log shows how many tests passed.
// Gradle prints only failed tests by default.
tasks.named<Test>("test") {
    testLogging {
        events("passed", "skipped", "failed")
    }
}
