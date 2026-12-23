# civic-classifier: testing

**Status:** The tests are written. **None has been compiled or run.** The module is not in the Gradle build's project list.

**Every test that runs the classifier uses a substitute.** `SubstituteEngine` returns the scores it is given for any input and runs no model. The tokenizer in most tests is a substitute too, and returns one fixed tensor whatever the text is. Some tests use a substitute `ModelRuntime` whose load always throws a chosen error. The tests show this module's own logic only and cannot qualify a release.

## Command

Once the module is in the project list, `testDebugUnitTest` runs these tests. The workflow file names two jobs that bear on them: `android-unit-tests`, written to run `testDebugUnitTest`, and `android-static-analysis`, written to run `ktlintCheck` and `lintDebug`. Neither job has seen this module, and the job names and commands are not confirmed by a run.

JUnit 4 and kotlin-test come from the shared build plugin. Whether kotlin-test resolves to its JUnit 4 variant is one of the things that plugin says is to be checked at the first build.

The module's build file passes the folder `schemas/ml_result/examples` to the tests as the system property `civicwindow.mlExamples`. One test reads the example `classifier_valid_mixed.json` from it. That file must be in the folder, and the tests must run through Gradle. Without the property that test fails with the message "run through Gradle".

## What is covered

42 tests in five classes. Each row names a group of them.

| Behavior | Test class |
|---|---|
| a confident label is not uncertain, and an ok result equals the contract's example once the hashes of the substitute files are put in; a tiny temperature that makes the divided value overflow gives `inference_failed` for the softmax and for the sigmoid, never a confidence of 1; a label below the threshold is marked and kept, and one exactly at the threshold is not marked | `CivicClassifierTest` (4) |
| each of the 13 runtime errors, thrown by a load that always fails, gives its status with no model and no labels: 12 are one test each; `UnloadFailed` has two tests (retried once and then `model_load_failed`; retried once and the retry succeeds, which gives `ok`) | `ClassifierRulesTest` (29, together with the rows below) |
| a softmax row worked by hand with a temperature of 2; NaN and both infinities as an output; a companion file whose hash the manifest gives wrongly; numbers written to six decimals, and two numbers equal once written ordered by label id; the result names the model that was loaded; a load-type error thrown during a run is only `inference_failed`, and the result keeps the model | `ClassifierRulesTest` |
| the batch size is 32 by default and limits a call; 32 inputs run in one hold of the model, and 33 throw with no run, also when one of the 33 is a refused record | `ClassifierRulesTest` |
| a record id of 0 or 257 code points is refused with no run, and one of 256 is not; code points are counted, not UTF-16 units; an unpaired surrogate is refused and a valid pair is not | `ClassifierRulesTest` |
| a mixed batch keeps each result at its input's place, only the valid records run and the model is held once; a blank text (empty, or one space) is refused like a bad id; if every record is refused the model is not loaded; when the load of a mixed batch fails, the refused record stays `input_invalid` and the others get the load status | `ClassifierRulesTest` |
| a taxonomy version or a label id that no result can carry is refused with a fixed message that does not name it; a label id of 2048 characters and a version with a space are accepted; an assets reader that builds such parameters gives `model_load_failed` for every record | `ClassifierParametersTest` (4) |
| a tokenizer that throws fails that record and keeps the others, and a tokenizer that returns no tensor gives `input_invalid`; an assets reader that throws gives `model_load_failed` for every record; in both cases the noted failure holds the part and the cause's type, which are the only fields it has; a JVM `Error` is not turned into a result | `PortFailureTest` (3) |
| two calls on the same manifest entry read the assets once; a changed parameters file gives the new assets (taxonomy version, threshold, companion digest) with the same model hash | `AssetsCacheTest` (2) |

`ClassifierFixture.kt` builds the real `DefaultModelRuntime` over temporary files, so the hash checks, the lock and the companion files are the runtime's own. A test wrapper around it counts the calls. In the test of a retry that succeeds, the wrapper throws the first `UnloadFailed`, not the real runtime. It is internal to this module's tests and holds no test.

## How the expected values are made

- Expected confidences are written in the tests as numbers. Where a test needs a raw score for a wanted probability, the test works it out with its own helper. The code under test does not make the expected value.
- The expected digest over the companion files is made in the fixture by the test's own SHA-256 function, not by the runtime. The runtime's digest must equal it.
- The module writes no JSON. The comparison with the contract's example uses a JSON writer that only the tests have.
- All thresholds, temperatures, labels, taxonomy versions, record ids and texts in the tests are made up. A threshold of 0.5 is a test value, not a measured or a proposed one.

## For code that uses this module

There is no shared test fixture. Use the real `DefaultModelRuntime` with your own substitute `InferenceEngine`, a manifest source, temporary files, a `TextTokenizer` and a `ClassifierAssetsReader`. See the [inference-runtime testing document](../inference-runtime/TESTING.md).

## Open

- **Nothing is compiled.** A test may fail to build, fail, or break the ktlint rules.
- **The example file.** Whether `classifier_valid_mixed.json` is in `schemas/ml_result/examples` when the module is wired in is to be checked.

## What is not covered

- Any real tokenizer, parameters reader, model or inference runtime, and any real device. Latency, memory, and whether 32 is a good batch size.
- That a caller passes a record's title and nothing else. No caller exists, and the module cannot tell a title from other words. The only text rule it checks is that the text is not blank.
- An empty list of inputs, and a batch size of 0 or less, which the constructor refuses.
- Parameters with no labels, with a label id used twice, with a threshold outside 0 to 1, or with a temperature that is 0, below 0 or not finite.
- Scores of the wrong length, no output at all, and an output that is not a float tensor. Only non-finite values and an overflow are tested.
- A tokenizer or reader that is interrupted, which sets the interrupt flag again.
- A `FailureRecorder` that throws or is slow.
- Two threads calling at once.
- Another model loaded between two calls, so that the assets are read again. The cache test changes the manifest entry only.
- A failed read of the assets followed by a successful one.
- A check of a result against the contract's JSON schema. One example is compared, as text. The other examples, such as those of failures, are not.
