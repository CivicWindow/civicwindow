# discovery

**Owner:** Android/Product lead. **Status:** A minimal home screen that shows the app name, a build file, one device test, the list items and the offline search of screen 4 and the source states of screen 6 exist, with their unit tests; no screen uses any of them yet; CI builds the module and compiles the device test without running it. It shows no records, refresh state or uncertainty yet, and no module manifest exists yet.

**Purpose:** Presents locally matched civic records with refresh state and uncertainty.

Before accepting work, define the real inputs/outputs, approved contract versions, dependencies, failure behavior, checks and evidence in a module manifest and architecture/testing documents. Under `src/`, `main` holds the first home screen, the list items, the source states and the offline search, `test` their unit tests and `androidTest` one device test. Build boundaries follow the actual dependency graph rather than the number of folders.
