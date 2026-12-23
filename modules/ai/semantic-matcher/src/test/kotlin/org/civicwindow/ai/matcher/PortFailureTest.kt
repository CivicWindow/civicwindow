package org.civicwindow.ai.matcher

import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNull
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
            override fun vectors(
                pair: ModelPair,
                records: List<RecordRef>,
            ): List<StoredVector> = throw IllegalStateException("private words")

            override fun put(vectors: List<StoredVector>): Unit =
                throw UnsupportedOperationException("private words")

            override fun deleteForRecord(record: RecordRef) = Unit

            override fun deleteAll() = Unit
        }

    @Test
    fun aThrowingTokenizerIsAnInferenceFailure() {
        val tokenizer = TextTokenizer { text -> throw IllegalArgumentException(text) }
        val fixture = MatcherFixture(folder.root, tokenizer = tokenizer)

        val result = fixture.matcher.rank(interest, records)
        val indexed = fixture.matcher.index(texts)

        assertEquals(ResultStatus.INFERENCE_FAILED, result.status)
        assertNull(result.matches)
        assertEquals(ResultStatus.INFERENCE_FAILED, indexed)
        assertEquals(
            List(2) { PortFailure(Port.TOKENIZER, "IllegalArgumentException") },
            fixture.failures,
        )
    }

    @Test
    fun aThrowingAssetsReaderIsALoadFailure() {
        val reader = MatcherAssetsReader { error("private words") }
        val fixture = MatcherFixture(folder.root, reader = reader)

        val result = fixture.matcher.rank(interest, records)
        val indexed = fixture.matcher.index(texts)

        assertEquals(ResultStatus.MODEL_LOAD_FAILED, result.status)
        assertNull(result.model)
        assertEquals(ResultStatus.MODEL_LOAD_FAILED, indexed)
        assertEquals(
            List(2) { PortFailure(Port.ASSETS_READER, "IllegalStateException") },
            fixture.failures,
        )
    }

    @Test
    fun aThrowingVectorIndexIsAnIndexFailureForReadingAndWriting() {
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
                PortFailure(Port.VECTOR_INDEX, "UnsupportedOperationException"),
            ),
            fixture.failures,
        )
    }

    @Test
    fun aJvmErrorIsNotTurnedIntoAResult() {
        val tokenizer = TextTokenizer { throw TestError() }
        val fixture = MatcherFixture(folder.root, tokenizer = tokenizer)

        assertFailsWith<TestError> { fixture.matcher.rank(interest, records) }
    }
}
