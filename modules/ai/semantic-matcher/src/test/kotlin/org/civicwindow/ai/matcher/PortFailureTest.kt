package org.civicwindow.ai.matcher

import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import org.civicwindow.ai.runtime.LongTensor
import org.civicwindow.contracts.ml.ModelPair
import org.civicwindow.contracts.ml.RecordRef
import org.civicwindow.contracts.ml.ResultStatus
import org.civicwindow.contracts.ml.StoredVector
import org.civicwindow.contracts.ml.VectorIndex
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/**
 * A supplied part that throws gives a result; only the cause's type is recorded.
 * SUBSTITUTE model, tokenizer, assets reader and index.
 */
class PortFailureTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val interest = InterestInput("interest-example-1", "private words")
    private val records = listOf(exampleRecord("2001"))
    private val texts = records.map { RecordText(it, "record words") }

    private class TestError : Error()

    private val brokenIndex =
        object : VectorIndex {
            override fun vectors(pair: ModelPair, records: List<RecordRef>): List<StoredVector> =
                throw IllegalStateException("private words")

            override fun put(vectors: List<StoredVector>): Unit =
                throw UnsupportedOperationException("private words")

            override fun deleteForRecord(record: RecordRef) = Unit

            override fun deleteAll() = Unit
        }

    @Test
    fun `a throwing tokenizer gives inference failed for rank and for index`() {
        val tokenizer = TextTokenizer { text -> throw IllegalArgumentException(text) }
        val fixture = MatcherFixture(folder.root, tokenizer = tokenizer)

        val result = fixture.matcher.rank(interest, records)
        val indexed = fixture.matcher.index(texts)

        assertEquals(ResultStatus.INFERENCE_FAILED, result.status)
        assertNull(result.matches)
        assertEquals(ResultStatus.INFERENCE_FAILED, indexed)
        assertEquals(
            List(2) { PortFailure(Port.TOKENIZER, "IllegalArgumentException") },
            fixture.failures
        )
    }

    /** Too long for "long words", broken for "broken words", a tensor for any other text. */
    private val byWords =
        TextTokenizer { text ->
            if (text == "long words") throw TextTooLong()
            check(text != "broken words") { text }
            listOf(LongTensor("ids", listOf(1, 1), longArrayOf(1)))
        }

    private fun textsOf(vararg words: String) = words.mapIndexed { position, text ->
        RecordText(exampleRecord("${2001 + position}"), text)
    }

    /** The text is at fault, not the tokenizer, so no failure is noted. */
    @Test
    fun `an interest that is too long gives input invalid and names the model`() {
        val fixture = MatcherFixture(folder.root, tokenizer = byWords)

        val result = fixture.matcher.rank(InterestInput("interest-1", "long words"), records)

        assertEquals(ResultStatus.INPUT_INVALID, result.status)
        assertNotNull(result.model)
        assertNull(result.matches)
        assertEquals(emptyList(), fixture.failures)
    }

    @Test
    fun `a record that is too long gives input invalid and the others are stored`() {
        val fixture = MatcherFixture(folder.root, tokenizer = byWords)

        val status = fixture.matcher.index(textsOf("record words", "long words", "more words"))

        assertEquals(ResultStatus.INPUT_INVALID, status)
        val ids = fixture.index.stored.map { it.record.id }
        assertEquals(listOf("record-2001", "record-2003"), ids)
        assertEquals(emptyList(), fixture.failures)
    }

    @Test
    fun `a text that is too long does not hide a broken tokenizer`() {
        val fixture = MatcherFixture(folder.root, tokenizer = byWords)

        val status = fixture.matcher.index(textsOf("long words", "broken words", "more words"))

        assertEquals(ResultStatus.INFERENCE_FAILED, status)
        assertEquals(listOf("record-2003"), fixture.index.stored.map { it.record.id })
        assertEquals(
            listOf(PortFailure(Port.TOKENIZER, "IllegalStateException")),
            fixture.failures
        )
    }

    @Test
    fun `a throwing assets reader gives model load failed for rank and for index`() {
        val reader = MatcherAssetsReader { error("private words") }
        val fixture = MatcherFixture(folder.root, reader = reader)

        val result = fixture.matcher.rank(interest, records)
        val indexed = fixture.matcher.index(texts)

        assertEquals(ResultStatus.MODEL_LOAD_FAILED, result.status)
        assertNull(result.model)
        assertEquals(ResultStatus.MODEL_LOAD_FAILED, indexed)
        assertEquals(
            List(2) { PortFailure(Port.ASSETS_READER, "IllegalStateException") },
            fixture.failures
        )
    }

    @Test
    fun `a throwing vector index gives index failed for reading and for writing`() {
        val fixture = MatcherFixture(folder.root, failingIndex = brokenIndex)

        val result = fixture.matcher.rank(interest, records)
        val indexed = fixture.matcher.index(texts)

        assertEquals(ResultStatus.INDEX_FAILED, result.status)
        assertEquals(fixture.modelHash, result.model?.sha256)
        assertNull(result.matches)
        assertEquals(ResultStatus.INDEX_FAILED, indexed)
        assertEquals(
            listOf(
                PortFailure(Port.VECTOR_INDEX, "IllegalStateException"),
                PortFailure(Port.VECTOR_INDEX, "UnsupportedOperationException")
            ),
            fixture.failures
        )
    }

    @Test
    fun `a JVM error is not turned into a result`() {
        val tokenizer = TextTokenizer { throw TestError() }
        val fixture = MatcherFixture(folder.root, tokenizer = tokenizer)

        assertFailsWith<TestError> { fixture.matcher.rank(interest, records) }
    }
}
