package org.civicwindow.evidence

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

// The comparison of shown evidence with the stored record. Every text and link is made up.

private const val LINK = "https://example.org/matters/17"
private const val TEXT = "The council will hear the sample library plan on Tuesday."

// U+1F4D6, one code point of two UTF-16 units.
private const val BOOK = "\uD83D\uDCD6"

class EvidenceTest {
    private val mismatched = EvidenceResult.Faults(setOf(EvidenceFault.MISMATCHED_EXCERPT))
    private val broken = EvidenceResult.Faults(setOf(EvidenceFault.BROKEN_LINK))

    private fun compare(
        excerpt: String,
        link: String? = LINK,
        text: String? = TEXT,
        storedLink: String? = LINK
    ): EvidenceResult =
        compareEvidence(ShownEvidence(excerpt, link), StoredEvidence(text, storedLink))

    @Test
    fun `gives a match for an excerpt of the stored text and the stored link`() {
        assertEquals(EvidenceResult.Match, compare("sample library plan"))
        assertEquals(EvidenceResult.Match, compare(TEXT))
        assertTrue(compare("sample library plan").accepted)
    }

    @Test
    fun `reports a mismatched excerpt for one changed character or its case`() {
        assertEquals(mismatched, compare("sample libraty plan"))
        assertEquals(mismatched, compare("Sample library plan"))
        assertFalse(compare("Sample library plan").accepted)
    }

    @Test
    fun `reports a mismatched excerpt for another spacing or composition`() {
        assertEquals(mismatched, compare("library  plan"))
        assertEquals(mismatched, compare(" The council"))
        assertEquals(mismatched, compare("Tuesday. "))
        assertEquals(mismatched, compare("One line, another", text = "One line,\nanother"))
        assertEquals(mismatched, compare("One line, another", text = "One line,\u00A0another"))
        assertEquals(mismatched, compare("library\u00A0plan"))
        assertEquals(mismatched, compare("Cafe\u0301", text = "Sample Caf\u00E9"))
    }

    @Test
    fun `reports a mismatched excerpt for a record without text`() {
        assertEquals(mismatched, compare("sample library plan", text = null))
    }

    @Test
    fun `reports a mismatched excerpt for an empty or blank one that the text holds`() {
        val text = "One line,\nanother line and a\u00A0third."

        for (excerpt in listOf("", " ", "\n", "\u00A0")) {
            assertTrue(excerpt in text)
            assertEquals(mismatched, compare(excerpt, text = text))
        }
    }

    @Test
    fun `reports a mismatched excerpt that cuts a two-unit character`() {
        val text = "Read $BOOK today"

        assertEquals(EvidenceResult.Match, compare("Read $BOOK", text = text))
        assertEquals(EvidenceResult.Match, compare("$BOOK today", text = text))
        for (excerpt in listOf(text.substring(0, 6), text.substring(6))) {
            assertTrue(excerpt in text)
            assertEquals(mismatched, compare(excerpt, text = text))
        }
    }

    @Test
    fun `reports a broken link for a link that differs from the stored one`() {
        val excerpt = "sample library plan"

        assertEquals(broken, compare(excerpt, link = "$LINK/"))
        assertEquals(broken, compare(excerpt, storedLink = "$LINK/"))
        assertEquals(broken, compare(excerpt, link = "https://example.org/Matters/17"))
        assertFalse(compare(excerpt, link = "$LINK/").accepted)
    }

    @Test
    fun `reports a broken link for equal links that are not HTTPS links`() {
        val links = listOf(
            "http://example.org/matters/17",
            "HTTPS://example.org/matters/17",
            "see:https://example.org/matters/17",
            "https://",
            "https://example.org/matters 17",
            "https://example.org/matters\n17",
            "https://example.org/matters\u00A017"
        )

        for (link in links) {
            val result = compare("sample library plan", link = link, storedLink = link)
            assertEquals(link, broken, result)
        }
    }

    @Test
    fun `accepts a link of one character after the scheme`() {
        val link = "https://a"
        val result = compare("sample library plan", link = link, storedLink = link)

        assertEquals(EvidenceResult.Match, result)
    }

    @Test
    fun `finds no fault of the link when the record has none and none is shown`() {
        val result = compare("sample library plan", link = null, storedLink = null)

        assertEquals(EvidenceResult.Match, result)
        assertTrue(result.accepted)
    }

    @Test
    fun `reports a broken link for a shown link when the record has none`() {
        assertEquals(broken, compare("sample library plan", storedLink = null))
        assertEquals(broken, compare("sample library plan", link = "", storedLink = null))
    }

    @Test
    fun `reports a broken link when the link of the record is not shown`() {
        assertEquals(broken, compare("sample library plan", link = null))
        assertEquals(broken, compare("sample library plan", link = null, storedLink = ""))
    }

    @Test
    fun `reports only the excerpt when there is no link on either side`() {
        val other = compare("another text", link = null, storedLink = null)
        val noText = compare("sample library plan", link = null, text = null, storedLink = null)

        assertEquals(mismatched, other)
        assertEquals(mismatched, noText)
    }

    @Test
    fun `reports both faults together and does not accept`() {
        val result = compare("another text", link = "$LINK/")

        assertEquals(EvidenceResult.Faults(EvidenceFault.entries.toSet()), result)
        assertFalse(result.accepted)
    }

    @Test
    fun `refuses a faults result without a fault`() {
        assertThrows(IllegalArgumentException::class.java) {
            EvidenceResult.Faults(emptySet())
        }
    }
}
