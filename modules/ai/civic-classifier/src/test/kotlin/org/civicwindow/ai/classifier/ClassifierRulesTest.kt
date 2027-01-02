package org.civicwindow.ai.classifier

import java.nio.ByteBuffer
import kotlin.math.ln
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNotEquals
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import org.civicwindow.ai.runtime.LoadedModel
import org.civicwindow.ai.runtime.ModelId
import org.civicwindow.ai.runtime.ModelRuntime
import org.civicwindow.ai.runtime.ModelRuntimeException
import org.civicwindow.ai.runtime.Tensor
import org.civicwindow.contracts.ml.ClassifierResult
import org.civicwindow.contracts.ml.RECORD_ID_MAX_CODE_POINTS
import org.civicwindow.contracts.ml.RecordRef
import org.civicwindow.contracts.ml.ResultStatus
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** The classifier's rule tests. Thresholds here are TEST values. SUBSTITUTE engine. */
class ClassifierRulesTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val id = ModelId("example-classifier")
    private val parameters =
        ClassifierParameters(
            "pending-L111",
            listOf("topic_b", "topic_a"),
            0.5,
            1.0,
            Activation.SIGMOID
        )
    private val input = ClassifierInput(exampleRecord("1001"), "example text")

    private fun fixture(
        scores: FloatArray = floatArrayOf(0f, 0f),
        used: ClassifierParameters = parameters,
        modelText: String = "substitute classifier",
        manifestCompanionHash: String? = null,
        beforeRun: () -> Unit = {},
        unloadFailures: Int = 0
    ) = ClassifierFixture(
        folder.newFolder(),
        used,
        scores,
        modelText = modelText,
        manifestCompanionHash = manifestCompanionHash,
        beforeRun = beforeRun,
        unloadFailures = unloadFailures
    )

    // Ids built from char codes, so that no escape is in the file. U+1F600 is the valid pair
    // 0xD83D 0xDE00: one code point, two UTF-16 units.
    private val smile = String(charArrayOf(Char(0xD83D), Char(0xDE00)))

    /** The status of one record with [id], and the model runs made. */
    private fun classifyOne(id: String): Pair<ResultStatus, Int> {
        var runs = 0
        val counted = fixture(beforeRun = { runs++ })
        val result = counted.classifier.classify(listOf(ClassifierInput(RecordRef(id), "text")))
        return result.single().status to runs
    }

    private fun classify(fixture: ClassifierFixture): ClassifierResult =
        fixture.classifier.classify(listOf(input)).single()

    /** A SUBSTITUTE runtime whose load always fails, to reach every named failure. */
    private class FailingRuntime(private val failure: ModelRuntimeException) : ModelRuntime {
        var loads = 0

        override val loadedModel: LoadedModel? = null

        override fun load(id: ModelId): LoadedModel = throw failure

        override fun <T> withModel(id: ModelId, block: (LoadedModel) -> T): T {
            loads++
            throw failure
        }

        override fun companions(id: ModelId): Map<String, ByteBuffer> = throw failure

        override fun run(model: LoadedModel, inputs: List<Tensor>): List<Tensor> = throw failure

        override fun unload() = Unit
    }

    private fun assertStatus(expected: ResultStatus, failure: ModelRuntimeException) {
        val classifier =
            DefaultCivicClassifier(FailingRuntime(failure), id, { error("not reached") })
        val result = classifier.classify(listOf(input)).single()
        assertEquals(expected, result.status)
        assertNull(result.model)
        assertNull(result.labels)
    }

    @Test
    fun `an invalid model id gives model missing`() =
        assertStatus(ResultStatus.MODEL_MISSING, ModelRuntimeException.InvalidModelId("x"))

    @Test
    fun `an unavailable manifest gives model load failed`() = assertStatus(
        ResultStatus.MODEL_LOAD_FAILED,
        ModelRuntimeException.ManifestUnavailable(id, "X")
    )

    @Test
    fun `a model with no manifest entry gives model missing`() =
        assertStatus(ResultStatus.MODEL_MISSING, ModelRuntimeException.NoManifestEntry(id))

    @Test
    fun `an invalid model path gives model missing`() =
        assertStatus(ResultStatus.MODEL_MISSING, ModelRuntimeException.InvalidModelPath(id))

    @Test
    fun `a missing model file gives model missing`() =
        assertStatus(ResultStatus.MODEL_MISSING, ModelRuntimeException.ModelFileMissing(id))

    @Test
    fun `a wrong file size gives model hash mismatch`() =
        assertStatus(ResultStatus.MODEL_HASH_MISMATCH, ModelRuntimeException.SizeMismatch(id))

    @Test
    fun `a wrong file hash gives model hash mismatch`() =
        assertStatus(ResultStatus.MODEL_HASH_MISMATCH, ModelRuntimeException.HashMismatch(id))

    @Test
    fun `an incompatible model gives model incompatible`() = assertStatus(
        ResultStatus.MODEL_INCOMPATIBLE,
        ModelRuntimeException.IncompatibleModel(id, "other")
    )

    @Test
    fun `a failed load gives model load failed`() =
        assertStatus(ResultStatus.MODEL_LOAD_FAILED, ModelRuntimeException.LoadFailed(id, "X"))

    @Test
    fun `a model that is not loaded gives inference failed`() =
        assertStatus(ResultStatus.INFERENCE_FAILED, ModelRuntimeException.ModelNotLoaded(id))

    @Test
    fun `a bad input for the runtime gives input invalid`() =
        assertStatus(ResultStatus.INPUT_INVALID, ModelRuntimeException.BadInput("x"))

    @Test
    fun `a failed run gives inference failed`() =
        assertStatus(ResultStatus.INFERENCE_FAILED, ModelRuntimeException.RunFailed(id, "X"))

    @Test
    fun `a failed unload is retried once and then gives model load failed`() {
        val runtime = FailingRuntime(ModelRuntimeException.UnloadFailed(id, Exception()))
        val classifier = DefaultCivicClassifier(runtime, id, { error("not reached") })

        val result = classifier.classify(listOf(input)).single()

        assertEquals(ResultStatus.MODEL_LOAD_FAILED, result.status)
        assertEquals(2, runtime.loads)
    }

    @Test
    fun `softmax with a temperature of two gives the hand-computed confidences`() {
        // [2, 0] / 2 = [1, 0]; e / (e + 1) and 1 / (e + 1).
        val used = parameters.copy(temperature = 2.0, activation = Activation.SOFTMAX)

        val labels = checkNotNull(classify(fixture(floatArrayOf(2f, 0f), used)).labels)

        assertEquals(listOf("topic_b", "topic_a"), labels.map { it.labelId })
        assertEquals(listOf(0.731059, 0.268941), labels.map { it.confidence })
    }

    @Test
    fun `a non-finite output gives inference failed and no labels`() {
        val values = listOf(Float.NaN, Float.POSITIVE_INFINITY, Float.NEGATIVE_INFINITY)
        for (value in values) {
            val result = classify(fixture(floatArrayOf(value, 0f)))

            assertEquals(ResultStatus.INFERENCE_FAILED, result.status)
            assertNull(result.labels)
        }
    }

    @Test
    fun `a refused companion file gives model hash mismatch and no model`() {
        val result = classify(fixture(manifestCompanionHash = "f".repeat(64)))

        assertEquals(ResultStatus.MODEL_HASH_MISMATCH, result.status)
        assertNull(result.model)
    }

    @Test
    fun `rounds to six decimals and orders labels that are then equal by their id`() {
        assertEquals(0.91, UncertaintyRule.written(0.91f.toDouble()))
        fun logit(probability: Double) = ln(probability / (1.0 - probability)).toFloat()

        // topic_b is higher before rounding; written, they are equal, so label id orders them.
        val scores = floatArrayOf(logit(0.6400003), logit(0.6400000))
        val labels = checkNotNull(classify(fixture(scores)).labels)

        assertEquals(listOf("topic_a", "topic_b"), labels.map { it.labelId })
        assertEquals(listOf(0.64, 0.64), labels.map { it.confidence })
    }

    @Test
    fun `the result names the model that was loaded`() {
        val first = fixture()
        val second = fixture(modelText = "another substitute classifier")

        assertNotEquals(first.modelHash, second.modelHash)
        assertEquals(first.modelHash, classify(first).model?.sha256)
        assertEquals(second.modelHash, classify(second).model?.sha256)
    }

    @Test
    fun `a load failure thrown by a run gives inference failed and still names the model`() {
        val failing =
            fixture(beforeRun = { throw ModelRuntimeException.LoadFailed(id, "X") })

        val result = classify(failing)

        assertEquals(ResultStatus.INFERENCE_FAILED, result.status)
        assertNotNull(result.model)
    }

    @Test
    fun `the batch size is 32 by default and a call over the batch size throws`() {
        assertEquals(32, fixture().classifier.batchSize)
        val small =
            ClassifierFixture(
                folder.newFolder(),
                parameters,
                floatArrayOf(0f, 0f),
                batchSize = 1
            )

        assertFailsWith<IllegalArgumentException> {
            small.classifier.classify(listOf(input, input))
        }
    }

    /** The limit is kept, not split; a full batch holds the model once. */
    @Test
    fun `runs 32 inputs in one hold of the model and refuses 33 with no run`() {
        val many = (1..33).map { ClassifierInput(exampleRecord("${3000 + it}"), "text") }
        var runs = 0
        val full = fixture(beforeRun = { runs++ })

        val results = full.classifier.classify(many.take(32))

        assertEquals(List(32) { ResultStatus.OK }, results.map { it.status })
        assertEquals(1, full.runtime.withModelCalls)
        assertEquals(32, runs)

        var refusedRuns = 0
        val over = fixture(beforeRun = { refusedRuns++ })
        assertFailsWith<IllegalArgumentException> { over.classifier.classify(many) }
        assertEquals(0, over.runtime.withModelCalls)
        assertEquals(0, refusedRuns)
    }

    /**
     * One retry after UnloadFailed, which can succeed. The failing case is
     * [`a failed unload is retried once and then gives model load failed`].
     */
    @Test
    fun `a failed unload is retried once and the retry can succeed`() {
        val retried = fixture(unloadFailures = 1)

        val result = classify(retried)

        assertEquals(ResultStatus.OK, result.status)
        assertEquals(2, retried.runtime.withModelCalls)
    }

    /** An id outside 1 to L code points is input_invalid, with no run. */
    @Test
    fun `an empty or too long record id gives input invalid with no run`() {
        val refused = ResultStatus.INPUT_INVALID to 0

        assertEquals(refused, classifyOne(""))
        assertEquals(refused, classifyOne("x".repeat(RECORD_ID_MAX_CODE_POINTS + 1)))
        assertEquals(ResultStatus.OK, classifyOne("x".repeat(RECORD_ID_MAX_CODE_POINTS)).first)
    }

    /** L counts code points, as the schema does, not UTF-16 units. */
    @Test
    fun `the record id limit counts a character outside the BMP as one`() {
        val atLimit = smile.repeat(RECORD_ID_MAX_CODE_POINTS)
        val pastLimit = smile.repeat(RECORD_ID_MAX_CODE_POINTS + 1)

        assertEquals(ResultStatus.OK, classifyOne(atLimit).first)
        assertEquals(ResultStatus.INPUT_INVALID to 0, classifyOne(pastLimit))
    }

    /** An unpaired surrogate is input_invalid with no run; a valid pair is not. */
    @Test
    fun `a record id with an unpaired surrogate gives input invalid with no run`() {
        val refused = ResultStatus.INPUT_INVALID to 0

        assertEquals(refused, classifyOne(Char(0xD800).toString()))
        assertEquals(refused, classifyOne(String(charArrayOf(Char(0xDE00), 'a'))))
        assertEquals(ResultStatus.OK, classifyOne(smile).first)
    }

    /** The size check counts refused records; 33 with one refused still throw. */
    @Test
    fun `a refused record counts toward the batch size, so 33 inputs still throw`() {
        val many = (1..32).map { ClassifierInput(exampleRecord("${5000 + it}"), "text") }
        val withRefused = many + ClassifierInput(RecordRef(""), "text")
        var runs = 0
        val over = fixture(beforeRun = { runs++ })

        assertEquals(32, over.classifier.batchSize)
        assertFailsWith<IllegalArgumentException> { over.classifier.classify(withRefused) }
        assertEquals(0, over.runtime.withModelCalls)
        assertEquals(0, runs)
    }

    /**
     * In a mixed batch each result sits at its input's index. Refused
     * ids and blank texts are input_invalid with model = null; only valid records run.
     */
    @Test
    fun `a mixed batch keeps each result at its input's index`() {
        val inputs =
            listOf(
                ClassifierInput(RecordRef("6001"), "text"),
                ClassifierInput(RecordRef(""), "text"),
                ClassifierInput(RecordRef("6003"), " "),
                ClassifierInput(RecordRef("6004"), "text"),
                ClassifierInput(RecordRef(Char(0xDE00).toString()), "text")
            )
        var runs = 0
        val mixed = fixture(beforeRun = { runs++ })

        val results = mixed.classifier.classify(inputs)

        assertEquals(inputs.map { it.record.id }, results.map { it.record.id })
        val invalid = ResultStatus.INPUT_INVALID
        assertEquals(
            listOf(ResultStatus.OK, invalid, invalid, ResultStatus.OK, invalid),
            results.map { it.status }
        )
        assertEquals(listOf(true, false, false, true, false), results.map { it.model != null })
        assertEquals(1, mixed.runtime.withModelCalls)
        assertEquals(2, runs)
    }

    /** Only refused records means no load and no run, model null. */
    @Test
    fun `a batch of only refused records gives input invalid with no load`() {
        val inputs =
            listOf(
                ClassifierInput(RecordRef(""), "text"),
                ClassifierInput(RecordRef("x".repeat(RECORD_ID_MAX_CODE_POINTS + 1)), "text"),
                ClassifierInput(RecordRef(Char(0xD800).toString()), "text"),
                ClassifierInput(RecordRef("7004"), "")
            )
        var runs = 0
        val refused = fixture(beforeRun = { runs++ })

        val results = refused.classifier.classify(inputs)

        assertEquals(List(4) { ResultStatus.INPUT_INVALID }, results.map { it.status })
        assertEquals(List(4) { null }, results.map { it.model })
        assertEquals(0, refused.runtime.withModelCalls)
        assertEquals(0, runs)
    }

    /** In a mixed batch whose load fails, a refused record stays input_invalid. */
    @Test
    fun `a failed load keeps a refused record input invalid and gives the others its status`() {
        val runtime = FailingRuntime(ModelRuntimeException.LoadFailed(id, "X"))
        val classifier = DefaultCivicClassifier(runtime, id, { error("not reached") })
        val inputs = listOf(ClassifierInput(RecordRef(""), "text"), input)

        val results = classifier.classify(inputs)

        val statuses = listOf(ResultStatus.INPUT_INVALID, ResultStatus.MODEL_LOAD_FAILED)
        assertEquals(statuses, results.map { it.status })
        assertEquals(inputs.map { it.record }, results.map { it.record })
        assertEquals(listOf(null, null), results.map { it.model })
        assertEquals(1, runtime.loads)

        val onlyRefused = FailingRuntime(ModelRuntimeException.LoadFailed(id, "X"))
        DefaultCivicClassifier(onlyRefused, id, { error("not reached") })
            .classify(listOf(ClassifierInput(RecordRef(""), "text")))
        assertEquals(0, onlyRefused.loads)
    }
}
