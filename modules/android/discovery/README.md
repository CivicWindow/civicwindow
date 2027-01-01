# discovery

**Owner:** Android/Product lead. **Status:** A minimal home screen that shows the app name, a build file and one device test exist; CI builds the module and compiles the test without running it. It shows no records, refresh state or uncertainty yet, and no module manifest exists yet.

**Purpose:** Presents locally matched civic records with refresh state and uncertainty.

Before accepting work, define the real inputs/outputs, approved contract versions, dependencies, failure behavior, checks and evidence in a module manifest and architecture/testing documents. Under `src/`, `main` holds the first home screen and `androidTest` one device test; `test` is a reserved location. Build boundaries follow the actual dependency graph rather than the number of folders.
