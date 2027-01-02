# AI/ML subsystem

**Status:** Ownership map; the build modules `inference-runtime`, `civic-classifier` and `semantic-matcher` are present, with code and unit tests, but no model or real runtime engine yet.

**Owned areas:** `modules/ai/ and ml/`. On-device civic classification, semantic matching, inference adapters, taxonomy, data preparation, training, evaluation and model conversion.

Every lead receives the complete shared `governance/`, `schemas/`, `contracts/` and `docs/` foundation. This role uses its own source, tests, declared tooling and pinned accepted cross-role dependencies. A proposed feature folder does not establish a separately buildable module.

See [architecture](ARCHITECTURE.md) and [testing](TESTING.md) for the intended boundary and evidence. Actual module manifests are added after interfaces and build boundaries are defined.
