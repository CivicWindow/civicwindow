package org.civicwindow.contracts.ml

import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue
import org.junit.Test

/**
 * The rules for an interest id, a label id and a taxonomy version. Special characters are built
 * from their codes, so that none is in this file.
 */
class MlResultIdsTest {
    private val rules: Map<String, (String) -> Boolean> =
        mapOf(
            "interest id" to ::isValidInterestId,
            "label id" to ::isValidLabelId,
            "taxonomy version" to ::isValidTaxonomyVersion
        )

    private val highSurrogate = Char(0xD83D)
    private val lowSurrogate = Char(0xDE00)

    /** One character above U+FFFF: two UTF-16 units, one code point. */
    private val smile = String(charArrayOf(highSurrogate, lowSurrogate))

    private val noBreakSpace = Char(0x00A0)
    private val nextLine = Char(0x0085)
    private val byteOrderMark = Char(0xFEFF)
    private val lineSeparator = Char(0x2028)
    private val paragraphSeparator = Char(0x2029)

    private fun assertAllAccept(case: String, text: String) {
        rules.forEach { (name, rule) -> assertTrue(rule(text), "$name: $case") }
    }

    private fun assertAllRefuse(case: String, text: String) {
        rules.forEach { (name, rule) -> assertFalse(rule(text), "$name: $case") }
    }

    private fun assertEach(text: String, interest: Boolean, label: Boolean, taxonomy: Boolean) {
        assertEquals(interest, isValidInterestId(text), "interest id")
        assertEquals(label, isValidLabelId(text), "label id")
        assertEquals(taxonomy, isValidTaxonomyVersion(text), "taxonomy version")
    }

    /** The limit counts code points, not UTF-16 units. */
    @Test
    fun textAtTheLimitIsAccepted() {
        assertAllAccept("2048 letters", "a".repeat(2048))
        assertAllAccept("2048 pairs", smile.repeat(2048))
    }

    /** All three rules refuse 2049 code points, whether letters or surrogate pairs. */
    @Test
    fun textOverTheLimitIsRefused() {
        assertAllRefuse("2049 letters", "a".repeat(2049))
        assertAllRefuse("2049 pairs", smile.repeat(2049))
    }

    /** No interest id, label id or taxonomy version may be empty. */
    @Test
    fun emptyTextIsRefused() {
        assertAllRefuse("empty", "")
    }

    /** Half of a surrogate pair is no character, so all three rules refuse it. */
    @Test
    fun anUnpairedSurrogateIsRefused() {
        assertAllRefuse("high alone", highSurrogate.toString())
        assertAllRefuse("low before a letter", "${lowSurrogate}a")
    }

    /** No value starts with whitespace, also U+0085 and U+FEFF, which isWhitespace() misses. */
    @Test
    fun whitespaceFirstIsRefused() {
        assertAllRefuse("space", " a")
        assertAllRefuse("no-break space", "${noBreakSpace}a")
        assertAllRefuse("next line", "${nextLine}a")
        assertAllRefuse("byte order mark", "${byteOrderMark}a")
    }

    /** A rule that uses `$` in a pattern can miss the one at the end. */
    @Test
    fun aLineFeedIsRefused() {
        assertAllRefuse("in the middle", "a\nb")
        assertAllRefuse("at the end", "a\n")
    }

    /** Each of these breaks a line, as a line feed does, so all three rules refuse it. */
    @Test
    fun anyOtherLineBreakIsRefused() {
        assertAllRefuse("carriage return", "a\rb")
        assertAllRefuse("next line", "a${nextLine}b")
        assertAllRefuse("line separator", "a${lineSeparator}b")
        assertAllRefuse("paragraph separator", "a${paragraphSeparator}b")
    }

    /** The ids and the version used in the committed examples pass their rules. */
    @Test
    fun theValuesOfTheExamplesAreAccepted() {
        assertTrue(isValidInterestId("interest-example-1"))
        assertTrue(isValidLabelId("topic_a"))
        assertTrue(isValidTaxonomyVersion("pending-L111"))
    }

    /** The limit in code is the number that the schemas give as the most. */
    @Test
    fun theLimitIsTheSchemas() {
        assertEquals(2048, RESULT_TEXT_MAX_CODE_POINTS)
    }

    /** A taxonomy version may hold a space between words, and neither kind of id may. */
    @Test
    fun aSpaceInTheMiddleIsForATaxonomyVersionOnly() {
        assertEach("a b", interest = false, label = false, taxonomy = true)
    }

    /** A taxonomy version may end with a space, and neither kind of id may. */
    @Test
    fun aSpaceAtTheEndIsForATaxonomyVersionOnly() {
        assertEach("a ", interest = false, label = false, taxonomy = true)
    }

    /** A label id may not hold the bar that an interest id and a taxonomy version may. */
    @Test
    fun aVerticalBarIsRefusedInALabelIdOnly() {
        assertEach("a|b", interest = true, label = false, taxonomy = true)
    }

    /** A no-break space counts as a space: only a taxonomy version may hold it. */
    @Test
    fun aNoBreakSpaceInTheMiddleIsForATaxonomyVersionOnly() {
        assertEach("a${noBreakSpace}b", interest = false, label = false, taxonomy = true)
    }
}
