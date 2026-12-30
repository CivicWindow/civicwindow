package org.civicwindow.data.localstorage

import android.content.Context
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

// DRAFT (L340 Phase A, part J only; L333 changes the construction line and adds two tests).
// Written, never compiled, never run. Instrumented tests: they need a device
// (docs/testing/TEST_STRATEGY.md lines 16 and 63). The records are made up; they are
// the same shape as fixtures/filter_fixtures.json. Parts E and R have no test here.

class RecordFilterTest {
    private lateinit var database: LocalDatabase
    private lateinit var storage: LocalStorage

    private fun record(municipality: String, sourceId: String, title: String? = null) =
        StoredRecord(
            municipality = municipality,
            sourceId = sourceId,
            sourceLink = "https://example.invalid/api/matters/$sourceId",
            retrievedAt = "2026-12-01T10:00:00Z",
            title = title
        )

    @Before
    fun createDatabase() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        database = Room.inMemoryDatabaseBuilder(context, LocalDatabase::class.java).build()
        storage = RoomLocalStorage(database.dao(), database.filterDao(), database.fetchEventDao())
        runBlocking {
            storage.storeRecord(record("Alpha Town", "A-1", "first"))
            storage.storeRecord(record("Beta City", "B-1"))
            storage.storeRecord(record("Alpha Town", "A-2"))
        }
    }

    @After
    fun closeDatabase() {
        database.close()
    }

    @Test
    fun jurisdictionFilterReturnsOnlyThatJurisdictionInStorageOrder() = runBlocking {
        val result = storage.filterRecords(RecordFilter(jurisdictionName = "Alpha Town"))
        assertEquals(listOf("A-1", "A-2"), result.map { it.sourceId })
        assertTrue(result.all { it.municipality == "Alpha Town" })
    }

    @Test
    fun otherJurisdictionReturnsOnlyItsRecord() = runBlocking {
        val result = storage.filterRecords(RecordFilter(jurisdictionName = "Beta City"))
        assertEquals(listOf("B-1"), result.map { it.sourceId })
    }

    @Test
    fun unknownJurisdictionReturnsAnEmptyListWithoutError() = runBlocking {
        assertTrue(storage.filterRecords(RecordFilter(jurisdictionName = "Nowhere")).isEmpty())
    }

    @Test
    fun nameThatDiffersOnlyInCaseReturnsAnEmptyList() = runBlocking {
        assertTrue(storage.filterRecords(RecordFilter(jurisdictionName = "alpha town")).isEmpty())
    }

    @Test
    fun partialNameReturnsAnEmptyList() = runBlocking {
        assertTrue(storage.filterRecords(RecordFilter(jurisdictionName = "Alpha")).isEmpty())
    }

    @Test
    fun noFilterReturnsEveryStoredRecordInStorageOrder() = runBlocking {
        val result = storage.filterRecords(RecordFilter())
        assertEquals(listOf("A-1", "B-1", "A-2"), result.map { it.sourceId })
    }

    @Test
    fun filterOnAnEmptyDatabaseReturnsAnEmptyList() = runBlocking {
        storage.deleteAll()
        assertTrue(storage.filterRecords(RecordFilter(jurisdictionName = "Alpha Town")).isEmpty())
        assertTrue(storage.filterRecords(RecordFilter()).isEmpty())
    }

    @Test
    fun fetchEventIdSurvivesTheFilterWithAndWithoutAnItem() = runBlocking {
        val eventId = storage.storeRetrieval(
            FetchEvent(
                sourceKey = "examplesource",
                finishedAt = "2026-12-01T10:00:00Z",
                outcome = RetrievalOutcome.SUCCESS,
                recordCount = 2
            ),
            listOf(record("Gamma Village", "G-1", "with item"), record("Gamma Village", "G-2"))
        )
        val filtered = storage.filterRecords(RecordFilter(jurisdictionName = "Gamma Village"))
        assertEquals(listOf<Long?>(eventId, eventId), filtered.map { it.fetchEventId })
        val unfiltered = storage.filterRecords(RecordFilter())
        assertEquals(filtered, unfiltered.filter { it.municipality == "Gamma Village" })
        val listed = storage.listRecords().filter { it.municipality == "Gamma Village" }
        assertEquals(filtered, listed)
    }

    @Test
    fun recordStoredOutsideARetrievalHasNoFetchEventId() = runBlocking {
        assertTrue(storage.filterRecords(RecordFilter()).all { it.fetchEventId == null })
    }
}
