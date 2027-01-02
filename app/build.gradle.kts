// Enforcement: the build fails if this project, a module it depends on or a convention plugin
// below is missing from a role build that requires it (ADR-0007, rule 4); ktlint and
// Android Lint check this module in `check` and in the `android-static-analysis` job of CI, which
// runs for `dev` and `main`; detekt is added later.
//
// The application. It composes the discovery module, connects the interest list to Data's storage,
// connects Data's ZIP lookup to the choice of places, reads and deletes the stored data through
// Data's local-storage module, and holds the launcher activity, the manifest and the app
// resources. Every version comes from the version catalog and the Compose Bill of Materials
// (ADR-0007, rule 1), so none is written here. The application id is the project's choice; no
// standard covers it.

plugins {
    id("civicwindow.android-application")
    id("civicwindow.compose")
}

android {
    namespace = "org.civicwindow.app"

    defaultConfig {
        applicationId = "org.civicwindow.app"
    }
}

dependencies {
    implementation(project(":modules:android:discovery"))
    implementation(project(":modules:android:interests"))
    implementation(project(":modules:android:jurisdictions"))
    implementation(project(":modules:data:local-storage"))
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.navigation.compose)

    androidTestImplementation(platform(libs.androidx.compose.bom))
    androidTestImplementation(libs.androidx.compose.ui.test.junit4)
    androidTestImplementation(libs.androidx.espresso.core)
    androidTestImplementation(libs.androidx.navigation.testing)
    debugImplementation(libs.androidx.compose.ui.test.manifest)
}
