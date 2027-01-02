package org.civicwindow.data.statelegislative

import org.civicwindow.data.normalization.cleanTitle
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// Pins which characters the mapper's patterns refuse, so a change to a pattern can be shown to
// keep the set. A single inner space is the one space an identifier may hold. Uses JUnit and the
// standard library only.

private val ENTRY = OpenStatesEntry("Synthetic State", "Synthetic State", "synthetic-session", 5)
private const val AT = "2026-12-01T10:00:00Z"
private const val ID = "ocd-bill/synthetic-0001"

/** Python's `\s` on str, written out by hand; it is not read from the code under test. */
private val SPACES: Set<Int> = (
    (0x09..0x0D) + (0x1C..0x20) + listOf(0x85, 0xA0, 0x1680) + (0x2000..0x200A) +
        listOf(0x2028, 0x2029, 0x202F, 0x205F, 0x3000)
    ).toSet()

private fun text(codePoint: Int): String = String(Character.toChars(codePoint))

/** Every code point but the surrogates. */
private fun codePoints(): Sequence<Int> =
    (0..0x10FFFF).asSequence().filter { it !in 0xD800..0xDFFF }

/** The failure class of mapping one bill, or null when it maps. */
private fun failure(
    id: String = ID,
    identifier: String = "AB1",
    title: String = "t",
    retrievedAt: String = AT
): String? = try {
    OpenStatesMapper.map(ENTRY, RawBill(id, identifier, title), retrievedAt)
    null
} catch (error: OpenStatesException) {
    error.failureClass
}

class OpenStatesMapperPatternTest {
    /** U+0020 maps between two other characters; the rest of the space set is refused. */
    @Test
    fun identifierRefusesTheSpaceSetExceptOneInnerSpace() {
        val refused = codePoints()
            .map { it to failure(identifier = "AB" + text(it) + "1") }
            .filter { it.second != null }
            .toMap()
        assertEquals((SPACES - 0x20).associateWith { FailureClass.IDENTIFIER_WHITESPACE }, refused)
    }

    @Test
    fun identifierKeepsSingleInnerSpacesAsGiven() {
        for (identifier in listOf("AB 1", "A B C", "HB 12 A", "7.a", "AB")) {
            assertNull(failure(identifier = identifier))
            val record = OpenStatesMapper.map(ENTRY, RawBill(ID, identifier, "t"), AT)
            assertEquals(identifier, record.itemIdentifier)
        }
    }

    @Test
    fun identifierRefusesTwoSpacesAndSpacesAtEitherEnd() {
        val refused = listOf("AB  1", " AB1", "AB1 ", "AB 1 ", " ", "AB\t1", "AB 1\n")
        for (identifier in refused) {
            assertEquals(FailureClass.IDENTIFIER_WHITESPACE, failure(identifier = identifier))
        }
    }

    @Test
    fun textLineStartRefusesExactlyTheSpaceSet() {
        val refused = codePoints()
            .filterNot { OpenStatesMapper.textLine.matches(text(it) + "x") }
            .toSet()
        assertEquals(SPACES, refused)
    }

    @Test
    fun textLineRestRefusesNewlineOnly() {
        val refused = codePoints()
            .filterNot { OpenStatesMapper.textLine.matches("x" + text(it)) }
            .toList()
        assertEquals(listOf(0x0A), refused)
    }

    @Test
    fun emptyOrTrailingNewlineIdentifierStopsAndATitleIsCleaned() {
        assertEquals(FailureClass.IDENTIFIER_WHITESPACE, failure(identifier = ""))
        assertEquals(FailureClass.IDENTIFIER_WHITESPACE, failure(identifier = "AB1\n"))
        assertEquals("t", OpenStatesMapper.map(ENTRY, RawBill(ID, "AB1", "t\n"), AT).title)
    }

    /** L373: every result of the shared rule passes `textLine`, so no second check is needed. */
    @Test
    fun cleanedTitlesPassTextLine() {
        val results = listOf(
            "Budget hearing",
            "Budget" + text(0x200B) + "hearing",
            "BUDGET - Hearing, No. 2",
            "Park " + text(0x1F333) + " plan",
            "A B",
            "Road repair",
            "Zoning"
        )
        for (title in results) {
            assertEquals(title, cleanTitle(title))
            assertTrue(OpenStatesMapper.textLine.matches(title))
        }
    }

    /** L373: on its own, a code point leaves no title exactly when it is in the space set. */
    @Test
    fun cleanTitleLeavesNothingOfExactlyTheSpaceSet() {
        val missing = codePoints().filter { cleanTitle(text(it)) == null }.toSet()
        assertEquals(SPACES, missing)
    }

    @Test
    fun theIdNeedsThePrefixAndSomethingAfterIt() {
        assertNull(failure(id = "ocd-bill/x"))
        for (id in listOf("ocd-bill/", "OCD-BILL/x", "xocd-bill/x", "ocd-bill:x")) {
            assertEquals(FailureClass.UNEXPECTED_SHAPE, failure(id = id))
        }
        // The id keeps the strict pattern: even one space in it is reported as whitespace,
        // before the shape is looked at.
        assertEquals(FailureClass.IDENTIFIER_WHITESPACE, failure(id = "ocd-bill/a b"))
        assertEquals(FailureClass.IDENTIFIER_WHITESPACE, failure(id = "ocd-bill/ "))
    }

    @Test
    fun retrievedAtIsWholeSecondsInUtcWithAsciiDigits() {
        assertNull(failure(retrievedAt = AT))
        val refused = listOf(
            "2026-12-01T10:00:00.5Z",
            "2026-12-01T10:00:00+00:00",
            "2026-12-01 10:00:00Z",
            AT + "\n",
            // An Arabic-Indic digit two in place of the first ASCII digit.
            0x662.toChar() + AT.substring(1)
        )
        for (value in refused) assertEquals(FailureClass.BAD_ENTRY, failure(retrievedAt = value))
    }

    @Test
    fun nonAsciiNamesMapUnchanged() {
        val names = listOf(
            "Qu" + 0xE9.toChar() + "bec",
            "Do" + 0xF1.toChar() + "a Ana",
            "Hawai" + 0x2BB.toChar() + "i",
            "" + 0x65E5.toChar() + 0x672C.toChar(),
            "Act " + text(0x1F600)
        )
        for (name in names) {
            val entry = ENTRY.copy(stateName = name, jurisdiction = name)
            val record = OpenStatesMapper.map(entry, RawBill(ID, "AB1", name), AT)
            assertEquals(name, record.title)
            assertEquals(name, record.municipality)
        }
        // With no space in it, a non-ASCII text passes as an identifier and in an id.
        val identifier = "PL" + 0xD1.toChar() + "1"
        assertNull(failure(identifier = identifier, id = "ocd-bill/" + identifier))
    }
}
