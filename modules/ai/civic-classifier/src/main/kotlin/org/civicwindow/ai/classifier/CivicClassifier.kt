package org.civicwindow.ai.classifier

import java.nio.ByteBuffer
import org.civicwindow.ai.runtime.Tensor
import org.civicwindow.contracts.ml.ClassifierResult
import org.civicwindow.contracts.ml.RecordRef
import org.civicwindow.contracts.ml.isValidLabelId
import org.civicwindow.contracts.ml.isValidTaxonomyVersion

/**
 * One record to classify. [text] is the record's title and nothing else. Callers leave out
 * records whose title is missing or blank.
 */
data class ClassifierInput(val record: RecordRef, val text: String)

/**
 * The only way the app classifies a record. The uncertain rule is applied here and nowhere
 * else. Calls block; keep them off the main thread.
 */
interface CivicClassifier {
    /** The most inputs one call takes. The model is held for the whole call. */
    val batchSize: Int

    /**
     * One result for each input, in the same order. A failure is a result, not an exception.
     * A JVM `Error`, what a [FailureRecorder] throws and the one runtime case that the
     * inference-runtime architecture names as an `IllegalArgumentException` pass through.
     * More than [batchSize] inputs is a programming error and throws.
     */
    fun classify(inputs: List<ClassifierInput>): List<ClassifierResult>
}

/** How the model's raw outputs become confidences. The taxonomy decides single or multi-label. */
enum class Activation { SIGMOID, SOFTMAX }

/**
 * What belongs to one model file besides its weights. Every value comes from that model's
 * parameters file; none is fixed in code. The threshold's value is still to be measured.
 *
 * @property labelIds the label of each output index, in output order.
 */
data class ClassifierParameters(
    val taxonomyVersion: String,
    val labelIds: List<String>,
    val threshold: Double,
    val temperature: Double,
    val activation: Activation
) {
    init {
        require(isValidTaxonomyVersion(taxonomyVersion)) { "The taxonomy version is not valid." }
        require(labelIds.all(::isValidLabelId)) { "A label id is not valid." }
        require(labelIds.isNotEmpty() && labelIds.toSet().size == labelIds.size) {
            "Label ids are present and distinct."
        }
        require(threshold in 0.0..1.0) { "A threshold is from 0 to 1." }
        require(temperature > 0.0 && temperature.isFinite()) { "A temperature is above 0." }
    }
}

/** Turns text into the model's input tensors. The real tokenizer is not chosen yet. */
fun interface TextTokenizer {
    /**
     * The model's input tensors for [text].
     *
     * @throws TextTooLong when the tokenizer refuses the text because it is longer than the
     *   model takes. The classifier then gives `input_invalid`; any other exception gives
     *   `inference_failed`.
     */
    fun encode(text: String): List<Tensor>
}

/**
 * Thrown by a [TextTokenizer] that refuses a text because it is longer than the model takes. Its
 * message is fixed, so it holds no part of the text.
 */
class TextTooLong : Exception("The text is longer than the model takes.")

/** The tokenizer and parameters of one model. */
class ClassifierAssets(val tokenizer: TextTokenizer, val parameters: ClassifierParameters)

/** For a [ClassifierAssetsReader]'s companion files it cannot read. Any exception counts. */
class UnreadableAssets(reason: String) : Exception(reason)

/**
 * Reads the companion files that the runtime has verified. The parameters file's format is
 * not fixed, so no reader of the real format exists yet.
 */
fun interface ClassifierAssetsReader {
    fun read(companions: Map<String, ByteBuffer>): ClassifierAssets
}
