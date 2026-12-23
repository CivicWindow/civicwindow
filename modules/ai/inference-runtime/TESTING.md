# inference-runtime: testing

**Status:** The tests are written. No model has run through the module. The module is in the Gradle build's project list.

**Every test that loads a model uses `SubstituteEngine`, a substitute.** It runs no model. The tests show this module's own logic only and cannot qualify a release.

## Command

`testDebugUnitTest` runs these tests.

## What is covered

| Behavior | Test class |
|---|---|
| load, run one input, unload; a second load releases the first before loading; the engine receives the file's bytes read-only; a replaced model cannot be run | `ModelRuntimeLoadTest` |
| one changed byte is refused and the engine is never called; the right hash is accepted; a large file; a later load; an I/O error; a fault while hashing; other errors pass through; the test hook cannot replace or move what is hashed | `ModelRuntimeHashTest` |
| an old object after the same model is loaded anew; no read for an equal entry; a change of version, file name, size, hash or companions verifies again; entries sharing a companion | `ModelRuntimeReloadTest` |
| unload, load and `companions` wait during a run; another caller's load waits for a whole `withModel` block | `ModelRuntimeLockTest` |
| companion files and their digest; a companion failure at load; errors that name the companion; a throwing manifest source; another exception while reading | `ModelRuntimeCompanionTest` |
| other refusals, failed load and close, repeated unload, engine input refusal, two loads at once | `ModelRuntimeStateTest` |
| the model name rules | `ModelIdTest` |
| companion names, and names used twice in one entry | `ModelEntryTest` |

The expected hashes in `RuntimeFixture.kt` are constants, not computed by the code under test.

The lock tests treat a thread that is `BLOCKED` as held off by the runtime's lock.

## For code that uses this module

There is no shared test fixture. Use the real `DefaultModelRuntime` with your own substitute `InferenceEngine`, a `ManifestSource` and temporary files.

## Open

- **Not verified on a device:** that Android raises `InternalError` when a mapped file has shrunk. The test throws one from a hook; it shows what the runtime does with that error, not that the platform raises it.

## What is not covered

- Any real inference runtime, and loading a real model on a physical device.
- Latency, memory (including after a model switch), and release of native memory.
- That the engine's buffer is the same mapping that was hashed: the test compares bytes only.
- That a load of an equal entry hashes nothing: the test counts file opens.
- A link that leads out of the model folder.
- Files of more than 2,147,483,647 bytes.
- An entry that the manifest returns under another name.
- `UnloadFailed` from `unload()` itself (it is covered from a following `load`).
