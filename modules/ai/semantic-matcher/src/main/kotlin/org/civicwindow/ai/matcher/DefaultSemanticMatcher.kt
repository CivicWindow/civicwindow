package org.civicwindow.ai.matcher

import org.civicwindow.ai.runtime.FloatTensor
import org.civicwindow.ai.runtime.LoadedModel
import org.civicwindow.ai.runtime.ModelId
import org.civicwindow.ai.runtime.ModelRuntime
import org.civicwindow.ai.runtime.ModelRuntimeException
import org.civicwindow.ai.runtime.Tensor
import org.civicwindow.contracts.ml.MatcherResult
import org.civicwindow.contracts.ml.ModelRef
import org.civicwindow.contracts.ml.RecordRef
import org.civicwindow.contracts.ml.ResultStatus
import org.civicwindow.contracts.ml.StoredVector
import org.civicwindow.contracts.ml.VectorIndex
import org.civicwindow.contracts.ml.isValidInterestId
import org.civicwindow.contracts.ml.isValidRecordId

/** The batch size when none is given. Not measured yet. */
const val DEFAULT_BATCH_SIZE = 32

/**
 * Embeds while holding the runtime; reads the index and ranks after letting go, so that a
 * slow query blocks no other model user.
 */
class DefaultSemanticMatcher(
    private val runtime: ModelRuntime,
    private val modelId: ModelId,
    private val assetsReader: MatcherAssetsReader,
    private val vectorIndex: VectorIndex,
    override val batchSize: Int = DEFAULT_BATCH_SIZE,
    private val failureRecorder: FailureRecorder = FailureRecorder {}
) : SemanticMatcher {
    private class Cached(val model: LoadedModel, val assets: MatcherAssets)

    /** A vector, or the status that says why there is none. */
    private class Embedding(val vector: FloatArray?, val failure: ResultStatus?)

    private class Batch(
        val model: ModelRef,
        val threshold: Double?,
        val embeddings: List<Embedding>
    )

    // Read and written only inside withModel, so the runtime's lock guards it. Keyed by the
    // object: the runtime gives a new one when a load succeeds after a change of the entry's
    // file, size, hash, version or companions.
    private var cached: Cached? = null

    init {
        require(batchSize > 0) { "A batch size is above 0." }
    }

    override fun rank(interest: InterestInput, records: List<RecordRef>): MatcherResult {
        require(isValidInterestId(interest.interestId)) { "The interest id is not valid." }
        val id = interest.interestId
        // A refused record id refuses the call, before any run.
        if (interest.text.isBlank() || !records.all { isValidRecordId(it.id) }) {
            return MatcherResult(ResultStatus.INPUT_INVALID, id)
        }
        val batch =
            try {
                embed(listOf(interest.text))
            } catch (error: ModelRuntimeException) {
                return MatcherResult(statusOf(error), id)
            } catch (error: PortException) {
                // Only the assets reader throws out of a batch.
                failureRecorder.record(error.failure)
                return MatcherResult(ResultStatus.MODEL_LOAD_FAILED, id)
            }
        val model = batch.model
        val embedding = batch.embeddings.single()
        val query =
            embedding.vector
                ?: return MatcherResult(checkNotNull(embedding.failure), id, model)
        // A set, so that a found vector is checked without a search through a list.
        val wanted = records.toSet()
        val asked = wanted.toList()
        val found =
            try {
                // toList() so that a lazy list fails here too.
                guarded(Port.VECTOR_INDEX) { vectorIndex.vectors(model.pair, asked).toList() }
            } catch (error: PortException) {
                failureRecorder.record(error.failure)
                return MatcherResult(ResultStatus.INDEX_FAILED, id, model)
            }
        val scored =
            found
                // The index promises this; a vector of another pair is still never ranked.
                .filter { it.pair == model.pair && it.record in wanted }
                .distinctBy { it.record }
                .map {
                    val score =
                        Ranking.score(query, it.vector)
                            ?: return MatcherResult(ResultStatus.INFERENCE_FAILED, id, model)
                    it.record to score
                }
        val unranked = wanted.size - scored.size
        return MatcherResult(
            status = ResultStatus.OK,
            interestId = id,
            model = model,
            matches = Ranking.ranked(scored, batch.threshold),
            unrankedCount = unranked.takeIf { it > 0 }
        )
    }

    override fun index(records: List<RecordText>): ResultStatus {
        require(records.size <= batchSize) { "At most $batchSize records at once." }
        // A blank text or a refused id skips that record only.
        val usable = records.filter { it.text.isNotBlank() && isValidRecordId(it.record.id) }
        if (usable.isEmpty()) {
            return if (records.isEmpty()) ResultStatus.OK else ResultStatus.INPUT_INVALID
        }
        val batch =
            try {
                embed(usable.map { it.text })
            } catch (error: ModelRuntimeException) {
                return statusOf(error)
            } catch (error: PortException) {
                failureRecorder.record(error.failure)
                return ResultStatus.MODEL_LOAD_FAILED
            }
        val stored =
            usable.zip(batch.embeddings).mapNotNull { (text, embedding) ->
                embedding.vector?.let { StoredVector(text.record, batch.model.pair, it) }
            }
        try {
            guarded(Port.VECTOR_INDEX) { vectorIndex.put(stored) }
        } catch (error: PortException) {
            failureRecorder.record(error.failure)
            return ResultStatus.INDEX_FAILED
        }
        // A record that is itself at fault never hides a fault of the model or the tokenizer.
        val failures = batch.embeddings.mapNotNull { it.failure }
        val leftOut = failures.isNotEmpty() || usable.size < records.size
        return failures.firstOrNull { it != ResultStatus.INPUT_INVALID }
            ?: if (leftOut) ResultStatus.INPUT_INVALID else ResultStatus.OK
    }

    private fun embed(texts: List<String>): Batch = try {
        batchOf(texts)
    } catch (ignored: ModelRuntimeException.UnloadFailed) {
        // The previous model failed to close and nothing is loaded: one retry.
        batchOf(texts)
    }

    private fun batchOf(texts: List<String>): Batch = runtime.withModel(modelId) { model ->
        val assets = assetsFor(model)
        val ref = ModelRef(model.id.value, model.sha256.hex, model.companionsSha256.hex)
        Batch(ref, assets.threshold, texts.map { one(model, assets, it) })
    }

    /** One text. A failure is this text's alone; a JVM Error is not caught. */
    private fun one(model: LoadedModel, assets: MatcherAssets, text: String): Embedding {
        val encoded =
            try {
                guarded(Port.TOKENIZER) { tensorsOrNull(assets.tokenizer, text) }
            } catch (error: PortException) {
                failureRecorder.record(error.failure)
                return Embedding(null, ResultStatus.INFERENCE_FAILED)
            }
        // Null is a text refused as too long: the input is at fault, so no failure is noted.
        val tensors = encoded ?: return Embedding(null, ResultStatus.INPUT_INVALID)
        val outputs =
            try {
                runtime.run(model, tensors)
            } catch (error: ModelRuntimeException) {
                return Embedding(null, runStatusOf(error))
            }
        // An all-zero output has no cosine, and the index would refuse its whole batch. The
        // any() is also false for an empty output.
        val vector =
            (outputs.firstOrNull() as? FloatTensor)
                ?.data
                ?.takeIf { data -> data.any { it != 0f } && data.all { it.isFinite() } }
        return if (vector == null) {
            Embedding(null, ResultStatus.INFERENCE_FAILED)
        } else {
            Embedding(vector, null)
        }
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

    private fun assetsFor(model: LoadedModel): MatcherAssets {
        cached?.takeIf { it.model === model }?.let { return it.assets }
        // The runtime's own failures keep their names; only the reader's are wrapped.
        val companions = runtime.companions(model.id)
        val assets = guarded(Port.ASSETS_READER) { assetsReader.read(companions) }
        cached = Cached(model, assets)
        return assets
    }
}
