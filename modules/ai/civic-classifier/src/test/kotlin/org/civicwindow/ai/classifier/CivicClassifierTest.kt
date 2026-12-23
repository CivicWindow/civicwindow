package org.civicwindow.ai.classifier

import kotlin.math.ln
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue
import org.civicwindow.contracts.ml.LabelResult
import org.civicwindow.contracts.ml.ResultStatus
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** Issue #38's classifier cases, run through the real runtime with a SUBSTITUTE engine. */
class CivicClassifierTest {
    @get:Rule
    val folder = TemporaryFolder()

    // Output order is topic_b first, so a result that is not sorted fails. 0.5 is a TEST
    // threshold, not a measured or proposed value.
    private val parameters =
        ClassifierParameters(
            taxonomyVersion = "pending-L111",
            labelIds = listOf("topic_b", "topic_a"),
            threshold = 0.5,
            temperature = 1.0,
            activation = Activation.SIGMOID,
        )

    private fun logit(probability: Double) = ln(probability / (1.0 - probability)).toFloat()

    private fun fixture(scores: FloatArray) = ClassifierFixture(folder.root, parameters, scores)

    private fun classify(fixture: ClassifierFixture) =
        fixture.classifier
            .classify(listOf(ClassifierInput(exampleRecord("1001"), "example text")))
            .single()

    /**
     * The committed ml_result example, whitespace removed, with the substitute files'
     * hashes in place.
     */
    private fun example(fixture: ClassifierFixture) =
        contractExample("classifier_valid_mixed")
            .filterNot { it.isWhitespace() }
            .replace("0".repeat(64), fixture.modelHash)
            .replace("3".repeat(64), fixture.companionsHash)

    @Test
    fun aConfidentLabelIsNotUncertainAndTheResultMatchesTheContractExample() {
        val fixture = fixture(floatArrayOf(logit(0.12), logit(0.91)))

        val result = classify(fixture)

        val first = checkNotNull(result.labels).first()
        assertEquals(LabelResult("topic_a", 0.91, 0.5, false), first)
        assertEquals(fixture.modelHash, result.model?.sha256)
        assertEquals(fixture.companionsHash, result.model?.companionsSha256)
        assertEquals(example(fixture), okJson(result))
    }

    private fun classifyWithTinyTemperature(activation: Activation) =
        classify(
            ClassifierFixture(
                folder.root,
                parameters.copy(temperature = Double.MIN_VALUE, activation = activation),
                floatArrayOf(1f, 0f),
            ),
        )

    @Test
    fun anOverflowingSoftmaxIsAnInferenceFailureAndNotAnException() {
        val result = classifyWithTinyTemperature(Activation.SOFTMAX)

        assertEquals(ResultStatus.INFERENCE_FAILED, result.status)
        assertNull(result.labels)
    }

    @Test
    fun anOverflowingSigmoidIsNotReportedAsAConfidenceOfOne() {
        val result = classifyWithTinyTemperature(Activation.SIGMOID)

        assertEquals(ResultStatus.INFERENCE_FAILED, result.status)
        assertNull(result.labels)
    }

    @Test
    fun aLabelBelowTheThresholdIsMarkedAndKeptAndOneAtTheThresholdIsNot() {
        // A raw score of 0 gives exactly 0.5, the test threshold.
        val result = classify(fixture(floatArrayOf(logit(0.12), 0.0f)))

        val byId = checkNotNull(result.labels).associateBy { it.labelId }
        assertEquals(2, byId.size)
        assertTrue(checkNotNull(byId["topic_b"]).uncertain)
        assertEquals(0.12, byId["topic_b"]?.confidence)
        assertEquals(0.5, byId["topic_a"]?.confidence)
        assertFalse(checkNotNull(byId["topic_a"]).uncertain)
    }
}
