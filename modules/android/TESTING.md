# Android/Product testing expectations

**Status:** Test plan. The Android role build is defined in `role-configs/android.properties`; CI runs the full build, not the role build. One device test exists, in `discovery`; CI compiles it and does not run it. `app` and `discovery` have no unit test yet.

**Required concerns:** UI state, privacy, offline downloaded-record behavior, failed/uncertain inference, refresh/retrieval recovery, notification permissions and device behavior.

A future role manifest must name test commands, root/build prerequisites, fixtures and accepted dependency versions. Verify from a fresh checkout and empty cache. Missing inputs fail clearly. Record what was checked against real implementations and what used substitutes; substitute-only success cannot qualify a release.

The test layers, naming rules and commands are in the [test strategy](../../docs/testing/TEST_STRATEGY.md).
