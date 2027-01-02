# AI/ML architecture boundary

**Status:** Proposed responsibility and interfaces; `inference-runtime`, `civic-classifier` and `semantic-matcher` hold a first implementation, with no model or real runtime engine.

**Consumes:** Approved civic-record, source-evidence and interest-profile contracts; validated examples and explicitly versioned model/runtime assets.

**Produces:** Classification and relevance results with uncertainty, model provenance and deployable model manifests.

**Owned source:** `modules/ai/ and ml/`. Shared contracts define cross-role behavior and changes require affected-role review. Development may use contract-conforming substitutes for isolated checks; full integration and release use real selected implementations. The rest of the build graph, some schema fields and the runtime choices remain open.
