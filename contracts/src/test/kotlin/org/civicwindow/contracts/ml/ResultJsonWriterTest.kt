package org.civicwindow.contracts.ml

import java.io.File
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue
import org.junit.Test

/** The writer against the contract's committed examples. Every id and number is an example. */
class ResultJsonWriterTest {
    private val messages = mutableListOf<String>()
    private val writer = ResultJsonWriter { messages += it }

    private val classifierModel =
        ModelRef("example-classifier", "0".repeat(64), "3".repeat(64))
    private val matcherModel = ModelRef("example-matcher", "1".repeat(64), "4".repeat(64))

    // Ids built from char codes, so that no escape is in the file. U+1F600 is the valid pair
    // 0xD83D 0xDE00: one code point, two UTF-16 units.
    private val smile = String(charArrayOf(Char(0xD83D), Char(0xDE00)))

    /** The example as compact text. No string in the examples used here holds whitespace. */
    private fun example(name: String): String {
        val folder =
            checkNotNull(System.getProperty("civicwindow.mlExamples")) {
                "The system property civicwindow.mlExamples is absent: run through Gradle."
            }
        return File(folder, "$name.json").readText().filterNot { it.isWhitespace() }
    }

    private fun written(result: ClassifierResult): String = assertNotNull(writer.write(result))

    private fun written(result: MatcherResult): String = assertNotNull(writer.write(result))

    private fun classified(record: String, labels: List<LabelResult>) = ClassifierResult(
        ResultStatus.OK,
        RecordRef(record),
        classifierModel,
        "pending-L111",
        labels
    )

    private fun matched(matches: List<MatchResult>, unrankedCount: Int? = null) = MatcherResult(
        ResultStatus.OK,
        "interest-example-1",
        matcherModel,
        matches,
        unrankedCount
    )

    /** The smallest result that holds a record id. */
    private fun withId(id: String) = ClassifierResult(ResultStatus.MODEL_MISSING, RecordRef(id))

    private fun assertWritten(id: String) {
        val expected =
            """{"contract_version":"v0.1","status":"model_missing","record":{"id":"$id"}}"""
        assertEquals(expected, written(withId(id)))
        assertEquals(0, writer.refusedCount)
        assertTrue(messages.isEmpty())
    }

    private fun assertRefusedOnce(json: String?) {
        assertNull(json)
        assertEquals(1, writer.refusedCount)
        assertEquals(listOf(REFUSED_RECORD_ID), messages)
    }

    /** One certain and one uncertain label are written as the committed example has them. */
    @Test
    fun `writes a certain and an uncertain label as the committed example has them`() {
        val labels =
            listOf(
                LabelResult("topic_a", 0.91, 0.5, false),
                LabelResult("topic_b", 0.12, 0.5, true)
            )
        assertEquals(
            example("classifier_valid_mixed"),
            written(classified("record-1001", labels))
        )
    }

    /** A confidence equal to its threshold is written as not uncertain, with its chunk index. */
    @Test
    fun `writes a label at its threshold as not uncertain, with its chunk index`() {
        val labels = listOf(LabelResult("topic_c", 0.5, 0.5, false, 2))
        assertEquals(
            example("classifier_valid_at_threshold"),
            written(classified("record-1002", labels))
        )
    }

    /** No model, taxonomy version or labels. */
    @Test
    fun `writes a result without a model as the committed example has it`() {
        assertEquals(example("classifier_valid_model_missing"), written(withId("record-1004")))
    }

    /** Each match carries its threshold and uncertain mark, as the committed example does. */
    @Test
    fun `writes the threshold and the uncertain mark of each match as the example does`() {
        val matches =
            listOf(
                MatchResult(RecordRef("record-2001"), 0.7, 1, 0.5, false),
                MatchResult(RecordRef("record-2002"), 0.2, 2, 0.5, true)
            )
        assertEquals(example("matcher_valid_with_threshold"), written(matched(matches)))
    }

    /** The bounds are written as 1 and -1. */
    @Test
    fun `writes the scores at the two bounds as 1 and -1`() {
        val matches =
            listOf(
                MatchResult(RecordRef("record-2001"), 1.0, 1),
                MatchResult(RecordRef("record-2002"), -1.0, 2)
            )
        assertEquals(example("matcher_valid_score_bounds"), written(matched(matches)))
    }

    /** A model and no matches. */
    @Test
    fun `writes a failed index result with its model and no matches`() {
        val result =
            MatcherResult(ResultStatus.INDEX_FAILED, "interest-example-1", matcherModel)
        assertEquals(example("matcher_valid_index_failed"), written(result))
    }

    /** The count of records without a vector is the last member of the result. */
    @Test
    fun `writes the unranked count as the last member`() {
        val json = written(matched(emptyList(), unrankedCount = 2))
        assertTrue(json.endsWith("\"unranked_count\":2}"))
    }

    /** A result with no count has no `unranked_count` member, not even one of zero. */
    @Test
    fun `leaves out the unranked count when a result has none`() {
        assertFalse("unranked_count" in written(matched(emptyList())))
    }

    /** An ok result with no labels still holds the member, as an empty list. */
    @Test
    fun `writes the labels member as an empty list when there are no labels`() {
        assertTrue("\"labels\":[]" in written(classified("record-1001", emptyList())))
    }

    /** A match that names a chunk writes it after its uncertain mark. */
    @Test
    fun `writes the chunk index of a match after its uncertain mark`() {
        val match = MatchResult(RecordRef("record-2001"), 0.7, 1, 0.5, false, 3)
        assertTrue("\"uncertain\":false,\"chunk_index\":3}" in written(matched(listOf(match))))
    }

    /** A record id of 256 characters, the schema's most, is written unchanged. */
    @Test
    fun `writes a record id of 256 characters unchanged`() {
        assertWritten("x".repeat(256))
    }

    /** One character past the limit gives no JSON, one count and one fixed message. */
    @Test
    fun `refuses a record id of 257 characters with one count and one message`() {
        assertRefusedOnce(writer.write(withId("x".repeat(257))))
    }

    /** A high surrogate with no low one after it is not written as JSON. */
    @Test
    fun `refuses a record id with a lone high surrogate`() {
        assertRefusedOnce(writer.write(withId(Char(0xD800).toString())))
    }

    /** A low surrogate with no high one before it is not written as JSON. */
    @Test
    fun `refuses a record id with a lone low surrogate`() {
        assertRefusedOnce(writer.write(withId(String(charArrayOf(Char(0xDE00), 'a')))))
    }

    /** A result whose record id is empty is not written. */
    @Test
    fun `refuses a result with an empty record id`() {
        assertRefusedOnce(writer.write(withId("")))
    }

    /** A valid pair is written unchanged. */
    @Test
    fun `writes a record id that is a surrogate pair unchanged`() {
        assertWritten(smile)
    }

    /** One bad match id refuses the whole result, counted once. */
    @Test
    fun `refuses a whole result for one bad match id, counted once`() {
        val matches =
            listOf(
                MatchResult(RecordRef("record-2001"), 0.7, 1),
                MatchResult(RecordRef(""), 0.2, 2)
            )
        assertRefusedOnce(writer.write(matched(matches)))
    }

    /** Each refusal is counted and recorded, and a later good result is written. */
    @Test
    fun `counts and records each refusal and still writes a later good result`() {
        assertNull(writer.write(withId("")))
        assertNull(writer.write(withId(Char(0xD800).toString())))
        assertEquals(example("classifier_valid_model_missing"), written(withId("record-1004")))
        assertEquals(2, writer.refusedCount)
        assertEquals(listOf(REFUSED_RECORD_ID, REFUSED_RECORD_ID), messages)
    }

    /** No exponent and no trailing zeros. */
    @Test
    fun `writes numbers with no exponent and no trailing zeros`() {
        val expected =
            mapOf(
                0.0 to "0",
                1.0 to "1",
                0.5 to "0.5",
                0.000001 to "0.000001",
                0.123457 to "0.123457"
            )
        for ((value, text) in expected) {
            val label = LabelResult("topic_a", value, 0.5, isUncertain(value, 0.5))
            val json = written(classified("record-1001", listOf(label)))
            assertTrue("\"confidence\":$text,\"threshold\":0.5," in json, "expected $text")
        }
    }

    /** A score of minus zero is written as 0, with no sign. */
    @Test
    fun `writes a score of minus zero as 0`() {
        val json = written(matched(listOf(MatchResult(RecordRef("record-2001"), -0.0, 1))))
        assertTrue("\"score\":0,\"rank\":1" in json)
    }

    /** An unrounded number throws, and the message says nothing of its value. */
    @Test
    fun `throws on an unrounded number with a message that holds no digit`() {
        val label = LabelResult("topic_a", 0.1234567, 0.5, true)
        val error =
            assertFailsWith<IllegalArgumentException> {
                writer.write(classified("record-1001", listOf(label)))
            }
        assertTrue(assertNotNull(error.message).none { it.isDigit() })
    }

    /** The type allows this threshold. The message tells it from BigDecimal's own error. */
    @Test
    fun `throws on a threshold that is not a number, with its own message`() {
        val match = MatchResult(RecordRef("record-2001"), 0.5, 1, Double.NaN, false)
        val error =
            assertFailsWith<IllegalArgumentException> { writer.write(matched(listOf(match))) }
        assertEquals("A number to write is finite.", error.message)
    }

    /** A quote, a backslash, a line feed and U+0001. A raw string keeps its backslashes. */
    @Test
    fun `escapes a quote, a backslash and control characters in an id`() {
        val id = "a\"b\\c" + Char(0x0A) + Char(0x01)
        assertTrue(""""record":{"id":"a\"b\\c\u000a\u0001"}""" in written(withId(id)))
    }
}
