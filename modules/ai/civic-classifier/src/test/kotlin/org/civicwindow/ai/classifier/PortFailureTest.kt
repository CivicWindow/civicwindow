package org.civicwindow.ai.classifier

import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import org.civicwindow.ai.runtime.LongTensor
import org.civicwindow.contracts.ml.ResultStatus
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** A supplied part that throws gives a result; only the cause's type is recorded. */
class PortFailureTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val parameters =
        ClassifierParameters("pending-L111", listOf("topic_a"), 0.5, 1.0, Activation.SIGMOID)

    private val inputs =
        listOf(
            ClassifierInput(exampleRecord("1001"), "private words"),
            ClassifierInput(exampleRecord("1002"), "more words")
        )

    private class TestError : Error()

    @Test
    fun `a throwing tokenizer fails its own record, and only the cause's type is recorded`() {
        val tokenizer =
            TextTokenizer { text ->
                require(text != "private words") { text }
                listOf()
            }
        val failing =
            ClassifierFixture(folder.root, parameters, floatArrayOf(0f), tokenizer = tokenizer)

        val results = failing.classifier.classify(inputs)

        assertEquals(ResultStatus.INFERENCE_FAILED, results[0].status)
        assertNull(results[0].labels)
        // The second text is encoded; no tensors is the runtime's bad input.
        assertEquals(ResultStatus.INPUT_INVALID, results[1].status)
        assertEquals(
            listOf(PortFailure(Port.TOKENIZER, "IllegalArgumentException")),
            failing.failures
        )
    }

    /** The text is at fault, not the tokenizer, so no failure is noted. */
    @Test
    fun `a text that is too long gives input invalid and the others keep their result`() {
        val tokenizer =
            TextTokenizer { text ->
                if (text == "private words") throw TextTooLong()
                listOf(LongTensor("ids", listOf(1, 1), longArrayOf(1)))
            }
        val fixture =
            ClassifierFixture(folder.root, parameters, floatArrayOf(0f), tokenizer = tokenizer)

        val results = fixture.classifier.classify(inputs)

        assertEquals(ResultStatus.INPUT_INVALID, results[0].status)
        assertNull(results[0].labels)
        assertNotNull(results[0].model)
        assertEquals(ResultStatus.OK, results[1].status)
        assertEquals(emptyList(), fixture.failures)
    }

    @Test
    fun `a throwing assets reader gives every record model load failed`() {
        val reader = ClassifierAssetsReader { error("private words") }
        val fixture =
            ClassifierFixture(folder.root, parameters, floatArrayOf(0f), reader = reader)

        val results = fixture.classifier.classify(inputs)

        assertEquals(
            List(2) { ResultStatus.MODEL_LOAD_FAILED },
            results.map { it.status }
        )
        assertNull(results[0].model)
        assertEquals(
            listOf(PortFailure(Port.ASSETS_READER, "IllegalStateException")),
            fixture.failures
        )
    }

    @Test
    fun `a JVM error is not turned into a result`() {
        val tokenizer = TextTokenizer { throw TestError() }
        val fixture =
            ClassifierFixture(folder.root, parameters, floatArrayOf(0f), tokenizer = tokenizer)

        assertFailsWith<TestError> { fixture.classifier.classify(inputs) }
    }
}
