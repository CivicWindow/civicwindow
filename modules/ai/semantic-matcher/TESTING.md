# semantic-matcher: testing

**Status:** The tests are written. No model has run through the module. The module is in the Gradle build's project list.

**Every test that runs the matcher uses a substitute model and a substitute index.** The tests show this module's own logic only. They say nothing about how relevant a ranking is, and they cannot qualify a release.

## Command

`./gradlew :modules:ai:semantic-matcher:testDebugUnitTest` runs these tests. In CI the job `android-unit-tests` runs `testDebugUnitTest` for every Android project in the list.

Run them through Gradle. `SemanticMatcherTest` reads the contract's example `matcher_valid_five_ranked.json` from `schemas/ml_result/examples`, and the build passes that folder in as the system property `civicwindow.mlExamples`. Without the property the test fails with a message that says so.

## Real and substitute parts

| Part | In the tests |
|---|---|
| `DefaultSemanticMatcher`, `Ranking` | real |
| `DefaultModelRuntime` | real, over temporary files; `MatcherFixture` wraps it to count calls and to fail on request |
| inference engine | substitute: returns a vector the test sets, whatever the text |
| tokenizer and assets reader | substitute |
| `VectorIndex` | substitute, in memory; it ignores the model pair on purpose, so that the matcher's own check is what is tested |

`MatcherFixture.kt` holds the shared setup. Thresholds in the tests are test values, not measured ones.

## What is covered

| Behavior | Test class |
|---|---|
| five records in score order, equal to the contract's example; a vector from another model file or other companion files is not ranked | `SemanticMatcherTest` |
| the status for each runtime failure; a load failure thrown by a run is only a run failure; one retry when the previous model fails to close, and no second one | `MatcherRulesTest` |
| the cosine tolerance, rounding, ties as written, tie order by UTF-16 code unit, the uncertain mark at and below a threshold | `MatcherRulesTest` |
| an output that is not finite or is all zeros; one failing record is left out of a batch and the others are stored | `MatcherRulesTest` |
| two model files give two model identities in the result | `MatcherRulesTest` |
| the unranked count, and its absence when every record is ranked; a record deleted from the index is not ranked; a record given twice counts once; a vector of a record that was not asked for is not ranked | `MatcherRulesTest` |
| `rank` lists at most the 1000 closest records, and one beyond them is not in the unranked count (`lists the 1000 closest and counts only the records without a vector as unranked`) | `MatcherRulesTest` |
| the batch limit: 32 records in one hold of the model, 33 refused with no run | `MatcherRulesTest` |
| record ids: the length limit in code points, unpaired surrogates, equality; `index` skips only the record with a refused id | `MatcherRulesTest` |
| a wrong vector length gives `index_failed`; a status is read only from its exact name | `MatcherRulesTest` |
| a throwing tokenizer, assets reader or index gives its status, and only the part and the cause's type are recorded; a text the tokenizer refuses as too long gives `input_invalid`, nothing is recorded, and in `index` it does not hide a tokenizer failure; a JVM `Error` passes through | `PortFailureTest` |
| the assets are read once for an unchanged manifest entry, and again when the parameters file changes | `AssetsCacheTest` |
| an interest id that is not valid throws before anything else, and the message holds neither the id nor the text; the longest valid id is accepted | `InterestIdTest` |
| the string of an `InterestInput` holds the id and not the text | `InterestInputTest` |
| a blank interest text gives `input_invalid` and no model is used; `index` skips only the records with blank words | `BlankTextTest` |

## What is not covered

**By these tests, though the code handles it:**

- an empty list, in `rank` or `index`
- an output that is missing, empty or not a float tensor
- a runtime or engine that refuses the input of a run
- an index that returns a vector of another length instead of throwing
- a batch size of 0 or less, and a threshold outside -1 to 1
- that the index is read after the model is let go
- that `rank` writes nothing to the index

**Outside this module's unit tests:**

- any real model, tokenizer, assets reader or vector index
- how relevant a ranking is, and any threshold
- latency and memory, and whether 32 is a good batch size
- a run on a physical device
- that the caller passes a record's title and nothing else, and leaves out a record whose title is missing or blank

Issue #38 holds the acceptance criteria. Whether they are met is not judged here.
