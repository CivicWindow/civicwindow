# local-storage

**Owner:** Data Integration/Platform lead. **Status:** Sources written, not yet compiled; the module's build file, and its settings and catalog entries, land with the build follow-up (BLD-1) and are not yet in dev, so no role build compiles these sources yet. See [STORAGE_DESIGN.md](STORAGE_DESIGN.md). The jurisdiction filter exists as written, never-compiled sources; see [FILTERS_DESIGN.md](FILTERS_DESIGN.md).

**Purpose:** Stores downloaded records and local user data with migration and retrieval semantics.

Before accepting work, define the real inputs/outputs, approved contract versions, dependencies, failure behavior, checks and evidence in a module manifest and architecture/testing documents. The `src/` subfolders hold the written, uncompiled sources and instrumented tests described in `STORAGE_DESIGN.md`. Build boundaries follow the actual dependency graph rather than the number of folders.

The record of each source's retrieval outcomes also exists as written, never-compiled sources; see [OUTCOMES_DESIGN.md](OUTCOMES_DESIGN.md).

Offline search over stored records, by words through a full-text index and by similarity over one model-and-companions pair's vectors, also exists as written, never-compiled sources, with a Python model of its queries; see [SEARCH_DESIGN.md](SEARCH_DESIGN.md). The class that implements the contracts' vector index is not written: its contracts text has not arrived.
