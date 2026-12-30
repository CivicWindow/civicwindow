# inference-runtime

**Owner:** AI/ML lead. **Status:** The runtime-neutral part is written, with unit tests on a substitute engine. It is in the Gradle build's project list. **No model has run through it**, and no inference runtime is chosen (ADR-0004), so **no model can run through it**.

**Purpose:** Loads compatible on-device model artifacts and reports unavailable or incompatible model states clearly. One runtime object holds at most one model.

Before accepting work, define the real inputs/outputs, approved contract versions, dependencies, failure behavior, checks and evidence in a module manifest and architecture/testing documents. Build boundaries follow the actual dependency graph rather than the number of folders.

## Inputs and outputs
Inputs: a model name (not blank, at most 128 characters, `A-Za-z0-9._-`), its manifest entry, the model and companion files, and input tensors. Outputs: a `LoadedModel` (name, verified SHA-256, one SHA-256 over the verified companions, version), companion buffers and output tensors.

## Public interface
`ModelRuntime`: `loadedModel`, `load`, `withModel`, `companions`, `run`, `unload`, implemented by `DefaultModelRuntime`. Ports: `ManifestSource`, `InferenceEngine`. No inference runtime's type appears in it. Calls block; keep them off the main thread. Tokenization and the meaning of outputs belong to the callers.

## Manifest fields
The module reads no manifest file yet: a `ManifestSource` gives it each entry. For each model it needs `id`, `fileName`, `sizeBytes`, `sha256` (whole file, 64 lowercase hex), `runtime`, `version`, and `companions` (`name`, `fileName`, `sizeBytes`, `sha256`). A companion name matches `[a-z0-9][a-z0-9_-]{0,63}`; `parameters` is reserved for the parameters file. Within one entry no two files have one name, and errors name the companion that failed. Across entries the manifest checker refuses a repeated file name; this module does not check that. The design document's `model_manifest` table has no hash field while `ml/manifests/README.md` asks for one; the model manifest ticket resolves that.

`ml/manifests/check_model_manifest.py` checks a manifest file against a format it calls v0.1, which writes `fileName` and `sizeBytes` as `file_name` and `size_bytes`. It requires every field and refuses an unknown one, a null, a repeated model id, a size outside 1 to 2,147,483,647 bytes and the runtime placeholder `TBS`. The format also has `task` and `record`, which this module does not read.

**Rule:** the manifest comes from inside the app package, never from a file beside a model.

## Verification and storage
A model and its companions are each mapped read-only once and that mapping is hashed; the engine is given the model's. All are verified before the previous model is released. Loading the loaded model again, with an entry equal in every field, reads nothing, and so does asking for its companions. A mapping shows later writes to its file, so the model folder must be storage only the app writes (`filesDir/models`); the Android lead has not yet confirmed this. If the chosen runtime cannot load from a buffer, the runtime's decision record revisits this.

## Dependencies
No project dependency and no library of its own.

## Failure behavior
Except a JVM `Error` and one case that `ARCHITECTURE.md` names, every failure of a `ModelRuntime` call is a named `ModelRuntimeException`, and so is an `InternalError` raised while a file is hashed; that Android raises one there is not verified. What a caller's own `withModel` block throws passes through. After `UnloadFailed` nothing is loaded and the requested load did not happen; retry it once. An engine's `BadInput` reason must never quote input.

## Using it from another module
No shared test fixture: use the real `DefaultModelRuntime` with your own substitute engine, a `ManifestSource` and temporary files.

## Checks and acceptance criteria
See `TESTING.md`. Done when the module loads a model, runs one input and unloads it, a second load unloads the first, a wrong hash is refused with a named error, and the module builds in CI.

## Not covered
One model file per model; files of more than 2,147,483,647 bytes are refused, so no shipped device file may be larger; no real adapter, manifest parser, device test, or latency or memory figure.
