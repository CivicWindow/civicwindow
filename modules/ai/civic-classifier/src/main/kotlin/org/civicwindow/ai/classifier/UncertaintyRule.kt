package org.civicwindow.ai.classifier

import java.math.BigDecimal
import java.math.RoundingMode
import kotlin.math.exp
import org.civicwindow.contracts.ml.LabelResult
import org.civicwindow.contracts.ml.isUncertain

/** The one place where a confidence is made and marked uncertain. */
internal object UncertaintyRule {
    private const val WRITTEN_DECIMALS = 6

    /** The number as a result writes it. Everything after this compares written numbers. */
    fun written(value: Double): Double =
        BigDecimal(value).setScale(WRITTEN_DECIMALS, RoundingMode.HALF_EVEN).toDouble()

    /**
     * The labels of one record, highest confidence first, equal ones by label id.
     * [outputs] are the model's finite raw scores, one for each label id. Null when dividing
     * by the temperature overflows: no confidence can then be stated.
     */
    fun labels(outputs: FloatArray, parameters: ClassifierParameters): List<LabelResult>? {
        val scaled = outputs.map { it.toDouble() / parameters.temperature }
        if (!scaled.all { it.isFinite() }) {
            return null
        }
        val confidences =
            when (parameters.activation) {
                Activation.SIGMOID -> scaled.map { 1.0 / (1.0 + exp(-it)) }
                Activation.SOFTMAX -> softmax(scaled)
            }
        val threshold = written(parameters.threshold)
        return parameters.labelIds
            .zip(confidences)
            .map { (labelId, raw) ->
                // No clamp: a sigmoid or softmax of finite numbers is within 0 to 1.
                val confidence = written(raw)
                val uncertain = isUncertain(confidence, threshold)
                LabelResult(labelId, confidence, threshold, uncertain)
            }
            .sortedWith(compareByDescending<LabelResult> { it.confidence }.thenBy { it.labelId })
    }

    private fun softmax(values: List<Double>): List<Double> {
        val highest = values.max()
        val powers = values.map { exp(it - highest) }
        val total = powers.sum()
        return powers.map { it / total }
    }
}
