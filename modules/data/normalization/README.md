# normalization

**Owner:** Data Integration/Platform lead. **Status:** In development; the sources in `src/` are written, and this file records no build or test result for them. The module's build file is [build.gradle.kts](build.gradle.kts).

**Purpose:** Maps source-specific records to shared civic-record contracts while preserving source identity.

Before accepting work, define the real inputs/outputs, approved contract versions, dependencies, failure behavior, checks and evidence in a module manifest and architecture/testing documents. The current `src/` subfolders are reserved locations only. Build boundaries follow the actual dependency graph rather than the number of folders.

**Now:** the normalization step exists as written sources in `src/`, which replaces the "reserved locations only" statement above. The module is registered in the build (`settings.gradle.kts` and `role-configs/data-platform.properties`) as an Android library that depends on `local-storage`. See [NORMALIZATION_DESIGN.md](NORMALIZATION_DESIGN.md).
