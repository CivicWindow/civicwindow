package org.civicwindow.ai.matcher

import kotlin.test.assertEquals
import org.junit.Test

/** The string form of an interest must not carry the words that the user entered. */
class InterestInputTest {
    @Test
    fun `the string of an interest holds its id and not its text`() {
        val interest = InterestInput("interest-example-1", "private words")

        assertEquals("InterestInput(interestId=interest-example-1)", interest.toString())
    }
}
