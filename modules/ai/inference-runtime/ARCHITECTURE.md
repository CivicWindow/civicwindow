# inference-runtime: architecture

**Status:** The source and its unit tests are written. No model has run through it. No inference runtime is chosen (ADR-0004).

## Parts

```
classifier / matcher            own tokenization and result mapping
        | tensors
        v
  ModelRuntime                  public, runtime-neutral
  DefaultModelRuntime           lock, state, verification
        |-- ManifestSource      port: expected values, supplied by the app
        |-- InferenceEngine     port: loads a verified read-only buffer
```

The module is an Android library. An AI/ML role build that includes it needs the Android SDK.

## Load, in order

1. Read the manifest entry; its name must be the one asked for.
2. Check that it is for the engine's runtime.
3. If the entry equals, field for field, the one the loaded model was verified from, return the same object. Nothing is read.
4. For the model file: check that its name is a plain name inside the model folder; check presence and size; map it read-only, hash the mapping, compare.
5. Do the same for each companion file, each on its own mapping.
6. Release the loaded model.
7. Give the engine a read-only view of the model's mapping.

The mappings are held until the model is released. The model's channel is closed then; the platform frees a mapped address range when its buffers are garbage collected, not at that instant. A mapped file's pages are backed by the file.

Step 3 reads nothing because the engine already runs on the mapping that was hashed. A later write to a file would show in its mapping and would not be detected, so the model folder must be storage that only the app writes.

## Identity

`LoadedModel` carries the model file's SHA-256 and `companionsSha256`: the SHA-256 of the UTF-8 lines `name:sha256`, sorted by companion name, each ending in a newline, taken from the verified values. With no companions it is the SHA-256 of the empty text.

## Running a batch

`withModel(id) { model -> ... }` loads the model if needed and runs the block while holding the lock. Every other caller waits for the whole block.

`run` takes the `LoadedModel` that `load` returned, so that a caller never runs on a model that has replaced the one it loaded.

## Companion files

A manifest entry may list companion files: tokenizer files and one parameters file (threshold, temperature, label order), which has the reserved name `parameters`. A companion name matches `[a-z0-9][a-z0-9_-]{0,63}`. `companions(id)` returns read-only buffers by name: for the loaded model, the mappings verified at its load; for another, files verified on the call. It loads nothing into the engine and takes the runtime's lock. The parameters file's format belongs to the model manifest ticket.

## Files

- The model file and its companions are plain names in one folder, with no subfolders.
- Within one entry no two files have one name. The manifest checker (`ml/manifests/check_model_manifest.py`) also refuses a file name used twice anywhere in the manifest, even for the same file. This module checks one entry only.
- One shipped model is one file.
- A model may ship as one entry for each input size (`<model>.p128`, `.p256`, `.p512`), each with its own model file; this module would let them share a companion file, but the manifest checker refuses a repeated file name, so each entry needs its own copy under its own name. The caller groups a batch by size and runs each group in one `withModel` block.

## Size limit

A file is mapped into one buffer, so a file of more than 2,147,483,647 bytes is refused (`LoadFailed`, `FileTooLargeToMap`) with nothing partly loaded. Version 0.1 keeps this bound, so no shipped device file may be larger. **Revisit if one is:** ship a smaller file (quantized), or have the runtime's decision record move that model to a path-based load. This module maps no file in several parts.

## States

Empty, or exactly one model loaded.

| Event | State afterwards |
|---|---|
| a check in steps 1, 2, 4 or 5 fails | unchanged |
| load while the entry equals the loaded one | unchanged; same object |
| load of another model, or of a changed entry | old released, then new loaded |
| engine load throws | empty |
| closing the old model throws | empty; the new model is not loaded |
| unload when empty | empty |
| run with a model that is no longer loaded | unchanged; refused |
| two calls at once | one waits for the other |

## Errors

Every failure of a `ModelRuntime` call except a JVM `Error` is one of these, and so is an `InternalError` raised while a file is being hashed. One case is not: if a manifest source changes its companion list after it built the entry, so that a name is used twice, a load throws `IllegalArgumentException`. What a caller's own `withModel` block throws passes through. An error about a file carries the companion's name, or none for the model file.

| Error | When |
|---|---|
| `InvalidModelId` | a model name is blank, over 128 characters, or has a character outside `A-Za-z0-9._-` |
| `ManifestUnavailable` | the manifest source throws, also when an entry it builds has a bad companion name or uses one name twice |
| `NoManifestEntry` | no entry, or an entry under another name |
| `IncompatibleModel` | the entry is for another runtime |
| `InvalidModelPath` | a file name is not a plain name, or leads out of the folder |
| `ModelFileMissing` | no such file |
| `SizeMismatch` | the size differs; the file is not hashed |
| `HashMismatch` | the SHA-256 differs |
| `LoadFailed` | a file cannot be read, mapped or hashed, or the engine fails to load |
| `UnloadFailed` | the engine fails to close the previous model. It names that model. Nothing is loaded and the requested load did not happen; the caller may retry its load once |
| `ModelNotLoaded` | run with a model that is not the loaded one |
| `BadInput` | no input tensor, or the engine refuses the inputs |
| `RunFailed` | the engine fails while running; only the cause's type is kept |

**Privacy:** an engine's `BadInput` reason passes to the caller unchanged, so it must never quote input. A cause that `LoadFailed` or `UnloadFailed` keeps is the engine's or the platform's own error, and its text is not checked.

## Versions

The interface is internal to the project and carries no version number yet. It stays runtime-neutral until a decision record supersedes ADR-0004.
