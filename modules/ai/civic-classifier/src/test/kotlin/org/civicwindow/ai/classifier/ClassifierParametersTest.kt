package org.civicwindow.ai.classifier

import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNull
import org.civicwindow.ai.runtime.LongTensor
import org.civicwindow.contracts.ml.ResultStatus
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** Parameters whose taxonomy version or label ids no result can carry are refused. */
class ClassifierParametersTest {
    @get:Rule
    val folder = TemporaryFolder()

    private fun parameters(
        taxonomyVersion: String = "pending-L111",
        labelIds: List<String> = listOf("topic_a")
    ) = ClassifierParameters(taxonomyVersion, labelIds, 0.5, 1.0, Activation.SIGMOID)

    @Test
    fun `refuses a bad taxonomy version with a message that does not name it`() {
        listOf("", " v1", "v1\ndraft").forEach { version ->
            val error =
                assertFailsWith<IllegalArgumentException> {
                    parameters(taxonomyVersion = version)
                }
            assertEquals("The taxonomy version is not valid.", error.message)
        }
    }

    /** The bad label is second, so every label is checked. */
    @Test
    fun `refuses a bad label id after a good one with a message that does not name it`() {
        listOf("", "bad label", "topic|b", "a".repeat(2049)).forEach { label ->
            val error =
                assertFailsWith<IllegalArgumentException> {
                    parameters(labelIds = listOf("topic_a", label))
                }
            assertEquals("A label id is not valid.", error.message)
        }
    }

    @Test
    fun `accepts the longest label id and a taxonomy version with a space`() {
        val label = "a".repeat(2048)

        val accepted = parameters("v1 draft", listOf(label))

        assertEquals("v1 draft", accepted.taxonomyVersion)
        assertEquals(listOf(label), accepted.labelIds)
    }

    @Test
    fun `a reader that builds bad parameters gives a load failure for every record`() {
        val tokenizer =
            TextTokenizer { listOf(LongTensor("ids", listOf(1, 1), longArrayOf(1))) }
        val reader =
            ClassifierAssetsReader {
                ClassifierAssets(tokenizer, parameters(labelIds = listOf("bad label")))
            }
        val fixture =
            ClassifierFixture(folder.root, parameters(), floatArrayOf(0f), reader = reader)
        val inputs =
            listOf(
                ClassifierInput(exampleRecord("1001"), "text"),
                ClassifierInput(exampleRecord("1002"), "more text")
            )

        val results = fixture.classifier.classify(inputs)

        assertEquals(
            List(2) { ResultStatus.MODEL_LOAD_FAILED },
            results.map { it.status }
        )
        results.forEach { assertNull(it.model) }
        assertEquals(
            listOf(PortFailure(Port.ASSETS_READER, "IllegalArgumentException")),
            fixture.failures
        )
    }
}
