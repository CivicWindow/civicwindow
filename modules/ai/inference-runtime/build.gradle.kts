// DRAFT: compiles and its unit tests pass at GitHub; no model has run through it.
// An Android library is this draft's proposal, not yet an accepted decision.
//
// The inference-runtime module. It depends on no other project and declares no dependency: the
// test libraries come from the civicwindow.testing plugin, and no runtime library is added
// before a new decision record chooses the runtime, as ADR-0004 sets out.

plugins {
    id("civicwindow.android-library")
}

android {
    namespace = "org.civicwindow.ai.runtime"
}
