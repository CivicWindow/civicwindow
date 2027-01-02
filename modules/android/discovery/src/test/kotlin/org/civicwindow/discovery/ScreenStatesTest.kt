// Enforcement: `testDebugUnitTest` runs these tests (ADR-0009), and ktlint checks the file in
// `ktlintCheck`.
package org.civicwindow.discovery

import kotlin.test.assertEquals
import org.civicwindow.data.localstorage.FetchEvent
import org.civicwindow.data.localstorage.RetrievalOutcome
import org.civicwindow.data.localstorage.computeSourceStatus
import org.civicwindow.discovery.ScreenState.EMPTY_RESULT
import org.civicwindow.discovery.ScreenState.FAILED_FETCH
import org.civicwindow.discovery.ScreenState.MISSING_MODEL
import org.civicwindow.discovery.ScreenState.STALE_DATA
import org.civicwindow.discovery.ScreenState.UNCERTAIN_MATCH
import org.civicwindow.discovery.SourceHistory.NEVER_ASKED
import org.civicwindow.discovery.SourceHistory.NEVER_SUCCEEDED
import org.civicwindow.discovery.SourceHistory.SUCCEEDED
import org.junit.Test

private const val KEY = "example-source"
private const val EIGHT = "2027-01-01T08:00:00Z"
private const val NINE = "2027-01-01T09:00:00Z"
private const val TEN = "2027-01-01T10:00:00Z"
private const val ELEVEN = "2027-01-01T11:00:00Z"

/** Every source key, record id and time here is made up. Each call gives its own limit. */
class ScreenStatesTest {
    @Test
    fun `a source whose last attempt brought records shows no state`() {
        val expected = SourceStates(KEY, emptyList(), false, SUCCEEDED, NINE)

        assertEquals(expected, read(86_400, failure(EIGHT), success(NINE)))
    }

    @Test
    fun `a failed last attempt is a failed fetch and keeps the earlier success`() {
        val expected = SourceStates(KEY, listOf(FAILED_FETCH), false, SUCCEEDED, EIGHT)

        assertEquals(expected, read(43_200, success(EIGHT), failure(NINE)))
    }

    @Test
    fun `an empty answer that is not suspect moves the last success`() {
        val expected = SourceStates(KEY, listOf(EMPTY_RESULT), false, SUCCEEDED, NINE)

        assertEquals(expected, read(21_600, empty(EIGHT), empty(NINE)))
    }

    @Test
    fun `a suspect empty answer says so and keeps the earlier success`() {
        val expected = SourceStates(KEY, listOf(EMPTY_RESULT), true, SUCCEEDED, EIGHT)

        assertEquals(expected, read(14_400, success(EIGHT), empty(NINE)))
    }

    @Test
    fun `data older than the limit is stale`() {
        val expected = SourceStates(KEY, listOf(STALE_DATA), false, SUCCEEDED, EIGHT)

        assertEquals(expected, read(600, success(EIGHT)))
    }

    @Test
    fun `a model found missing after the last attempt is a missing model`() {
        val expected = SourceStates(KEY, listOf(MISSING_MODEL), false, SUCCEEDED, EIGHT)

        assertEquals(expected, read(28_800, success(EIGHT), missingModel(NINE)))
    }

    @Test
    fun `a failed fetch with stale data gives both, in that order`() {
        val expected = SourceStates(KEY, listOf(FAILED_FETCH, STALE_DATA), false, SUCCEEDED, EIGHT)

        assertEquals(expected, read(60, success(EIGHT), failure(NINE)))
    }

    @Test
    fun `three states that hold together are all given, in the order of the enum`() {
        val failed = listOf(FAILED_FETCH, STALE_DATA, MISSING_MODEL)
        val emptied = listOf(EMPTY_RESULT, STALE_DATA, MISSING_MODEL)

        val afterFailure = read(120, success(EIGHT), failure(NINE), missingModel(TEN))
        val afterEmpty = read(180, success(EIGHT), empty(NINE), missingModel(TEN))

        assertEquals(SourceStates(KEY, failed, false, SUCCEEDED, EIGHT), afterFailure)
        assertEquals(SourceStates(KEY, emptied, true, SUCCEEDED, EIGHT), afterEmpty)
    }

    @Test
    fun `data at the limit is fresh, and one second more is stale`() {
        val atLimit = read(3_600, success(EIGHT), now = NINE)
        val past = read(3_600, success(EIGHT), now = "2027-01-01T09:00:01Z")

        assertEquals(emptyList(), atLimit.states)
        assertEquals(listOf(STALE_DATA), past.states)
    }

    @Test
    fun `a source that was never asked says so and is not stale`() {
        val expected = SourceStates(KEY, emptyList(), false, NEVER_ASKED, null)

        assertEquals(expected, read(0))
    }

    @Test
    fun `a source that never succeeded says so and is not stale`() {
        val expected = SourceStates(KEY, listOf(FAILED_FETCH), false, NEVER_SUCCEEDED, null)

        assertEquals(expected, read(0, failure(EIGHT)))
    }

    @Test
    fun `a missing model alone stands with never asked`() {
        val expected = SourceStates(KEY, listOf(MISSING_MODEL), false, NEVER_ASKED, null)

        assertEquals(expected, read(0, missingModel(EIGHT)))
    }

    @Test
    fun `a failure after a suspect empty answer is a failed fetch only`() {
        val expected = SourceStates(KEY, listOf(FAILED_FETCH), false, SUCCEEDED, EIGHT)

        assertEquals(expected, read(32_400, success(EIGHT), empty(NINE), failure(TEN)))
    }

    @Test
    fun `only a match marked uncertain is told, in the order of the matches`() {
        // No limit on the score picks the first and the last match and leaves the two between.
        val matches =
            listOf(
                RankedMatch("record-2", 0.9, 1, true),
                RankedMatch("record-3", 0.5, 2, false),
                RankedMatch("record-4", 0.3, 3, null),
                RankedMatch("record-1", 0.2, 4, true)
            )

        val told = recordStates(MatcherOutput("interest-1", ModelStatus.OK, matches))

        val expected = listOf("record-2", "record-1").map { RecordState(it, UNCERTAIN_MATCH) }
        assertEquals(expected, told)
    }

    @Test
    fun `a matcher without a result tells no match`() {
        val marked = listOf(RankedMatch("record-1", 0.2, 1, true))

        for (status in ModelStatus.entries - ModelStatus.OK) {
            assertEquals(emptyList(), recordStates(MatcherOutput("interest-1", status, marked)))
            assertEquals(emptyList(), recordStates(MatcherOutput("interest-1", status, null)))
        }
    }

    private fun read(limit: Long, vararg events: FetchEvent, now: String = ELEVEN): SourceStates =
        sourceStates(computeSourceStatus(KEY, events.toList(), now, limit))

    private fun success(at: String) = FetchEvent(KEY, at, RetrievalOutcome.SUCCESS, recordCount = 1)

    private fun empty(at: String) = FetchEvent(KEY, at, RetrievalOutcome.EMPTY_SUCCESS)

    private fun failure(at: String) =
        FetchEvent(KEY, at, RetrievalOutcome.FAILED, failureClass = "example_failure")

    private fun missingModel(at: String) = FetchEvent(KEY, at, RetrievalOutcome.MISSING_MODEL)
}
