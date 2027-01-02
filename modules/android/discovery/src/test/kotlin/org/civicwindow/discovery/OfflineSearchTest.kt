// Enforcement: `testDebugUnitTest` runs these tests (ADR-0009), and ktlint checks the file in
// `ktlintCheck`.
package org.civicwindow.discovery

import java.time.Duration
import java.time.Instant
import kotlin.coroutines.cancellation.CancellationException
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlinx.coroutines.test.runTest
import org.civicwindow.data.localstorage.RefreshState
import org.civicwindow.data.localstorage.SearchResult
import org.civicwindow.data.localstorage.StoredRecord
import org.junit.Test

private const val KEY = "example-source"
private const val TYPED = "library plan"
private const val NINE = "2027-01-01T09:00:00Z"
private const val ELEVEN = "2027-01-01T11:00:00Z"
private const val NOON = "2027-01-01T12:00:00Z"
private const val HOUR = 3_600L
private val NOW = Instant.parse(NOON)

/** Every record, source key, time and typed text here is made up. */
class OfflineSearchTest {
    @Test
    fun `a text without a word gives NoWord and asks the storage nothing`() = runTest {
        val search = StandInRecordSearch(listOf(found(1)))

        for (text in listOf("", "   ", "?!. - \" *")) {
            assertEquals(SearchOutcome.NoWord, searched(search, text))
        }
        assertEquals(emptyList(), search.asked)
    }

    @Test
    fun `nothing found gives NoMatch after the storage got the text as typed`() = runTest {
        val search = StandInRecordSearch()

        val outcome = searched(search, "  Library, PLAN? ", maxResults = 7)

        assertEquals(SearchOutcome.NoMatch, outcome)
        assertEquals(listOf("  Library, PLAN? " to 7), search.asked)
    }

    @Test
    fun `matches keep the order of the storage, each record and its number as text`() = runTest {
        val search = StandInRecordSearch(listOf(found(3), found(1), found(2)))

        val outcome = searched(search)

        val expected = listOf(3, 1, 2).map {
            SearchMatch(record(it), "70$it", MatchSource.Unknown)
        }
        assertEquals(SearchOutcome.Matches(expected), outcome)
    }

    @Test
    fun `each match tells what is known about its source`() = runTest {
        val told = sources(
            RefreshState.SourceUnknown,
            RefreshState.Source(KEY, null, null),
            RefreshState.Source(KEY, null, NINE),
            succeeded(ELEVEN),
            succeeded(ELEVEN, suspectEmptySince = NOON)
        )

        val age = DataAge.Known(Duration.ofHours(1), false)
        val expected = listOf(
            MatchSource.Unknown,
            MatchSource.NeverSucceeded(KEY, null),
            MatchSource.NeverSucceeded(KEY, NINE),
            MatchSource.Succeeded(KEY, ELEVEN, age, null),
            MatchSource.Succeeded(KEY, ELEVEN, age, NOON)
        )
        assertEquals(expected, told)
    }

    @Test
    fun `data at the limit is not above it, and one second more is`() = runTest {
        val told = ages(succeeded(ELEVEN), succeeded("2027-01-01T10:59:59Z"), succeeded(NOON))

        val expected = listOf(
            DataAge.Known(Duration.ofSeconds(HOUR), false),
            DataAge.Known(Duration.ofSeconds(HOUR + 1), true),
            DataAge.Known(Duration.ZERO, false)
        )
        assertEquals(expected, told)
    }

    @Test
    fun `a time after now or one that cannot be read gives no age and is kept`() = runTest {
        val later = "2027-01-01T12:00:01Z"
        val unreadable = "yesterday"

        val told = sources(succeeded(later), succeeded(unreadable))

        val expected = listOf(
            MatchSource.Succeeded(KEY, later, DataAge.LaterThanNow, null),
            MatchSource.Succeeded(KEY, unreadable, DataAge.UnreadableTime, null)
        )
        assertEquals(expected, told)
    }

    @Test
    fun `two matches of one source have the same age`() = runTest {
        val told = ages(succeeded(NINE), succeeded(NINE))

        val age = DataAge.Known(Duration.ofHours(3), true)
        assertEquals(listOf<DataAge>(age, age), told)
    }

    @Test
    fun `a storage that fails gives StorageFailed and not NoMatch`() = runTest {
        val search = StandInRecordSearch(failure = IllegalStateException("made-up failure"))

        assertEquals(SearchOutcome.StorageFailed, searched(search))
    }

    @Test
    fun `a cancelled search is passed on and is no failure of the storage`() = runTest {
        val search = StandInRecordSearch(failure = CancellationException("made-up cancel"))

        assertFailsWith<CancellationException> { searched(search) }
    }

    @Test
    fun `a number below 1 or a limit below 0 is refused, also without a word`() = runTest {
        val search = StandInRecordSearch(listOf(found(1)))

        for (text in listOf(TYPED, "")) {
            assertFailsWith<IllegalArgumentException> { searched(search, text, maxResults = 0) }
            assertFailsWith<IllegalArgumentException> { searched(search, text, maxResults = -1) }
            assertFailsWith<IllegalArgumentException> {
                searched(search, text, staleAfterSeconds = -1)
            }
        }
        assertEquals(emptyList(), search.asked)
    }

    @Test
    fun `no outcome and no message holds the typed text`() = runTest {
        val marker = "zzmarker"
        val giving = StandInRecordSearch(listOf(found(1, succeeded(NOON))))
        val failing = StandInRecordSearch(failure = IllegalStateException(marker))

        val outcomes = listOf(
            searched(StandInRecordSearch(), marker),
            searched(giving, marker),
            searched(failing, marker)
        )
        val number = assertFailsWith<IllegalArgumentException> {
            searched(failing, marker, maxResults = 0)
        }
        val limit = assertFailsWith<IllegalArgumentException> {
            searched(failing, marker, staleAfterSeconds = -1)
        }

        val shown = outcomes.map { it.toString() } + listOf(number, limit).map { "${it.message}" }
        for (line in shown) {
            assertFalse(marker in line, line)
        }
    }

    private fun record(number: Int) = StoredRecord(
        municipality = "Sample City",
        sourceId = "sample-$number",
        sourceLink = "https://example.org/items/$number",
        retrievedAt = NOON,
        title = "Sample library plan $number",
        fetchEventId = number.toLong()
    )

    // The storage's number differs from the record's other numbers.
    private fun found(number: Int, refresh: RefreshState = RefreshState.SourceUnknown) =
        SearchResult(record(number), 700L + number, refresh)

    private fun succeeded(at: String, suspectEmptySince: String? = null): RefreshState =
        RefreshState.Source(KEY, at, suspectEmptySince)

    private suspend fun searched(
        search: StandInRecordSearch,
        text: String = TYPED,
        maxResults: Int = 20,
        staleAfterSeconds: Long = HOUR
    ): SearchOutcome = searchStoredRecords(search, text, maxResults, staleAfterSeconds, NOW)

    private suspend fun sources(vararg states: RefreshState): List<MatchSource> {
        val results = states.mapIndexed { index, state -> found(index + 1, state) }
        val outcome = searched(StandInRecordSearch(results))
        return (outcome as SearchOutcome.Matches).matches.map { it.source }
    }

    private suspend fun ages(vararg states: RefreshState): List<DataAge> =
        sources(*states).map { (it as MatchSource.Succeeded).age }
}
