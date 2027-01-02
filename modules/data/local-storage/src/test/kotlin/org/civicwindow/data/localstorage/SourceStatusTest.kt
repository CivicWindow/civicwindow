package org.civicwindow.data.localstorage

import app.cash.turbine.test
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.asFlow
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Test

// Host tests of the status of all sources. Only the database is substituted: ListFetchEventDao
// stands in for the queries of FetchEventDao, so the grouping and the rules run in this module's
// own code. No SQL runs here. Every source is made up.

class SourceStatusTest {
    private val events = ListFetchEventDao()
    private val log: RetrievalLog = RoomLocalStorage(
        InterestStorageTest.ListStorageDao(),
        InterestStorageTest.UnusedFilterDao(),
        events
    )

    private fun at(hour: Int) = "2026-12-01T%02d:00:00Z".format(hour)

    private fun add(
        source: String,
        hour: Int,
        outcome: RetrievalOutcome,
        records: Int = 0,
        failureClass: String? = null
    ) {
        events.rows += FetchEventEntity(
            sourceKey = source,
            finishedAt = at(hour),
            outcome = outcome.name,
            failureClass = failureClass,
            recordCount = records,
            rejectedCount = 0
        )
    }

    @Test
    fun `gives one status for each source with its own outcome`() = runTest {
        add(BETA, 1, RetrievalOutcome.EMPTY_SUCCESS)
        add(ALPHA, 2, RetrievalOutcome.SUCCESS, records = 3)
        add(BETA, 3, RetrievalOutcome.EMPTY_SUCCESS)
        add(ALPHA, 4, RetrievalOutcome.FAILED, failureClass = "timeout")
        val statuses = log.listSourceStatuses(at(5), DAY)
        assertEquals(listOf(ALPHA, BETA), statuses.map { it.sourceKey })
        assertEquals(
            listOf(RetrievalOutcome.FAILED, RetrievalOutcome.EMPTY_SUCCESS),
            statuses.map { it.lastAttempt?.outcome }
        )
        assertEquals(listOf(at(2), at(3)), statuses.map { it.lastSuccessAt })
        val oneByOne = listOf(ALPHA, BETA).map { log.sourceStatus(it, at(5), DAY) }
        assertEquals(oneByOne, statuses)
    }

    @Test
    fun `shows which source's last success is stale`() = runTest {
        add(ALPHA, 1, RetrievalOutcome.SUCCESS, records = 1)
        add(BETA, 4, RetrievalOutcome.SUCCESS, records = 1)
        val statuses = log.listSourceStatuses(at(5), 2 * HOUR)
        assertEquals(listOf(Freshness.STALE, Freshness.FRESH), statuses.map { it.freshness })
    }

    @Test
    fun `gives an empty list for an empty log`() = runTest {
        assertEquals(emptyList<SourceStatus>(), log.listSourceStatuses(at(5), DAY))
    }

    @Test
    fun `gives the newest event's number once for each change`() = runTest {
        events.newestIds = listOf(null, 1L, 1L, 2L)
        log.newestEvent().test {
            assertEquals(null, awaitItem())
            assertEquals(1L, awaitItem())
            assertEquals(2L, awaitItem())
            awaitComplete()
        }
    }

    /** What the queries of [FetchEventDao] would return, over a list. */
    private class ListFetchEventDao : FetchEventDao() {
        val rows = mutableListOf<FetchEventEntity>()
        var newestIds: List<Long?> = emptyList()

        override suspend fun listForSource(sourceKey: String): List<FetchEventEntity> =
            rows.filter { it.sourceKey == sourceKey }.sortedBy { it.finishedAt }

        override suspend fun listAll(): List<FetchEventEntity> =
            rows.sortedWith(compareBy({ it.sourceKey }, { it.finishedAt }))

        override suspend fun sourceKeyOf(id: Long): String? = error("not used")

        override fun newestEventId(): Flow<Long?> = newestIds.asFlow()
    }

    private companion object {
        const val ALPHA = "alpha-example"
        const val BETA = "beta-example"
        const val HOUR = 3_600L
        const val DAY = 24 * HOUR
    }
}
