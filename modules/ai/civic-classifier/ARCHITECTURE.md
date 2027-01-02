# civic-classifier: architecture

**Status:** The source and its unit tests are written. No model has run through it. There is no tokenizer, no reader of a parameters file and no model, so no record can be classified yet. The module is in the Gradle build's project list.

## Parts

```
app code
    | a list of ClassifierInput (record reference, the record's title)
    v
  CivicClassifier              public interface
  DefaultCivicClassifier       batch, assets cache, mapping of failures to statuses
        |-- ModelRuntime               from inference-runtime: lock, verified model, run
        |-- ClassifierAssetsReader     port: verified companion files -> tokenizer and parameters
        |-- TextTokenizer              port, part of the assets: text -> input tensors
        |-- FailureRecorder            port: notes that a supplied part failed
  UncertaintyRule              internal: raw scores -> labels with confidence
```

The tokenizer and the assets reader are given to the classifier when it is built. No real one exists yet.

## Dependencies

`:contracts` (the result types and the id rules) and `:modules:ai:inference-runtime`. Both are `api`, because both appear in this module's public types. The main source imports nothing else: no inference library, no network, no logging.

The module is an Android library, because inference-runtime is one. A build that includes it needs the Android SDK. See the [inference-runtime architecture](../inference-runtime/ARCHITECTURE.md) for the model load, the lock and the errors this module maps.

## The words of a record

**The classifier reads a record's title and nothing else.** The caller passes the title as the `text` of a `ClassifierInput`. A record whose title is missing or blank is left out, even if the record has a text of its own. The record's own text is never a fallback.

- **The price:** a vague title gives a weak label, and a record with a text and no title is never classified. How many such records there are is not known.
- **Scope:** the rule is for the first classifier model. It is looked at again before a new model, never within one.
- **Not checked by this module.** It receives a string and cannot tell a title from other words. It refuses a blank string (below). The caller applies the rule, and no caller exists yet.
- **Not decided:** whether a title longer than the model's input limit is cut or refused, and how each source's title is taken from its record. A tokenizer that refuses such a title gives `input_invalid` for that record.

## One call to `classify`

1. **Size.** More than `batchSize` inputs throws `IllegalArgumentException`, before anything else. Inputs that will be refused count. The default is 32, which is not measured.
2. **Refusal.** An input with a blank text (empty, or only whitespace), or with a record id that is not valid, gets `input_invalid` and no model is named. A valid id has 1 to 256 code points and no unpaired surrogate. The other inputs go on.
3. **No load if nothing is left.** If every input is refused, or the list is empty, the model is not loaded.
4. **One hold.** The valid inputs run in one `withModel` block, so the runtime holds the model for the whole call. Another caller of the same runtime, such as the semantic matcher, cannot swap models in the middle.
5. **Assets.** Inside the block the classifier gets its assets (next section).
6. **Model reference.** Every result made for a record once the model is loaded and its assets are read, ok or not, names that model: its name, its SHA-256 and the SHA-256 over its companion files. Refused inputs, a failed load and a failed read of the assets name none.
7. **Per record, in order:** tokenize the text, run the model, check the scores, make the labels.
8. **Order.** The call returns one result for each input, at the input's own place in the list.

A load that fails with `UnloadFailed` is tried once more. If the second try fails too, that failure is mapped like any other, so two unload failures give `model_load_failed`.

## Assets and parameters

The model's companion files, already verified by the runtime, go to the `ClassifierAssetsReader`. It returns `ClassifierAssets`: a `TextTokenizer` and the `ClassifierParameters`.

The classifier keeps the assets of one model. It uses them again while the runtime hands back the same loaded-model object, which it does while that model stays loaded and its manifest entry is unchanged. It reads them again after a change of the entry's file, size, hash, version or companions, and after another model has been loaded and this one again. A read that fails is not kept, so the next call reads again.

`ClassifierParameters` holds what belongs to one model file besides its weights. Every value comes from the model's parameters file. None is fixed in code, and the format of that file is not defined yet.

| Field | Rule |
|---|---|
| `taxonomyVersion` | 1 to 2048 code points, no unpaired surrogate, no whitespace first, one line only |
| `labelIds` | the label of each output index, in output order; not empty; no two alike; each one 1 to 2048 code points, no unpaired surrogate, no whitespace, no vertical bar |
| `threshold` | from 0 to 1 |
| `temperature` | above 0 and finite |
| `activation` | `SIGMOID` or `SOFTMAX`. The module takes either, and the training code in `ml/training` trains a multi-label classifier |

A value outside its rule throws `IllegalArgumentException` when the parameters are built, with a fixed message that does not name the value. The assets reader may throw `UnreadableAssets` for files it cannot read, or any other exception. If it throws one, every valid input of the call gets `model_load_failed`.

## From scores to labels

Done in one place, `UncertaintyRule`. The uncertain rule is applied there and nowhere else.

1. The model's first output must be a float tensor with one finite value for each label id. Otherwise the record gets `inference_failed`.
2. Each value is divided by the temperature. If any result is not finite, no confidence can be stated, and the record gets `inference_failed`. Such a value is never reported as a confidence of 0 or 1.
3. With x the divided values, `SIGMOID` gives each label `1 / (1 + e^-x)`. `SOFTMAX` gives `e^(x - max) / sum`, taken over all labels.
4. The threshold and each confidence are rounded to 6 decimals (half to even, from the exact binary value). Every later comparison uses the rounded numbers.
5. A label is uncertain when its confidence is below the threshold. A confidence equal to the threshold is not uncertain. Uncertain labels stay in the result and are marked.
6. The labels come highest confidence first. Equal confidences are ordered by label id.

Every label of the model is in each ok result. The threshold written on a label is the rounded one.

## Results and statuses

A failure is a result with a status and no labels, never some of them. An `ok` result has labels, the model and the taxonomy version. The classifier never gives `index_failed`, which belongs to the matcher.

**Before the load**

| Cause | Status | Model named |
|---|---|---|
| blank text, or a record id that is not valid | `input_invalid`, for that input only | no |

**The load fails**: every valid input of the call gets the same status.

| Cause | Status | Model named |
|---|---|---|
| invalid model name, no manifest entry, file missing, file path not valid | `model_missing` | no |
| the entry is for another runtime | `model_incompatible` | no |
| size or SHA-256 differs | `model_hash_mismatch` | no |
| manifest unavailable, load failed, an unload that fails twice | `model_load_failed` | no |
| the assets reader throws, or builds invalid parameters | `model_load_failed` | no |

A runtime error that would belong to a run but arrives at load time maps as follows: a refused input to `input_invalid`, and a model that is not loaded or a failed run to `inference_failed`. Those results name no model either.

**One record, after the load** (the model is named)

| Cause | Status |
|---|---|
| the tokenizer refuses the text as too long, with `TextTooLong`. Nothing is noted | `input_invalid` |
| the tokenizer throws any other exception | `inference_failed` |
| the runtime refuses the input, such as a tokenizer that returns no tensor | `input_invalid` |
| the run fails in any other way | `inference_failed` |
| the output is missing, not a float tensor, of the wrong length or not finite | `inference_failed` |
| dividing by the temperature overflows | `inference_failed` |

A failure of one record does not fail the others.

**Not results.** These are thrown out of `classify`:

- more than `batchSize` inputs (`IllegalArgumentException`);
- an `IllegalArgumentException` from the runtime's load, in the one case the inference-runtime architecture names;
- a JVM `Error`, from a supplied part or from the runtime. This module catches none;
- anything a `FailureRecorder` throws. It is not caught.

## Privacy

- A noted failure is a `PortFailure`: the part (`ASSETS_READER` or `TOKENIZER`) and the cause's type name. It holds no message and no cause object, so nothing of a record travels with it.
- A status is chosen from the type of a runtime error. No message is logged or copied.
- The default recorder notes nothing. The module writes no log.
- The module receives a record's reference and its title. It keeps neither. Its only state is the cached assets, and a result holds the reference, never the text.

## Threading

Calls block. Keep them off the main thread.

One call holds the runtime's lock from the load to the last result, and other callers of the runtime wait. The assets cache is read and written only while the lock is held. A `FailureRecorder` is called while the lock is held when a tokenizer fails, so it must return quickly. When the assets reader fails it is called after the lock is released.

The classifier and the matcher can share one runtime, which holds one model at a time. Alternating calls between them loads each model again, and the classifier then reads its assets again.

## Versions

The result types follow the ML result contract, version v0.1. It is approved; what it marks proposed, and its section 8, stay open. This module's interface has no version number yet.

## Not decided

- The tokenizer, the format of the parameters file and the model.
- The inference runtime, which the runtime module leaves open.
- The threshold, the temperature and the labels. They come from the parameters file of the model.
- The batch size, which is not measured.
- Whether a title longer than the model's limit is cut or refused. A tokenizer that refuses it gives `input_invalid` for that record.
