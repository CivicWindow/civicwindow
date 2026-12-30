# Android/Product testing expectations

**Status:** Test plan. The Android role build is defined in `role-configs/android.properties`; CI runs the full build, not the role build. Three device tests exist in `app/` and `modules/android/`: two in `app`, one in `discovery`. CI is set to compile them and runs none. `app` and `discovery` have no unit test yet.

**Required concerns:** UI state, privacy, offline downloaded-record behavior, failed/uncertain inference, refresh/retrieval recovery, notification permissions and device behavior.

A future role manifest must name test commands, root/build prerequisites, fixtures and accepted dependency versions. Verify from a fresh checkout and empty cache. Missing inputs fail clearly. Record what was checked against real implementations and what used substitutes; substitute-only success cannot qualify a release.

The test layers, naming rules and commands are in the [test strategy](../../docs/testing/TEST_STRATEGY.md).
