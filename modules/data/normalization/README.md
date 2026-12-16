# normalization

**Owner:** Data Integration/Platform lead. **Status:** In development; the sources in `src/` are written but never compiled, and no module manifest or build claim exists yet.

**Purpose:** Maps source-specific records to shared civic-record contracts while preserving source identity.

Before accepting work, define the real inputs/outputs, approved contract versions, dependencies, failure behavior, checks and evidence in a module manifest and architecture/testing documents. The current `src/` subfolders are reserved locations only. Build boundaries follow the actual dependency graph rather than the number of folders.

**Since L330:** the normalization step exists as written, never-compiled sources in `src/`, which replaces the "reserved locations only" statement above; the module is still not registered in the build (BL-PRJ-009). See [NORMALIZATION_DESIGN.md](NORMALIZATION_DESIGN.md).
