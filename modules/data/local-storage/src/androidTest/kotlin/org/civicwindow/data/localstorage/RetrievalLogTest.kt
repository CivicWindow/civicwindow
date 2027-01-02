package org.civicwindow.data.localstorage

import android.content.Context
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

// DRAFT (L333 Phase A). Written, never compiled, never run. Instrumented tests: they need a device
// (docs/testing/TEST_STRATEGY.md lines 16 and 63). Every source and record is made up.

class RetrievalLogTest {
    private lateinit var database: LocalDatabase
    private lateinit var storage: RoomLocalStorage

    @Before
    fun createDatabase() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        database = Room.inMemoryDatabaseBuilder(context, LocalDatabase::class.java).build()
        storage = RoomLocalStorage(database.dao(), database.filterDao(), database.fetchEventDao())
    }

    @After
    fun closeDatabase() {
        database.close()
    }

    private fun at(hour: Int) = "2026-12-01T%02d:00:00Z".format(hour)

    private fun record(sourceId: String, title: String? = null) = StoredRecord(
        municipality = "Example City",
        sourceId = sourceId,
        sourceLink = "https://example.invalid/api/matters/$sourceId",
        retrievedAt = at(1),
        title = title
    )

    private fun event(
        outcome: RetrievalOutcome,
        hour: Int,
        records: Int = 0,
        failureClass: String? = null,
        source: String = SOURCE
    ) = FetchEvent(
        sourceKey = source,
        finishedAt = at(hour),
        outcome = outcome,
        failureClass = failureClass,
        recordCount = records
    )

    private suspend fun succeed(hour: Int, sourceId: String = "1") = storage.storeRetrieval(
        event(RetrievalOutcome.SUCCESS, hour, records = 1),
        listOf(record(sourceId))
    )

    private suspend fun status(hour: Int = 12, threshold: Long = 86_400) =
        storage.sourceStatus(SOURCE, at(hour), threshold)

    private fun refusal(block: suspend () -> Unit): FetchRule =
        assertThrows(FetchRefusedException::class.java) { runBlocking { block() } }.rule

    @Test
    fun eachOutcomeIsWrittenAndReadBack() = runBlocking {
        succeed(1)
        val empty = event(RetrievalOutcome.EMPTY_SUCCESS, 2)
        val failed = event(RetrievalOutcome.FAILED, 3, failureClass = "timeout")
        val missing = event(RetrievalOutcome.MISSING_MODEL, 4)
        storage.recordOutcome(empty)
        storage.recordOutcome(failed)
        storage.recordOutcome(missing)
        assertEquals(
            listOf(event(RetrievalOutcome.SUCCESS, 1, records = 1), empty, failed, missing),
            storage.listOutcomes(SOURCE)
        )
    }

    @Test
    fun refusedCombinationsAreNamedAndWriteNothing() = runBlocking {
        val cases = listOf(
            event(RetrievalOutcome.SUCCESS, 1) to FetchRule.SUCCESS_WITHOUT_RECORDS,
            event(RetrievalOutcome.SUCCESS, 1, records = 1, failureClass = "x") to
                FetchRule.SUCCESS_WITH_FAILURE_CLASS,
            event(RetrievalOutcome.EMPTY_SUCCESS, 1, records = 1) to
                FetchRule.EMPTY_SUCCESS_WITH_COUNTS,
            event(RetrievalOutcome.EMPTY_SUCCESS, 1, failureClass = "x") to
                FetchRule.EMPTY_SUCCESS_WITH_FAILURE_CLASS,
            event(RetrievalOutcome.FAILED, 1) to FetchRule.FAILED_WITHOUT_FAILURE_CLASS,
            event(RetrievalOutcome.MISSING_MODEL, 1, records = 1) to
                FetchRule.MISSING_MODEL_WITH_COUNTS,
            event(RetrievalOutcome.MISSING_MODEL, 1, failureClass = "x") to
                FetchRule.MISSING_MODEL_WITH_FAILURE_CLASS,
            event(RetrievalOutcome.EMPTY_SUCCESS, 1, source = " ") to FetchRule.BLANK_SOURCE_KEY,
            event(RetrievalOutcome.EMPTY_SUCCESS, 1).copy(finishedAt = "2026-12-01") to
                FetchRule.BAD_TIME,
            event(RetrievalOutcome.FAILED, 1, records = -1, failureClass = "x") to
                FetchRule.NEGATIVE_COUNT
        )
        for ((refused, rule) in cases) {
            assertEquals(rule, refusal { storage.recordOutcome(refused) })
        }
        assertTrue(storage.listOutcomes(SOURCE).isEmpty())
    }

    @Test
    fun countsAreTiedToTheRecords() = runBlocking {
        val one = event(RetrievalOutcome.SUCCESS, 1, records = 1)
        assertEquals(
            FetchRule.RECORDS_REQUIRE_STORE_RETRIEVAL,
            refusal { storage.recordOutcome(one) }
        )
        assertEquals(
            FetchRule.RECORD_COUNT_MISMATCH,
            refusal { storage.storeRetrieval(one, listOf(record("1"), record("2"))) }
        )
        val carried = record("1").copy(fetchEventId = 7L)
        assertEquals(
            FetchRule.CALLER_SET_FETCH_EVENT_ID,
            refusal { storage.storeRetrieval(one, listOf(carried)) }
        )
        assertEquals(FetchRule.CALLER_SET_FETCH_EVENT_ID, refusal { storage.storeRecord(carried) })
        assertTrue(storage.listOutcomes(SOURCE).isEmpty())
        assertTrue(storage.listRecords().isEmpty())
    }

    @Test
    fun failureAfterSuccessKeepsLastSuccessAndRecords() = runBlocking {
        succeed(1)
        val before = storage.listRecords()
        storage.recordOutcome(event(RetrievalOutcome.FAILED, 2, failureClass = "timeout"))
        assertEquals(at(1), storage.lastSuccess(SOURCE))
        assertEquals(at(2), status().lastAttempt?.finishedAt)
        assertEquals(before, storage.listRecords())
    }

    @Test
    fun missingModelChangesNeitherLastAttemptNorLastSuccess() = runBlocking {
        succeed(1)
        storage.recordOutcome(event(RetrievalOutcome.MISSING_MODEL, 2))
        assertEquals(at(1), storage.lastSuccess(SOURCE))
        assertEquals(at(1), status().lastAttempt?.finishedAt)
        assertEquals(at(2), status().modelMissingSince)
        storage.recordOutcome(event(RetrievalOutcome.FAILED, 3, failureClass = "timeout"))
        assertNull(status().modelMissingSince)
    }

    @Test
    fun emptyAnswerFromASourceThatNeverGaveARecordIsASuccess() = runBlocking {
        storage.recordOutcome(event(RetrievalOutcome.EMPTY_SUCCESS, 1))
        assertEquals(at(1), storage.lastSuccess(SOURCE))
        assertNull(status().suspectEmptySince)
    }

    @Test
    fun emptyAnswerAfterRecordsIsSuspectUntilTheNextSuccess() = runBlocking {
        succeed(1)
        storage.recordOutcome(event(RetrievalOutcome.EMPTY_SUCCESS, 2))
        storage.recordOutcome(event(RetrievalOutcome.EMPTY_SUCCESS, 3))
        assertEquals(at(1), storage.lastSuccess(SOURCE))
        assertEquals(at(2), status().suspectEmptySince)
        succeed(4, "2")
        assertNull(status().suspectEmptySince)
        assertEquals(at(4), storage.lastSuccess(SOURCE))
    }

    @Test
    fun neverSucceededAndTheStaleThreshold() = runBlocking {
        assertEquals(Freshness.NEVER_SUCCEEDED, status().freshness)
        succeed(1)
        assertEquals(Freshness.FRESH, status(hour = 2, threshold = 3_601).freshness)
        assertEquals(Freshness.FRESH, status(hour = 2, threshold = 3_600).freshness)
        assertEquals(Freshness.STALE, status(hour = 2, threshold = 3_599).freshness)
        assertEquals(FetchRule.NEGATIVE_THRESHOLD, refusal { status(threshold = -1) })
    }

    @Test
    fun twoSourcesNeverMix() = runBlocking {
        succeed(1)
        storage.recordOutcome(event(RetrievalOutcome.EMPTY_SUCCESS, 2, source = OTHER))
        assertEquals(at(2), storage.lastSuccess(OTHER))
        assertEquals(at(1), storage.lastSuccess(SOURCE))
        assertEquals(1, storage.listOutcomes(OTHER).size)
        assertNull(storage.sourceStatus(OTHER, at(3), 60).suspectEmptySince)
    }

    @Test
    fun aRecordsSourceIsReachableFromBothReadPaths() = runBlocking {
        val eventId = storage.storeRetrieval(
            event(RetrievalOutcome.SUCCESS, 1, records = 2),
            listOf(record("1", "with item"), record("2"))
        )
        for (read in listOf(storage.listRecords(), storage.filterRecords(RecordFilter()))) {
            assertEquals(listOf<Long?>(eventId, eventId), read.map { it.fetchEventId })
        }
        assertEquals(SOURCE, storage.sourceKeyOfEvent(eventId))
        assertNull(storage.sourceKeyOfEvent(null))
        assertNull(storage.sourceKeyOfEvent(eventId + 1))
    }

    @Test
    fun aFailingRecordLeavesNeitherEventNorRecords() = runBlocking {
        database.openHelper.writableDatabase.execSQL(
            "CREATE TRIGGER refuse_item BEFORE INSERT ON agenda_item " +
                "WHEN NEW.title = 'refuse' BEGIN SELECT RAISE(ABORT, 'refused'); END"
        )
        val result = runCatching {
            storage.storeRetrieval(
                event(RetrievalOutcome.SUCCESS, 1, records = 2),
                listOf(record("1"), record("2", "refuse"))
            )
        }
        assertTrue(result.isFailure)
        assertTrue(storage.listOutcomes(SOURCE).isEmpty())
        assertTrue(storage.listRecords().isEmpty())
        assertTrue(storage.listJurisdictions().isEmpty())
    }

    @Test
    fun deleteAllRemovesTheOutcomes() = runBlocking {
        succeed(1)
        storage.deleteAll()
        assertTrue(storage.listOutcomes(SOURCE).isEmpty())
        assertNull(storage.lastSuccess(SOURCE))
    }

    // The events go in out of time order, so only the query's own order gives the right status.
    @Test
    fun allSourcesHaveTheStatusThatEachHasAlone() = runBlocking {
        val failed = RetrievalOutcome.FAILED
        succeed(3)
        storage.recordOutcome(event(failed, 4, failureClass = "timeout", source = OTHER))
        storage.recordOutcome(event(RetrievalOutcome.EMPTY_SUCCESS, 1, source = OTHER))
        storage.recordOutcome(event(failed, 2, failureClass = "timeout"))
        val oneByOne = listOf(SOURCE, OTHER).map { storage.sourceStatus(it, at(12), 86_400) }
        assertEquals(oneByOne, storage.listSourceStatuses(at(12), 86_400))
        assertEquals(listOf(at(3), at(4)), oneByOne.map { it.lastAttempt?.finishedAt })
    }

    private companion object {
        const val SOURCE = "examplesource"
        const val OTHER = "othersource"
    }
}
