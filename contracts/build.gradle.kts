// Enforcement: the build fails if this project or the convention plugin below is missing from a
// role build that requires it (ADR-0007, rule 4); ktlint checks this module in `check` and in the
// `android-static-analysis` job of CI, which runs for `dev` and `main`; detekt is added later.
//
// The contracts project holds the Kotlin form of the ML result contract v0.1 and the vector index
// interface; the other contracts have no Kotlin form. Its README says that no contract is
// implemented until its producer and consumers have reviewed one. The module graph follows
// ADR-0007, rule 5.

plugins {
    id("civicwindow.kotlin-library")
}

group = "org.civicwindow"

// The contract's committed examples, read by the writer's tests.
tasks.test {
    systemProperty(
        "civicwindow.mlExamples",
        rootProject.file("schemas/ml_result/examples").path
    )
}
