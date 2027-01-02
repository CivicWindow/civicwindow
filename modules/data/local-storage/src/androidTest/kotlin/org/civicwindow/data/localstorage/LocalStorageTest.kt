package org.civicwindow.data.localstorage

import android.content.Context
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.flow.onEach
import kotlinx.coroutines.flow.take
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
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
    fun jurisdictionIsStoredAndReadBack() = runBlocking {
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
    fun chosenPlacesAreStoredOnceAndReadBack() = runBlocking {
        val town = Jurisdiction(name = "Sample Town", kind = "city")
        val city = Jurisdiction(name = "Example City", kind = "city")
        storage.choosePlace(town)
        storage.choosePlace(city)
        storage.choosePlace(city.copy(kind = null))
        assertEquals(listOf(city, town), storage.listChosenPlaces())
    }

    @Test
    fun aRecordStoredFirstDoesNotChangeTheChoice() = runBlocking {
        storage.storeRecord(
            StoredRecord(
                municipality = "Example City",
                sourceId = "559",
                sourceLink = "https://example.invalid/api/matters/559",
                retrievedAt = "2026-12-01T10:00:00Z"
            )
        )
        assertTrue(storage.listChosenPlaces().isEmpty())
        val city = Jurisdiction(name = "Example City", kind = "city")
        storage.choosePlace(city)
        assertEquals(listOf(city), storage.listChosenPlaces())
        assertEquals(listOf(Jurisdiction("Example City")), storage.listJurisdictions())
    }

    @Test
    fun interestIsStoredAndReadBack() = runBlocking {
        val id = storage.storeInterest(Interest(kind = "topic", text = "bus routes"))
        assertEquals(listOf(StoredInterest(id, "topic", "bus routes")), storage.listInterests())
    }

    @Test
    fun interestIsChangedAndKeepsItsId() = runBlocking {
        val id = storage.storeInterest(Interest(kind = "topic", text = "bus routes"))
        val other = storage.storeInterest(Interest(kind = "topic", text = "bus routes"))
        assertTrue(storage.changeInterest(id, Interest(kind = "project", text = "new library")))
        val expected = listOf(
            StoredInterest(id, "project", "new library"),
            StoredInterest(other, "topic", "bus routes")
        )
        assertEquals(expected, storage.listInterests())
    }

    @Test
    fun interestIsRemovedAndNoOther() = runBlocking {
        val id = storage.storeInterest(Interest(kind = "topic", text = "bus routes"))
        val other = storage.storeInterest(Interest(kind = "topic", text = "bus routes"))
        assertTrue(storage.removeInterest(id))
        assertFalse(storage.removeInterest(id))
        assertEquals(listOf(other), storage.listInterests().map { it.id })
    }

    // Without AUTOINCREMENT, SQLite would give the number of the last row again.
    @Test
    fun interestIdIsNotUsedAgain() = runBlocking {
        val removed = storage.storeInterest(Interest(kind = "topic", text = "bus routes"))
        storage.removeInterest(removed)
        val deleted = storage.storeInterest(Interest(kind = "topic", text = "bus routes"))
        storage.deleteAll()
        val last = storage.storeInterest(Interest(kind = "topic", text = "bus routes"))
        assertEquals(3, setOf(removed, deleted, last).size)
    }

    @Test
    fun recordWithFourRequiredFieldsIsStoredAndReadBack() = runBlocking {
        val record = StoredRecord(
            municipality = "Example City",
            sourceId = "556",
            sourceLink = "https://example.invalid/api/matters/556",
            retrievedAt = "2026-12-01T10:00:00Z"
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
            text = "Some text"
        )
        storage.storeRecord(record)
        assertEquals(listOf(record), storage.listRecords())
    }

    @Test
    fun deleteAllLeavesEveryTableEmpty() = runBlocking {
        storage.choosePlace(Jurisdiction(name = "Example City"))
        storage.storeJurisdiction(Jurisdiction(name = "Example City"))
        storage.storeInterest(Interest(kind = "topic", text = "bus routes"))
        storage.storeRetrieval(
            FetchEvent(
                sourceKey = "examplesource",
                finishedAt = "2026-12-01T10:00:00Z",
                outcome = RetrievalOutcome.SUCCESS,
                recordCount = 1
            ),
            listOf(
                StoredRecord(
                    municipality = "Example City",
                    sourceId = "558",
                    sourceLink = "https://example.invalid/api/matters/558",
                    retrievedAt = "2026-12-01T10:00:00Z",
                    title = "A title"
                )
            )
        )
        storage.deleteAll()

        val dao = database.dao()
        assertTrue(dao.listJurisdictions().isEmpty())
        assertTrue(dao.listInterests().isEmpty())
        assertTrue(dao.listSourceArtifacts().isEmpty())
        assertTrue(dao.listAgendaItems().isEmpty())
        assertTrue(database.fetchEventDao().listForSource("examplesource").isEmpty())
        assertTrue(dao.listChosenPlaces().isEmpty())
    }

    // The other tests use a database in memory. This one uses the app's file name, in the test
    // package's own folder, and deletes that file before and after.
    @Test
    fun aStoredJurisdictionIsThereAfterTheFileIsOpenedAgain() = runBlocking {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val city = Jurisdiction(name = "Example City", kind = "municipal")
        context.deleteDatabase(LocalDatabase.FILE_NAME)
        try {
            openLocalStorage(context).use {
                it.storage.storeJurisdiction(city)
                it.storage.choosePlace(city)
            }
            openLocalStorage(context).use {
                assertEquals(listOf(city), it.storage.listJurisdictions())
                assertEquals(listOf(city), it.storage.listChosenPlaces())
            }
        } finally {
            context.deleteDatabase(LocalDatabase.FILE_NAME)
        }
    }

    // The event is stored while the flow is being collected, so the second value can only come
    // from the database's own notice of the write.
    @Test
    fun aNewEventGivesANewValue() = runBlocking {
        val log: RetrievalLog =
            RoomLocalStorage(database.dao(), database.filterDao(), database.fetchEventDao())
        val event = FetchEvent(
            sourceKey = "examplesource",
            finishedAt = "2026-12-01T10:00:00Z",
            outcome = RetrievalOutcome.EMPTY_SUCCESS
        )
        var stored: Long? = null
        val seen = withTimeout(10_000) {
            log.newestEvent()
                .onEach { if (it == null) stored = log.recordOutcome(event) }
                .take(2)
                .toList()
        }
        assertEquals(listOf(null, stored), seen)
    }
}
