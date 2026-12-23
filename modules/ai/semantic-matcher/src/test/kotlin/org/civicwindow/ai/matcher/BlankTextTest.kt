package org.civicwindow.ai.matcher

import kotlin.test.assertEquals
import kotlin.test.assertNull
import org.civicwindow.contracts.ml.ResultStatus
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** Blank words are never embedded. SUBSTITUTE model, tokenizer, assets reader and index. */
class BlankTextTest {
    @get:Rule
    val folder = TemporaryFolder()

    /** The interest id is valid and the record has a vector, so only the text is wrong. */
    @Test
    fun `a blank interest text gives input_invalid and uses no model`() {
        val fixture = MatcherFixture(folder.root)
        val record = exampleRecord("2001")
        fixture.store(record, 0.5)

        for (blank in listOf("", " ", "\t\n")) {
            val interest = InterestInput("interest-example-1", blank)

            val result = fixture.matcher.rank(interest, listOf(record))

            assertEquals(ResultStatus.INPUT_INVALID, result.status)
            assertEquals("interest-example-1", result.interestId)
            assertNull(result.model)
            assertNull(result.matches)
            assertNull(result.unrankedCount)
        }
        assertEquals(0, fixture.runtime.withModelCalls)
    }

    /** Every record id is valid, so only the words of the skipped records are wrong. */
    @Test
    fun `index skips a record with blank words and stores the others`() {
        var runs = 0
        val fixture = MatcherFixture(folder.root, beforeRun = { runs++ })
        val texts =
            listOf(
                RecordText(exampleRecord("2001"), "record words"),
                RecordText(exampleRecord("2002"), ""),
                RecordText(exampleRecord("2003"), " \t\n"),
                RecordText(exampleRecord("2004"), "record words"),
            )

        val status = fixture.matcher.index(texts)

        assertEquals(ResultStatus.INPUT_INVALID, status)
        assertEquals(2, runs)
        val ids = fixture.index.stored.map { it.record.id }
        assertEquals(listOf("record-2001", "record-2004"), ids)
    }
}
