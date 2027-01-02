package org.civicwindow.ai.classifier

import org.civicwindow.ai.runtime.FloatTensor
import org.civicwindow.ai.runtime.LoadedModel
import org.civicwindow.ai.runtime.ModelId
import org.civicwindow.ai.runtime.ModelRuntime
import org.civicwindow.ai.runtime.ModelRuntimeException
import org.civicwindow.ai.runtime.Tensor
import org.civicwindow.contracts.ml.ClassifierResult
import org.civicwindow.contracts.ml.ModelRef
import org.civicwindow.contracts.ml.ResultStatus
import org.civicwindow.contracts.ml.isValidRecordId

/** The batch size when none is given. Not measured yet. */
const val DEFAULT_BATCH_SIZE = 32

/** Classifies a batch while holding the runtime, so the matcher cannot swap models mid-way. */
class DefaultCivicClassifier(
    private val runtime: ModelRuntime,
    private val modelId: ModelId,
    private val assetsReader: ClassifierAssetsReader,
    override val batchSize: Int = DEFAULT_BATCH_SIZE,
    private val failureRecorder: FailureRecorder = FailureRecorder {}
) : CivicClassifier {
    private class Cached(val model: LoadedModel, val assets: ClassifierAssets)

    // Read and written only inside withModel, so the runtime's lock guards it. Keyed by the
    // object: the runtime gives a new one when a load succeeds after a change of the entry's
    // file, size, hash, version or companions.
    private var cached: Cached? = null

    init {
        require(batchSize > 0) { "A batch size is above 0." }
    }

    override fun classify(inputs: List<ClassifierInput>): List<ClassifierResult> {
        // On the full list, refused records included, before any split.
        require(inputs.size <= batchSize) { "At most $batchSize records at once." }
        // A blank text or a refused record id is refused before batch and withModel, so only
        // valid records load the model.
        val accepted = inputs.map { it.text.isNotBlank() && isValidRecordId(it.record.id) }
        val valid = inputs.filterIndexed { index, _ -> accepted[index] }
        val loaded = if (valid.isEmpty()) emptyList() else loaded(valid)
        // One result per input, in input order. batch and failed keep the order.
        val next = loaded.iterator()
        return inputs.mapIndexed { index, input ->
            if (accepted[index]) next.next() else refused(input)
        }
    }

    /** A refusal before the load has no model: model = null, which ClassifierResult allows. */
    private fun refused(input: ClassifierInput) =
        ClassifierResult(ResultStatus.INPUT_INVALID, input.record)

    private fun loaded(inputs: List<ClassifierInput>): List<ClassifierResult> = try {
        try {
            batch(inputs)
        } catch (ignored: ModelRuntimeException.UnloadFailed) {
            // The previous model failed to close and nothing is loaded: one retry.
            batch(inputs)
        }
    } catch (error: ModelRuntimeException) {
        failed(inputs, statusOf(error))
    } catch (error: PortException) {
        // Only the assets reader throws out of a batch.
        failureRecorder.record(error.failure)
        failed(inputs, ResultStatus.MODEL_LOAD_FAILED)
    }

    private fun failed(inputs: List<ClassifierInput>, status: ResultStatus) =
        inputs.map { ClassifierResult(status, it.record) }

    private fun batch(inputs: List<ClassifierInput>): List<ClassifierResult> =
        runtime.withModel(modelId) { model ->
            val assets = assetsFor(model)
            val ref = ModelRef(model.id.value, model.sha256.hex, model.companionsSha256.hex)
            inputs.map { one(model, ref, assets, it) }
        }

    private fun assetsFor(model: LoadedModel): ClassifierAssets {
        cached?.takeIf { it.model === model }?.let { return it.assets }
        // The runtime's own failures keep their names; only the reader's are wrapped.
        val companions = runtime.companions(model.id)
        val assets = guarded(Port.ASSETS_READER) { assetsReader.read(companions) }
        cached = Cached(model, assets)
        return assets
    }

    private fun one(
        model: LoadedModel,
        ref: ModelRef,
        assets: ClassifierAssets,
        input: ClassifierInput
    ): ClassifierResult {
        fun failure(status: ResultStatus) = ClassifierResult(status, input.record, ref)

        // Blank texts and refused ids never reach here: classify refuses them first.
        val encoded =
            try {
                guarded(Port.TOKENIZER) { tensorsOrNull(assets.tokenizer, input.text) }
            } catch (error: PortException) {
                failureRecorder.record(error.failure)
                return failure(ResultStatus.INFERENCE_FAILED)
            }
        // Null is a text refused as too long: the input is at fault, so no failure is noted.
        val tensors = encoded ?: return failure(ResultStatus.INPUT_INVALID)
        val outputs =
            try {
                runtime.run(model, tensors)
            } catch (error: ModelRuntimeException) {
                return failure(runStatusOf(error))
            }
        val scores = (outputs.firstOrNull() as? FloatTensor)?.data
        val usable =
            scores != null &&
                scores.size == assets.parameters.labelIds.size &&
                scores.all { it.isFinite() }
        if (!usable) {
            return failure(ResultStatus.INFERENCE_FAILED)
        }
        val labels =
            UncertaintyRule.labels(checkNotNull(scores), assets.parameters)
                ?: return failure(ResultStatus.INFERENCE_FAILED)
        return ClassifierResult(
            status = ResultStatus.OK,
            record = input.record,
            model = ref,
            taxonomyVersion = assets.parameters.taxonomyVersion,
            labels = labels
        )
    }

    /**
     * The tensors of [text], or null when the tokenizer refuses it as too long. That is told
     * apart here, inside the guard, because past it only the type's name is left.
     */
    private fun tensorsOrNull(tokenizer: TextTokenizer, text: String): List<Tensor>? = try {
        tokenizer.encode(text)
    } catch (ignored: TextTooLong) {
        null
    }
}
