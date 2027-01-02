// No model has run through this module.
// An Android library, because inference-runtime is one.

plugins {
    id("civicwindow.android-library")
}

android {
    namespace = "org.civicwindow.ai.classifier"

    // The tests read the committed ml_result examples, never by a relative path.
    testOptions {
        unitTests.all {
            it.systemProperty(
                "civicwindow.mlExamples",
                rootProject.file("schemas/ml_result/examples").path
            )
        }
    }
}

dependencies {
    // Both appear in this module's public types, so both are "api".
    api(project(":contracts"))
    api(project(":modules:ai:inference-runtime"))
}
