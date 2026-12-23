// No model has run through this module.
// An Android library is a proposal, not yet an accepted decision.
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
