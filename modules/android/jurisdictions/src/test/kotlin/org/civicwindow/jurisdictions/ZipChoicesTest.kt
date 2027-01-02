package org.civicwindow.jurisdictions

import kotlin.test.assertEquals
import kotlin.test.assertFalse
import org.junit.Test

/** What a ZIP code gives. The tests use [StandInZipMatcher], a substitute for Data's lookup. */
class ZipChoicesTest {
    private val matcher = StandInZipMatcher()

    /** Checks that a partial match keeps its mark, a full one has none, and the order stays. */
    @Test
    fun `keeps a partial match marked, a full one unmarked, and the order`() {
        val expected = ZipChoices.Places(
            listOf(
                ZipPlace(place("texas"), partial = false),
                ZipPlace(place("austin-tx"), partial = true)
            )
        )

        assertEquals(expected, choices(StandInZipMatcher.TWO_PLACES))
    }

    /** Checks that the mark and the order come from the matcher, not from the kind of place. */
    @Test
    fun `takes the mark and the order from the matcher, not from the kind of place`() {
        val expected = ZipChoices.Places(
            listOf(
                ZipPlace(place("texas"), partial = true),
                ZipPlace(place("austin-tx"), partial = false)
            )
        )

        assertEquals(expected, choices(StandInZipMatcher.PARTIAL_STATE_FIRST))
    }

    /** Checks that a ZIP code without a supported place has a result that names none. */
    @Test
    fun `gives a ZIP code without a supported place a result that names none`() {
        assertEquals(ZipChoices.NoSupportedPlace, choices(StandInZipMatcher.NO_PLACE))
    }

    /** Checks that a text that is no ZIP code has a result of its own. */
    @Test
    fun `gives a text that is no ZIP code a result of its own`() {
        assertEquals(ZipChoices.NotAZipCode, choices(StandInZipMatcher.NOT_A_CODE))
    }

    /** Checks that an unusable lookup is a fourth result and that the manual list still works. */
    @Test
    fun `makes an unusable lookup a fourth result and leaves the manual list working`() {
        assertEquals(ZipChoices.LookupUnusable, choices(StandInZipMatcher.UNUSABLE))
        assertEquals(listOf(place("texas")), PlaceChoice(SUPPORTED_PLACES).choose("texas").chosen)
    }

    /** Checks that a candidate off the list is not dropped, also next to one that is on it. */
    @Test
    fun `does not drop a candidate off the list, also next to one that is on it`() {
        assertEquals(ZipChoices.LookupUnusable, choices(StandInZipMatcher.UNKNOWN_PLACE))
    }

    /** Checks that none of the four results holds the typed text. */
    @Test
    fun `keeps the typed text out of all four results`() {
        val texts = listOf(
            StandInZipMatcher.TWO_PLACES,
            StandInZipMatcher.NO_PLACE,
            StandInZipMatcher.NOT_A_CODE,
            StandInZipMatcher.UNUSABLE
        )

        assertEquals(4, texts.map { choices(it) }.toSet().size)
        for (text in texts) {
            assertFalse(choices(text).toString().contains(text))
        }
    }

    private fun choices(typed: String): ZipChoices = zipChoices(typed, SUPPORTED_PLACES, matcher)

    private fun place(key: String): Place = SUPPORTED_PLACES.first { it.key == key }
}
