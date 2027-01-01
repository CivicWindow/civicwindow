package org.civicwindow.contracts

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Parses the made-up examples of `contracts/interest_profile_contract.md`, v0.1. */
class InterestProfileContractTest {
    /** Each example line holds the three fields, and there is one line for each kind. */
    @Test
    fun theExamplesFollowTheContract() {
        val stream = javaClass.getResourceAsStream("/interest_profile_examples.tsv")
        assertNotNull("interest_profile_examples.tsv is not on the test classpath", stream)
        val rows = stream!!.bufferedReader(Charsets.UTF_8).useLines { lines ->
            lines.filterNot { it.isEmpty() || it.startsWith("#") }
                .map { it.split('\t') }
                .toList()
        }
        rows.forEach { assertEquals("three fields: $it", 3, it.size) }

        val kinds = rows.map { it[1] }.sorted()
        assertEquals(listOf("address", "organization", "project", "radius", "topic"), kinds)

        val ids = rows.map { it[0] }
        assertEquals("no two ids are equal: $ids", ids.size, ids.toSet().size)
        ids.forEach { id ->
            assertTrue("id length: $id", id.codePointCount(0, id.length) in 1..2048)
            assertFalse("whitespace in id: $id", id.any(::isSpace))
        }

        rows.map { it[2] }.forEach { text ->
            assertTrue("text length: $text", text.codePointCount(0, text.length) in 1..2048)
            assertFalse("space at an end: $text", text.startsWith(' ') || text.endsWith(' '))
            assertFalse("two spaces together: $text", "  " in text)
            assertFalse("other whitespace: $text", text.any { it != ' ' && isSpace(it) })
        }
    }

    private fun isSpace(c: Char) = c.isWhitespace() || Character.isSpaceChar(c)
}
