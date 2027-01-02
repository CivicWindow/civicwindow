# Android application shell

**Status:** A minimal app and its build file exist: one launcher activity with nine screens in a navigation host, opening on Welcome. Discovery shows the app name; the other eight screens are placeholders. The first-run steps lead from Welcome to Discovery, and no control there leads further. The app has two device tests, and unit tests of the code behind screen 9 (the stored kinds of data and delete-all), which no screen uses yet. On `dev` and `main`, CI is set to build it, compile its device tests and run ktlint and Android Lint.

The app host composes approved feature modules; for now it depends on the discovery module and, for the stored data behind screen 9, on Data's local-storage module. Define navigation and any further dependency before adding a module with a screen to it. Android/Product owns this tree; integrated builds must use exact approved AI and data inputs.
