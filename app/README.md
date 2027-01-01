# Android application shell

**Status:** A minimal app (one launcher activity that shows the discovery home screen) and its build file exist, and CI builds it and runs ktlint and Android Lint on it. The app has no test of its own yet.

The app host composes approved feature modules; for now it depends on the discovery module only. Define navigation and any further dependency before adding a module to it. Android/Product owns this tree; integrated builds must use exact approved AI and data inputs.
