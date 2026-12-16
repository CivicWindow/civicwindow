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

// DRAFT (L329 Phase A; L333 changes the construction line). Written, never compiled, never run.
// Instrumented tests: they need a device (docs/testing/TEST_STRATEGY.md lines 16 and 63: device
// tests are manual on a physical device).
// No migration test: version 1 has nothing to migrate from (ruling OI-5).
// The test dependencies (Room testing artifact, AndroidX test, coroutines) are declared by
// BL-PRJ-009, not here. The retrieval log's tests are in RetrievalLogTest.kt.

class LocalStorageTest {
    private lateinit var database: LocalDatabase
    private lateinit var storage: LocalStorage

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

    @Test
    fun jurisdictionSelectionIsStoredAndReadBack() = runBlocking {
        storage.storeJurisdiction(Jurisdiction(name = "Example City", kind = "municipal"))
        assertEquals(listOf(Jurisdiction("Example City", "municipal")), storage.listJurisdictions())
    }

    @Test
    fun storingTheSameJurisdictionTwiceKeepsOneRow() = runBlocking {
        storage.storeJurisdiction(Jurisdiction(name = "Example City"))
        storage.storeJurisdiction(Jurisdiction(name = "Example City"))
        assertEquals(1, storage.listJurisdictions().size)
    }

    @Test
    fun interestIsStoredAndReadBack() = runBlocking {
        storage.storeInterest(Interest(kind = "topic", text = "bus routes"))
        assertEquals(listOf(Interest("topic", "bus routes")), storage.listInterests())
    }

    @Test
    fun recordWithFourRequiredFieldsIsStoredAndReadBack() = runBlocking {
        val record = StoredRecord(
            municipality = "Example City",
            sourceId = "556",
            sourceLink = "https://example.invalid/api/matters/556",
            retrievedAt = "2026-12-01T10:00:00Z",
        )
        storage.storeRecord(record)
        assertEquals(listOf(record), storage.listRecords())
    }

    @Test
    fun recordWithOptionalFieldsIsStoredAndReadBack() = runBlocking {
        val record = StoredRecord(
            municipality = "Example City",
            sourceId = "557",
            sourceLink = "https://example.invalid/api/matters/557",
            retrievedAt = "2026-12-01T10:00:00Z",
            contentHash = "0".repeat(64),
            jurisdictionKind = "municipal",
            itemIdentifier = "2026-0042",
            title = "A title",
            text = "Some text",
        )
        storage.storeRecord(record)
        assertEquals(listOf(record), storage.listRecords())
    }

    @Test
    fun deleteAllLeavesEveryTableEmpty() = runBlocking {
        storage.storeJurisdiction(Jurisdiction(name = "Example City"))
        storage.storeInterest(Interest(kind = "topic", text = "bus routes"))
        storage.storeRetrieval(
            FetchEvent(
                sourceKey = "examplesource",
                finishedAt = "2026-12-01T10:00:00Z",
                outcome = RetrievalOutcome.SUCCESS,
                recordCount = 1,
            ),
            listOf(
                StoredRecord(
                    municipality = "Example City",
                    sourceId = "558",
                    sourceLink = "https://example.invalid/api/matters/558",
                    retrievedAt = "2026-12-01T10:00:00Z",
                    title = "A title",
                ),
            ),
        )
        storage.deleteAll()

        val dao = database.dao()
        assertTrue(dao.listJurisdictions().isEmpty())
        assertTrue(dao.listInterests().isEmpty())
        assertTrue(dao.listSourceArtifacts().isEmpty())
        assertTrue(dao.listAgendaItems().isEmpty())
        assertTrue(database.fetchEventDao().listForSource("examplesource").isEmpty())
    }
}
