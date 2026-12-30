package org.civicwindow.data.localstorage

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

private const val SHARED_CASES = "../../../contracts/src/test/resources/zip_lookup_cases.tsv"
private val ESCAPE = Regex("""\\u([0-9a-fA-F]{4})""")

class ZipLookupTest {
    private val cityA = ZipPlace("city-a", "City A", PlaceKind.CITY, "SA")
    private val stateS = ZipPlace("state-s", "State S", PlaceKind.STATE, "SA")

    @Test
    fun everySharedCaseGivesItsExpectedResult() {
        val lines = sharedLines()
        assertTrue("an unknown record type", lines.all { it[0] in setOf("J", "Z", "T") })
        val places = lines.filter { it[0] == "J" }.map { (_, key, name, kind, state) ->
            ZipPlace(key, name, PlaceKind.entries.single { it.text == kind }, state)
        }
        val zips = lines.filter { it[0] == "Z" }
            .groupBy({ it[1] }, { ZipShare(it[2], it[3].toDouble()) })
        val lookup = ZipLookup(places, zips)
        val cases = lines.filter { it[0] == "T" }
        println("shared cases: ${cases.size}")
        assertTrue(cases.isNotEmpty())
        for ((_, name, typed, expected) in cases) {
            assertEquals(name, expectedOf(expected), shown(lookup.match(unescape(typed))))
        }
    }

    @Test
    fun aMatchHoldsTheFieldsOfItsPlace() {
        val lookup = ZipLookup(
            listOf(stateS, cityA),
            mapOf("00001" to listOf(ZipShare("state-s", 1.0), ZipShare("city-a", 0.5)))
        )
        val expected = listOf(
            ZipMatch("city-a", "City A", PlaceKind.CITY, "SA", 0.5, partial = true),
            ZipMatch("state-s", "State S", PlaceKind.STATE, "SA", 1.0, partial = false)
        )
        assertEquals(ZipResult.Places(expected), lookup.match("00001"))
    }

    // Keys, shares and state codes are chosen so that an order by one of them, or as given, fails.
    private val twoStates = ZipLookup(
        listOf(
            ZipPlace("state-b", "State B", PlaceKind.STATE, "SB"),
            ZipPlace("state-z", "State A", PlaceKind.STATE, "SZ")
        ),
        mapOf(
            "00001" to listOf(ZipShare("state-b", 0.7), ZipShare("state-z", 0.2)),
            "00002" to listOf(ZipShare("state-b", 0.2), ZipShare("state-z", 0.7)),
            "00003" to listOf(ZipShare("state-b", 0.5), ZipShare("state-z", 0.5))
        )
    )

    @Test
    fun twoStatesComeByNameWhateverTheirShares() {
        assertEquals(listOf("state-z", "state-b"), keysOf(twoStates.match("00001")))
        assertEquals(listOf("state-z", "state-b"), keysOf(twoStates.match("00002")))
    }

    @Test
    fun twoStatesWithEqualSharesComeByName() {
        assertEquals(listOf("state-z", "state-b"), keysOf(twoStates.match("00003")))
    }

    @Test
    fun valuesThatDoNotHoldTogetherAreRefused() {
        val whole = listOf(ZipShare("city-a", 1.0))
        val good = mapOf("00001" to whole)
        fun shares(vararg items: ZipShare) = mapOf("00001" to items.toList())
        refused("no place") { ZipLookup(emptyList(), good) }
        refused("no ZIP code") { ZipLookup(listOf(cityA), emptyMap()) }
        refused("a key twice") { ZipLookup(listOf(cityA, cityA.copy(name = "Other")), good) }
        refused("a name twice") {
            ZipLookup(listOf(cityA, cityA.copy(key = "b", name = "CITY A")), good)
        }
        refused("an empty name") { cityA.copy(name = " ") }
        refused("an empty key") { cityA.copy(key = " ") }
        refused("an empty state") { cityA.copy(state = " ") }
        refused("four digits") { ZipLookup(listOf(cityA), mapOf("0001" to whole)) }
        refused("no item") { ZipLookup(listOf(cityA), shares()) }
        refused("an unknown place") { ZipLookup(listOf(cityA), shares(ZipShare("x", 1.0))) }
        refused("a place twice") {
            ZipLookup(listOf(cityA), shares(ZipShare("city-a", 0.4), ZipShare("city-a", 0.5)))
        }
        for (share in listOf(0.0, -0.1, 1.001, Double.NaN)) {
            refused("share $share") { ZipLookup(listOf(cityA), shares(ZipShare("city-a", share))) }
        }
    }

    @Test
    fun aLaterChangeOfTheValuesDoesNotReachTheLookup() {
        val shares = mutableListOf(ZipShare("city-a", 1.0))
        val lookup = ZipLookup(listOf(cityA), mapOf("00001" to shares))
        val before = lookup.match("00001")
        shares.clear()
        assertEquals(before, lookup.match("00001"))
    }

    private fun keysOf(result: ZipResult) = shown(result)?.map { it.first }

    private fun refused(what: String, build: () -> Any) {
        val error = assertThrows(what, IllegalArgumentException::class.java) { build() }
        assertEquals(what, "lookup_unavailable", error.message)
    }

    private fun sharedLines(): List<List<String>> = File(SHARED_CASES).readLines(Charsets.US_ASCII)
        .filter { it.isNotEmpty() && !it.startsWith("#") }
        .map { it.split('\t') }

    private fun unescape(text: String) =
        ESCAPE.replace(text) { it.groupValues[1].toInt(16).toChar().toString() }

    /** The comparable form of a result: null for a text that is not a ZIP code. */
    private fun shown(result: ZipResult): List<Triple<String, Double, Boolean>>? = when (result) {
        is ZipResult.Places -> result.matches.map { Triple(it.key, it.share, it.partial) }
        ZipResult.InputInvalid -> null
    }

    private fun expectedOf(text: String): List<Triple<String, Double, Boolean>>? = when (text) {
        "input_invalid" -> null

        "-" -> emptyList()

        else -> text.split(',').map { item ->
            val (key, share, partial) = item.split(':')
            Triple(key, share.toDouble(), partial == "true")
        }
    }
}
