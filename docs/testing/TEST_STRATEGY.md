# Validation strategy

**Status:** Some checks run and some are planned; the sections below say which. Four CI workflows run on every pull request into `dev` or `main` ([required checks](../operations/REQUIRED_CHECKS.md)). A result is claimed only where a run shows it.

Role checks cover owned behavior and public contracts with declared inputs. Producer/consumer tests exercise both real implementations and controlled substitutes. Workflow tests cover fresh sparse setup, absent/altered dependencies, selective ticket promotion, candidate changes, dirty-work preservation and fixed release identity. Full integration tests use real selected modules. Device tests cover model loading, inference, offline search, retrieval recovery and notification permissions.

A green test is evidence only for the property it would actually fail under a prohibited behavior. Record exact source, inputs, environment and result. Missing or unrun checks stay visible; mocks cannot qualify a release.

## Test libraries

[ADR-0009](../adr/0009-test-libraries-and-coverage.md) chooses the libraries. Their versions are written once, in `gradle/libs.versions.toml`, and the re-check of that record (its note of 2026-12-30) found each as written. A module declares none of them itself: one build plugin applies them.

- **Unit tests (Kotlin):** JUnit 4 with Kotlin test assertions. One framework serves unit tests and device tests, because the Android test runner runs JUnit 4 tests.
- **Controlled substitutes:** MockK. A test that uses a substitute says so in its name or a comment, and substitute-only success cannot qualify a release (see the [definition of done](../../governance/DEFINITION_OF_DONE.md)).
- **Flow and coroutine code:** Turbine and kotlinx-coroutines-test (`runTest`).
- **Device tests:** AndroidX Test and the Compose UI test libraries. Device tests run on a physical Android device; CI compiles them and does not run them. An emulator-only result does not establish device readiness ([Software Design Document](../design/SOFTWARE_DESIGN_DOCUMENT.md), section 2.1).
- **Python:** pytest ([ADR-0008](../adr/0008-python-lock-tool.md)).
- **Not used:** Robolectric, JUnit 5 and the JUnit Vintage engine.
- **Room and WorkManager testing:** the catalog holds `room-testing` (Room 2.8.5) and `work-testing` (WorkManager 2.12.0), each beside its runtime library. [ADR-0009](../adr/0009-test-libraries-and-coverage.md) does not choose how either is used. `room3-testing` (Room 3.0.3) is not in the catalog. The local-storage module declares `room-testing` itself, in its build file, for its device tests; the libraries named above are not applied by the testing plugin.

## Naming rules

Three rules follow. The Kotlin rule rests on the [Kotlin coding conventions](https://kotlinlang.org/docs/coding-conventions.html), which allow backticked names in tests only, and the Python rule on pytest's discovery rules. Where the folders and wording go beyond those, no standard covers this; it is the project's choice.

### Test files and folders

- Kotlin unit tests: `src/test/kotlin/` in each project. The unit tests of `build-logic` are in `build-logic/src/test/kotlin/`.
- Kotlin device tests: `src/androidTest/kotlin/` in the two Android projects (`:app` and `:modules:android:discovery`). The device tests of `:modules:data:local-storage` lie in its own `src/androidTest/kotlin/` today.
- Checks across roles: `tests/<kind>/`, where the kind is `contracts`, `end-to-end`, `integration`, `performance` or `workflow`. Shared inputs live in `tests/fixtures/` and `tests/mocks/`, and connector inputs in `connectors/fixtures/`. See the [tests overview](../../tests/README.md).
- Python tests: `ml/tests/`, in files named `test_*.py`, which is how pytest finds them.
- Python tests outside `ml/`: in files named `test_*.py`, in a `tests/` folder next to the code they check. The line above covers `ml/` only. Places: `scripts/validation/tests/`, which the Python job in CI runs by name, and, for the Data role, `connectors/tests/` and `modules/data/<module>/tests/` (the same job runs both). A folder that `.github/workflows/python.yml` doesn't name isn't run in CI; run it by hand from `ml/` with `uv run pytest <path>`.

### Kotlin tests

- A test class is named `<Subject>Test`, for example `VersionCodeTest`.
- A test function is a backticked sentence in the present tense that says the behavior, for example `` `rejects a part that is out of range` ``.
- A test that uses a controlled substitute says so in its name or a comment.
- In `src/test` (unit tests), a test function is a backticked sentence in the present tense that says the behavior, for example `` `rejects a part that is out of range` ``.
- In `src/androidTest` (device tests), a test function uses underscores instead of spaces (no backticks needed), for example `shows_the_app_name_it_is_given`, because DEX prior to version 040 does not allow spaces in method names; `minSdk` is unchanged.

### Python tests

- A test function is named `test_<behavior>`, and one test checks one behavior.

## Coverage

Coverage is measured and reported. It has no failing threshold anywhere: no standard covers a threshold, it is the project's choice, and ADR-0009 explains why one waits.

- **Kotlin on Android:** JaCoCo through the Android Gradle Plugin, switched on for the debug build type. The project does not set a JaCoCo version: the plugin uses its default, 0.8.14 ([ADR-0009](../adr/0009-test-libraries-and-coverage.md), note of 2026-12-30). The tasks, run in each Android project, are `createDebugUnitTestCoverageReport` and `createDebugAndroidTestCoverageReport`. The reports are written to `build/reports/coverage/test/debug/index.html` and `build/reports/coverage/androidTest/debug/connected/index.html` in each project. Gradle does not write a report if the tests it covers fail, so the tests run first.
- **Kotlin JVM projects:** no coverage is set up. `:modules:data:legistar` is a Kotlin JVM project with sources, and how its coverage is measured is not decided yet.
- **Python:** `pytest --cov --cov-branch --cov-report=term-missing`, run from `ml/`. The data file `.coverage` and the folder `htmlcov/` are ignored by version control.

On every pull request into `dev` or `main`, the `android-unit-tests` job makes the unit-test coverage report and the `python-checks` job runs the `pytest` command above. This page records no run of the device-test coverage report.

## Running the tests

On every pull request into `dev` or `main`, CI runs `testDebugUnitTest`, `assembleDebugAndroidTest`, the `test` tasks of `:contracts`, `:modules:data:legistar` and `build-logic`, and `pytest`. `connectedDebugAndroidTest` is run by hand. Gradle tasks run with the Gradle wrapper at the repository root; the setup steps are in [the development environment guide](../operations/DEV_ENVIRONMENT.md#first-run-the-gradle-wrapper).

| layer | where it lives | command | note |
|---|---|---|---|
| unit, Kotlin on Android | `src/test/kotlin/` | `testDebugUnitTest`, for example `:app:testDebugUnitTest` | part of `check` |
| unit, Kotlin JVM | `src/test/kotlin/` in `:contracts` and `:modules:data:legistar`, and `build-logic/src/test/kotlin/` | `test` | `:contracts` has a contract test and its examples, and tests of its Kotlin code, in `src/test/`; its `src/main` holds the Kotlin form of the ML result contract v0.1 and the vector index interface. `build-logic` is an included build with its own `test` task; the root build calls it as `:build-logic:test` |
| unit, Python | `ml/tests/` | `pytest`, run from `ml/` | |
| contract, producer and consumer | `tests/contracts/` | none yet | planned |
| integration | `tests/integration/` | none yet | planned |
| device | `src/androidTest/kotlin/` | `assembleDebugAndroidTest` compiles them (CI); `connectedDebugAndroidTest` runs them on a physical device | the run is manual: not in CI and not part of `check` |
| workflow | `tests/workflow/` | none yet | planned |

The coverage tasks and `assembleDebugAndroidTest` are called by name; they are not part of `check`.

The weekly test that every lead takes part in is described in the [ticket-board guide](../operations/TICKET_BOARD_SETUP.md#course-mapping).

The first ticket that adds a screen carries an accessibility check, using the Compose test tools and the lint run, and the device check covers the screen reader.

**Enforcement:** `testDebugUnitTest`, `test` and `pytest` fail on a failing test, and `assembleDebugAndroidTest` fails when the device tests do not compile. The naming rules, the substitute labels and the coverage reports have no check yet: review is the check until one is added under the "Adding a tool, package or dependency" rule of the coding standards.
