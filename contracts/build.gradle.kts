// Enforcement: the build fails if this project or the convention plugin below is missing from a
// role build that requires it (ADR-0007, rule 4); ktlint checks this module in `check` and in the
// `android-static-analysis` job of CI, which first runs on the first pull request after the
// repository is published; detekt is added later; review is the check until then.
//
// A contract is implemented here only after its producer and consumers have reviewed it (see the
// README). The ML result contract v0.1 is still a draft: until its review, its Kotlin form here
// is for build checks only. The vector index interface is here too. The module graph follows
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
