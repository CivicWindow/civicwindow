// Enforcement: `testDebugUnitTest` runs these tests (ADR-0009), and ktlint checks the file in
// `ktlintCheck`.
package org.civicwindow.discovery

import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertIs
import kotlin.test.assertNull
import org.junit.Test

private const val INTEREST_ID = "interest-example-1"
private const val INTEREST_TEXT = "Changes to bus routes and timetables"
private const val TEXT_01 = "SYNTHETIC text of item 01, written for this test."
private const val TEXT_15 =
    "SYNTHETIC text of item 15, written for this test.\n\n" +
        "SYNTHETIC second paragraph of item 15, written for this test."

class DiscoveryListTest {
    private val records = FixtureReader.records()
    private val classifier = FixtureReader.classifierResults()
    private val matcher = FixtureReader.matcherResult()
    private val interest = FixtureReader.interest()

    @Test
    fun `the fixtures give 20 items in rank order, fixture-20 first`() {
        val items = items()

        assertEquals(20, items.size)
        assertEquals((20 downTo 1).map(::fixture), items.map { it.recordId })
        assertEquals((1..20).toList(), items.map { it.reason.rank })
    }

    @Test
    fun `each item holds the source state it was given, and fixture-11 none`() {
        val other =
            mapOf(
                8 to SourceState.FAILED,
                9 to SourceState.EMPTY_SUCCESS,
                10 to SourceState.MISSING_MODEL,
                11 to null
            )

        for (number in 1..20) {
            val expected = if (number in other) other[number] else SourceState.SUCCESS
            assertEquals(expected, item(number).sourceState, fixture(number))
        }
    }

    @Test
    fun `dates stay as the record holds them`() {
        assertEquals("2027-01-05", item(1).meetingDate)
        assertEquals("2027-01-01T00:00:01Z", item(1).retrievedAt)
        assertNull(item(2).meetingDate)
        assertEquals("2027-01-01T00:00:02Z", item(2).retrievedAt)
        assertEquals("2026-02-31", item(12).meetingDate)
    }

    @Test
    fun `each item takes its topic from its classifier result`() {
        assertEquals(Topic.Labels(listOf(sure("housing"))), item(1).topic)
        assertEquals(Topic.Labels(listOf(unsure("utilities"))), item(4).topic)
        val both = listOf(sure("transportation"), unsure("zoning"))
        assertEquals(Topic.Labels(both), item(5).topic)
        assertEquals(Topic.Labels(emptyList()), item(6).topic)
        assertEquals(Topic.Unavailable(ModelStatus.MODEL_MISSING), item(7).topic)
        assertEquals(Topic.Labels(listOf(sure("zoning"))), item(8).topic)
        assertEquals(Topic.Labels(listOf(sure("transportation"))), item(19).topic)
        assertEquals(Topic.Labels(listOf(sure("schools"))), item(20).topic)
        for (number in listOf(2, 17, 18)) {
            assertEquals(Topic.NoResult, item(number).topic, fixture(number))
        }
    }

    @Test
    fun `the excerpt text is the record's whole text, and absent without one`() {
        assertEquals(TEXT_01, item(1).excerptText)
        assertEquals(TEXT_15, item(15).excerptText)
        for (number in listOf(2, 3, 16, 18, 19)) {
            assertNull(item(number).excerptText, fixture(number))
        }
    }

    @Test
    fun `the record's other values are carried over, and absent ones stay absent`() {
        val full = item(1)
        assertEquals("Sample City 01", full.municipality)
        assertEquals("city", full.jurisdictionKind)
        assertEquals("Sample Planning Board", full.bodyName)
        assertEquals("7.01", full.itemIdentifier)
        assertEquals("Sample item 01", full.title)
        for ((number, identifier) in listOf(3 to "EX 0003", 19 to "EX 0019")) {
            val item = item(number)
            assertEquals("Sample State", item.municipality)
            assertEquals("state", item.jurisdictionKind)
            assertEquals(identifier, item.itemIdentifier)
            assertEquals("Sample item " + fixture(number).takeLast(2), item.title)
            assertNull(item.bodyName)
            assertNull(item.meetingDate)
        }
        for (number in listOf(2, 18)) {
            val item = item(number)
            assertEquals("Sample City " + fixture(number).takeLast(2), item.municipality)
            assertNull(item.jurisdictionKind)
            assertNull(item.bodyName)
            assertNull(item.itemIdentifier)
            assertNull(item.title)
            assertNull(item.meetingDate)
        }
    }

    @Test
    fun `each item says why it matched`() {
        for (number in 1..20) {
            val reason = item(number).reason
            assertEquals(INTEREST_ID, reason.interestId)
            assertEquals(INTEREST_TEXT, reason.interestText)
            assertEquals((37 + 3 * number) / 100.0, reason.score, fixture(number))
            assertEquals(21 - number, reason.rank, fixture(number))
        }
        assertEquals(true, item(13).reason.uncertain)
        assertEquals(false, item(14).reason.uncertain)
        assertNull(item(1).reason.uncertain)
    }

    @Test
    fun `a matcher that did not run gives its status and no items`() {
        val failed = FixtureReader.matcherResult("matcher_result_failed.json")

        val list = discoveryList(records, classifier, failed, interest)

        assertEquals(DiscoveryList.NotRanked(ModelStatus.INDEX_FAILED), list)
    }

    @Test
    fun `a match of an unknown record gives no item, nor a record without a match`() {
        val matches = checkNotNull(matcher.matches)
        val unknown = RankedMatch("fixture-99", 0.01, 21, null)

        assertEquals(items(), items(matcher.copy(matches = matches + unknown)))
        assertEquals(19, items(matcher.copy(matches = matches.drop(1))).size)
    }

    @Test
    fun `the items follow the order of the matches, not of the ids`() {
        val matches = checkNotNull(matcher.matches)
        val reversed =
            matches.reversed().mapIndexed { index, match ->
                match.copy(rank = index + 1, score = matches[index].score)
            }

        val items = items(matcher.copy(matches = reversed))

        assertEquals((1..20).map(::fixture), items.map { it.recordId })
        assertEquals((1..20).toList(), items.map { it.reason.rank })
    }

    @Test
    fun `labels keep their given order and uncertain mark`() {
        val given =
            listOf(TopicLabel("zoning", 0.91, true), TopicLabel("transportation", 0.12, false))
        val results = listOf(ClassifierOutput(fixture(1), ModelStatus.OK, given))

        val items = items(results = results)

        assertEquals(Topic.Labels(given), items.single { it.recordId == fixture(1) }.topic)
    }

    @Test
    fun `a status that is not OK gives no items, even with matches`() {
        val missing = matcher.copy(status = ModelStatus.MODEL_MISSING)

        val list = discoveryList(records, classifier, missing, interest)

        assertEquals(DiscoveryList.NotRanked(ModelStatus.MODEL_MISSING), list)
    }

    @Test
    fun `another interest's result is refused, and the message holds no text`() {
        val other = matcher.copy(interestId = "interest-other")

        val error =
            assertFailsWith<IllegalArgumentException> {
                discoveryList(records, classifier, other, interest)
            }

        assertFalse(error.message.orEmpty().contains("bus routes"))
    }

    @Test
    fun `the string form of an item holds no part of the interest's text`() {
        val item = item(13)
        val shown = listOf(item.toString(), item.reason.toString(), interest.toString())

        for (part in listOf(INTEREST_TEXT, "bus", "routes", "timetables")) {
            for (text in shown) {
                assertFalse(text.contains(part), part)
            }
        }
    }

    private fun fixture(number: Int): String = "fixture-" + number.toString().padStart(2, '0')

    private fun items(
        result: MatcherOutput = matcher,
        results: List<ClassifierOutput> = classifier
    ): List<DiscoveryItem> {
        val list = discoveryList(records, results, result, interest)
        assertIs<DiscoveryList.Items>(list)
        return list.items
    }

    private fun item(number: Int): DiscoveryItem = items().single { it.recordId == fixture(number) }

    private fun sure(labelId: String): TopicLabel = TopicLabel(labelId, 0.91, false)

    private fun unsure(labelId: String): TopicLabel = TopicLabel(labelId, 0.12, true)
}
