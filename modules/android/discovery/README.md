# discovery

**Owner:** Android/Product lead. **Status:** A minimal home screen that shows the app name, a build file, one device test and the list items of screen 4 with their unit tests exist; no screen uses the items yet; CI builds the module and compiles the device test without running it. It shows no records, refresh state or uncertainty yet, and no module manifest exists yet.

**Purpose:** Presents locally matched civic records with refresh state and uncertainty.

Before accepting work, define the real inputs/outputs, approved contract versions, dependencies, failure behavior, checks and evidence in a module manifest and architecture/testing documents. Under `src/`, `main` holds the first home screen and the list items, `test` their unit tests and `androidTest` one device test. Build boundaries follow the actual dependency graph rather than the number of folders.
