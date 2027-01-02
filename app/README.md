# Android application shell

**Status:** A minimal app (one launcher activity that shows the discovery home screen) and its build file exist, and CI builds it and runs ktlint and Android Lint on it. The app has unit tests of the code behind screen 9, the stored kinds of data and delete-all; no screen uses it yet.

The app host composes approved feature modules; for now it depends on the discovery module and, for the stored data behind screen 9, on Data's local-storage module. Define navigation and any further dependency before adding a module with a screen to it. Android/Product owns this tree; integrated builds must use exact approved AI and data inputs.
