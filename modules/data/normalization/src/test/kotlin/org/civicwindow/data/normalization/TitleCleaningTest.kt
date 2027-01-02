package org.civicwindow.data.normalization

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// The shared title rule (L373): AI's numbered cases, the fallback cases and the listed set. Every
// title is made up, and every unusual character is written as an escape.

/** The 29 listed code points, written out here and not read from the code under test. */
private val SPACES: Set<Int> = (
    (0x09..0x0D) + (0x1C..0x20) + listOf(0x85, 0xA0, 0x1680) + (0x2000..0x200A) +
        listOf(0x2028, 0x2029, 0x202F, 0x205F, 0x3000)
    ).toSet()

/** AI's cases 1 to 11: the input and the cleaned title. */
private val CLEANED = listOf(
    "Budget hearing" to "Budget hearing",
    "  Budget hearing " to "Budget hearing",
    "Budget\u0020\u0020\u0020hearing" to "Budget hearing",
    "Budget\u000D\u000Ahearing" to "Budget hearing",
    "Budget\u0085hearing" to "Budget hearing",
    "Budget\u2028\u2029hearing" to "Budget hearing",
    "\u001FBudget\u00A0hearing\u3000" to "Budget hearing",
    "Budget\u0009\u0020\u000B\u000Chearing" to "Budget hearing",
    "Budget\u200Bhearing" to "Budget\u200Bhearing",
    "BUDGET - Hearing, No. 2" to "BUDGET - Hearing, No. 2",
    "Park \uD83C\uDF33 plan" to "Park \uD83C\uDF33 plan"
)

/** Every code point from U+0000 to U+FFFF but the surrogates. */
private fun codePoints(): List<Int> = (0..0xFFFF).filter { it !in 0xD800..0xDFFF }

private fun between(codePoint: Int): String = "A" + codePoint.toChar() + "B"

class TitleCleaningTest {
    @Test
    fun theNumberedCasesGiveTheirResults() {
        for ((input, expected) in CLEANED) assertEquals(expected, cleanTitle(input))
    }

    /** Cases 12 to 14, and a low surrogate on its own. */
    @Test
    fun anEmptyOrHalfPairTitleIsMissing() {
        val missing = listOf(
            "\u0020\u0085\u00A0",
            "",
            "Budget \uD83C hearing",
            "Budget \uDF33 hearing"
        )
        for (input in missing) assertNull(cleanTitle(input))
    }

    /** Cases 19 and 20. */
    @Test
    fun eachListedCodePointBecomesOneSpaceAndCleaningTwiceChangesNothing() {
        assertEquals(29, SPACES.size)
        for (codePoint in SPACES) assertEquals("A B", cleanTitle(between(codePoint)))
        for (result in CLEANED.map { it.second } + "A B") assertEquals(result, cleanTitle(result))
    }

    /** Fallback cases F-15 to F-18 and F-21. */
    @Test
    fun theFirstCandidateThatIsNotMissingWins() {
        assertEquals("Road repair", cleanTitle(null, "Road\u000Arepair"))
        assertEquals("Road repair", cleanTitle("\u0085", "Road repair"))
        assertEquals("Zoning", cleanTitle(" Zoning ", "Road repair"))
        assertNull(cleanTitle("\u000A", " "))
        assertEquals("Road repair", cleanTitle("Budget \uD83C hearing", "Road repair"))
    }

    /** No second title check is needed: every result passes the normalizer's title pattern. */
    @Test
    fun everyResultPassesTheTitlePattern() {
        val pattern = Regex("""\S.*""")
        val results = CLEANED.map { it.second } + listOf("A B", "Road repair", "Zoning")
        for (result in results) assertTrue(pattern.matches(result))
    }

    /** By result: exactly the 29 are turned into a space, and no other code point. */
    @Test
    fun exactlyTheListedCodePointsAreCleaned() {
        val turned = codePoints().filter { cleanTitle(between(it)) == "A B" }.toSet()
        assertEquals(SPACES, turned)
    }

    /** What Java's `\s` accepts, in both forms, and what its `.` refuses are all listed. */
    @Test
    fun theListedSetCoversJavasSpacesAndLineBreaks() {
        val ascii = Regex("""\s""")
        val unicode = Regex("""(?U)\s""")
        val any = Regex(".")
        val refused = codePoints().filter {
            val c = it.toChar().toString()
            ascii.matches(c) || unicode.matches(c) || !any.matches(c) || it in 0x1C..0x1F
        }
        assertTrue(SPACES.containsAll(refused))
    }
}
