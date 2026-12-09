# local-storage

**Owner:** Data Integration/Platform lead. **Status:** Sources written, never compiled; the module is not registered in the build; see BL-PRJ-009. See [STORAGE_DESIGN.md](STORAGE_DESIGN.md). The jurisdiction filter exists as written, never-compiled sources; see [FILTERS_DESIGN.md](FILTERS_DESIGN.md).

**Purpose:** Stores downloaded records and local user data with migration and retrieval semantics.

Before accepting work, define the real inputs/outputs, approved contract versions, dependencies, failure behavior, checks and evidence in a module manifest and architecture/testing documents. The `src/` subfolders hold the written, uncompiled sources and instrumented tests described in `STORAGE_DESIGN.md`. Build boundaries follow the actual dependency graph rather than the number of folders.

The record of each source's retrieval outcomes also exists as written, never-compiled sources; see [OUTCOMES_DESIGN.md](OUTCOMES_DESIGN.md).
