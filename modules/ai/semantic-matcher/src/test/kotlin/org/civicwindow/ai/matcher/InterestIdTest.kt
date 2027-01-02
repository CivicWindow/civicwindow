package org.civicwindow.ai.matcher

import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import org.civicwindow.contracts.ml.RecordRef
import org.civicwindow.contracts.ml.ResultStatus
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/**
 * An interest id that no result can carry is refused before any other work.
 * SUBSTITUTE model, tokenizer, assets reader and index.
 */
class InterestIdTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val record = exampleRecord("2001")

    @Test
    fun `a bad interest id throws and no model is used`() {
        val fixture = MatcherFixture(folder.root)
        val unpairedSurrogate = Char(0xD83D).toString()

        listOf("", "bad id", "a".repeat(2049), unpairedSurrogate).forEach { id ->
            assertFailsWith<IllegalArgumentException> {
                fixture.matcher.rank(InterestInput(id, "text"), listOf(record))
            }
        }

        assertEquals(0, fixture.runtime.withModelCalls)
    }

    /** A blank text or a bad record id alone would give a result. */
    @Test
    fun `checks the interest id before the text and the record ids`() {
        val fixture = MatcherFixture(folder.root)

        assertFailsWith<IllegalArgumentException> {
            fixture.matcher.rank(InterestInput("bad id", " "), listOf(RecordRef("")))
        }
    }

    @Test
    fun `the message for a bad interest id holds neither the id nor the text`() {
        val fixture = MatcherFixture(folder.root)

        val error =
            assertFailsWith<IllegalArgumentException> {
                fixture.matcher.rank(InterestInput("bad id", "private words"), listOf(record))
            }

        assertEquals("The interest id is not valid.", error.message)
    }

    @Test
    fun `the longest interest id is accepted and is in the result`() {
        val fixture = MatcherFixture(folder.root)
        fixture.store(record, 0.8)
        val id = "a".repeat(2048)

        val result = fixture.matcher.rank(InterestInput(id, "text"), listOf(record))

        assertEquals(ResultStatus.OK, result.status)
        assertEquals(id, result.interestId)
    }

    @Test
    fun `a bad record id gives a result of input invalid, not an exception`() {
        val fixture = MatcherFixture(folder.root)
        val interest = InterestInput("interest-example-1", "text")

        val result = fixture.matcher.rank(interest, listOf(RecordRef("")))

        assertEquals(ResultStatus.INPUT_INVALID, result.status)
    }
}
