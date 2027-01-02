package org.civicwindow.jurisdictions

import java.io.File
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import org.junit.Test

/**
 * The list of the supported places and the choice among them. No test uses a substitute.
 */
class PlaceChoiceTest {
    /** Checks that the list is the jurisdictions of the lookup file, in its order. */
    @Test
    fun `lists the jurisdictions of the lookup file in its order`() {
        assertEquals(lookupFilePlaces(), SUPPORTED_PLACES)
        assertEquals(11, SUPPORTED_PLACES.size)
        assertEquals(5, SUPPORTED_PLACES.count { it.kind == PlaceKind.CITY })
        assertEquals(6, SUPPORTED_PLACES.count { it.kind == PlaceKind.STATE })
    }

    /** Checks that two places are chosen, in the list's order, and that one is taken back. */
    @Test
    fun `chooses two places in the order of the list and takes one back`() {
        val two = PlaceChoice(SUPPORTED_PLACES).choose("texas").choose("austin-tx")

        assertEquals(listOf("austin-tx", "texas"), keys(two))
        assertEquals(listOf("texas"), keys(two.takeBack("austin-tx")))
    }

    /** Checks that the chosen places follow the order of the list, not that of their keys. */
    @Test
    fun `orders the chosen places as the list does, not by their keys`() {
        val reversed = PlaceChoice(SUPPORTED_PLACES.asReversed())

        val two = reversed.choose("austin-tx").choose("texas")

        assertEquals(listOf("texas", "austin-tx"), keys(two))
    }

    /** Checks that only a place on the list can be chosen. */
    @Test
    fun `chooses only a place that is on the list`() {
        val one = PlaceChoice(SUPPORTED_PLACES).choose("texas")

        assertEquals(one, one.choose("made-up-place"))
        assertEquals(one, one.takeBack("austin-tx"))
        assertFailsWith<IllegalArgumentException> {
            PlaceChoice(SUPPORTED_PLACES, setOf("made-up-place"))
        }
    }

    /** Checks that a denied permission leaves the list and the choice, and choosing goes on. */
    @Test
    fun `leaves the list and the choice after a denied permission, and choosing goes on`() {
        val before = PlaceChoice(SUPPORTED_PLACES).choose("texas")

        val after = before.afterLocationDenied()

        assertEquals(SUPPORTED_PLACES, after.places)
        assertEquals(before.chosen, after.chosen)
        assertEquals(listOf("austin-tx", "texas"), keys(after.choose("austin-tx")))
    }

    private fun keys(choice: PlaceChoice): List<String> = choice.chosen.map { it.key }

    /** Reads the jurisdictions of the lookup file with regular expressions, in the file's order. */
    private fun lookupFilePlaces(): List<Place> {
        val text = File("../../../connectors/registry/zip_lookup.json").readText()
        val list = Regex(""""jurisdictions"\s*:\s*\[([^\]]*)\]""").find(text)
        val entries = Regex("""\{[^{}]*\}""").findAll(requireNotNull(list).groupValues[1])
        return entries.map { placeOf(it.value) }.toList()
    }

    private fun placeOf(entry: String): Place {
        fun field(name: String): String =
            requireNotNull(Regex(""""$name"\s*:\s*"([^"]*)"""").find(entry)).groupValues[1]
        return Place(
            field("key"),
            field("name"),
            PlaceKind.valueOf(field("kind").uppercase()),
            field("state")
        )
    }
}
