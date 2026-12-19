// The Open States connector. An Android library, not a Kotlin JVM one: it depends on
// :modules:data:normalization, which is an Android library, and a Kotlin JVM project cannot
// consume one. The connector's code names no Android API.

plugins {
    id("civicwindow.android-library")
}

group = "org.civicwindow"

android {
    namespace = "org.civicwindow.data.statelegislative"
}

// No device tests: the module has no src/androidTest, and its tests run on the JVM. Without this
// block, assembleDebugAndroidTest packages a test app with no tests in it. Remove the block when a
// device test is added.
androidComponents {
    beforeVariants { variant ->
        variant.androidTest.enable = false
    }
}

dependencies {
    // ConnectorRecord is in this module's public types (OpenStatesResult, OpenStatesMapper.map,
    // BulkReader.read), so whoever uses this module needs it too: `api`.
    api(project(":modules:data:normalization"))

    // Reads the API's JSON with the JSON element reader only. Nothing here is annotated
    // @Serializable, so no serialization plugin.
    implementation(libs.kotlinx.serialization.json)

    // The refresh adapter (OpenStatesSourceConnector) is not written. It will need
    // implementation(project(":modules:data:refresh")) once that module is a project.

    // No test lines: civicwindow.base applies civicwindow.testing, which adds the unit test
    // libraries, kotlinx-coroutines-test among them, to an Android library.
}
