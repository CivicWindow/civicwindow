# Android application shell

**Status:** A minimal app (one launcher activity that shows the discovery home screen) and its build file exist, and CI builds it and runs ktlint and Android Lint on it. The app has unit tests of the code behind screen 9, the stored kinds of data and delete-all; no screen uses it yet.

The app host composes approved feature modules; for now it depends on the discovery module, on the interests module, for whose list it holds an adapter to the storage that no screen uses yet, on the jurisdictions module, for whose ZIP match it holds an adapter to Data's lookup that no screen uses yet, and on Data's local-storage module, for both adapters and for the stored data behind screen 9. Define navigation and any further dependency before adding a module with a screen to it. Android/Product owns this tree; integrated builds must use exact approved AI and data inputs.
