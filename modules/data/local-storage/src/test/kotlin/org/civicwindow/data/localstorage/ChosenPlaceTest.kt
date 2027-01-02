package org.civicwindow.data.localstorage

import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Test

// Host tests of the chosen places. Only the database is substituted: ListStorageDao stands in for
// the queries of LocalStorageDao, so the rules run in this module's own code. No SQL runs here.
// Every place is made up.

class ChosenPlaceTest {
    private val storage: LocalStorage = RoomLocalStorage(
        InterestStorageTest.ListStorageDao(),
        InterestStorageTest.UnusedFilterDao(),
        InterestStorageTest.UnusedFetchEventDao()
    )
    private val city = Jurisdiction("Example City", "city")
    private val state = Jurisdiction("Example State", "state")

    private suspend fun storeRecordOf(place: Jurisdiction) = storage.storeRecord(
        StoredRecord(
            municipality = place.name,
            sourceId = "1",
            sourceLink = "https://example.invalid/api/matters/1",
            retrievedAt = "2026-12-01T10:00:00Z"
        )
    )

    @Test
    fun `reads the chosen places back with name and kind`() = runTest {
        storage.choosePlace(state)
        storage.choosePlace(city)
        assertEquals(listOf(city, state), storage.listChosenPlaces())
    }

    @Test
    fun `choosing a place again changes nothing`() = runTest {
        storage.choosePlace(city)
        storage.choosePlace(city)
        storage.choosePlace(city.copy(kind = "another"))
        assertEquals(listOf(city), storage.listChosenPlaces())
    }

    @Test
    fun `keeps the kind handed over when a record came first`() = runTest {
        storeRecordOf(city)
        storage.choosePlace(city)
        assertEquals(listOf(city), storage.listChosenPlaces())
        assertEquals(listOf(Jurisdiction(city.name)), storage.listJurisdictions())
    }

    @Test
    fun `a stored record or jurisdiction is not a choice`() = runTest {
        storage.choosePlace(city)
        storeRecordOf(state)
        storage.storeJurisdiction(state)
        assertEquals(listOf(city), storage.listChosenPlaces())
    }
}
