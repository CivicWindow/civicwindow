# local-storage

**Owner:** Data Integration/Platform lead. **Status:** Sources written; the module's build file, and its settings and catalog entries, landed with the build follow-up. The instrumented tests have not been run on a device. See [STORAGE_DESIGN.md](STORAGE_DESIGN.md). The jurisdiction filter exists as written sources; see [FILTERS_DESIGN.md](FILTERS_DESIGN.md).

**Purpose:** Stores downloaded records and local user data with migration and retrieval semantics.

Before accepting work, define the real inputs/outputs, approved contract versions, dependencies, failure behavior, checks and evidence in a module manifest and architecture/testing documents. The `src/` subfolders hold the sources and the instrumented tests described in `STORAGE_DESIGN.md`. Build boundaries follow the actual dependency graph rather than the number of folders.

The record of each source's retrieval outcomes also exists as written sources; see [OUTCOMES_DESIGN.md](OUTCOMES_DESIGN.md). `RetrievalLog.listSourceStatuses` gives the status of every source in that record in one call.

The app opens the storage with `openLocalStorage(context)`, which gives `LocalStorage`, `RetrievalLog` and `RecordSearch` over one database file; see "The interface" in [STORAGE_DESIGN.md](STORAGE_DESIGN.md).

Offline search over stored records, by words through a full-text index and by similarity over one model-and-companions pair's vectors, also exists as written sources, with a Python model of its queries; see [SEARCH_DESIGN.md](SEARCH_DESIGN.md). The class that implements the contracts' vector index is not part of L332; a later Data ticket writes it.

The module packs the ZIP lookup file, `connectors/registry/zip_lookup.json`, and reads it with `readZipLookup`; see the [format note](../../../connectors/registry/zip_lookup_format.md). A build with this module needs the folder `connectors/registry`.
