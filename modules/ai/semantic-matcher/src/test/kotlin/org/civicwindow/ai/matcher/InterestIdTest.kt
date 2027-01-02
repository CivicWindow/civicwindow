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
    fun aBadInterestIdThrowsAndNoModelIsUsed() {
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
    fun theInterestIdIsCheckedFirst() {
        val fixture = MatcherFixture(folder.root)

        assertFailsWith<IllegalArgumentException> {
            fixture.matcher.rank(InterestInput("bad id", " "), listOf(RecordRef("")))
        }
    }

    @Test
    fun theMessageHoldsNeitherTheIdNorTheText() {
        val fixture = MatcherFixture(folder.root)

        val error =
            assertFailsWith<IllegalArgumentException> {
                fixture.matcher.rank(InterestInput("bad id", "private words"), listOf(record))
            }

        assertEquals("The interest id is not valid.", error.message)
    }

    @Test
    fun theLongestInterestIdIsInTheResult() {
        val fixture = MatcherFixture(folder.root)
        fixture.store(record, 0.8)
        val id = "a".repeat(2048)

        val result = fixture.matcher.rank(InterestInput(id, "text"), listOf(record))

        assertEquals(ResultStatus.OK, result.status)
        assertEquals(id, result.interestId)
    }

    @Test
    fun aBadRecordIdStillGivesAResult() {
        val fixture = MatcherFixture(folder.root)
        val interest = InterestInput("interest-example-1", "text")

        val result = fixture.matcher.rank(interest, listOf(RecordRef("")))

        assertEquals(ResultStatus.INPUT_INVALID, result.status)
    }
}
