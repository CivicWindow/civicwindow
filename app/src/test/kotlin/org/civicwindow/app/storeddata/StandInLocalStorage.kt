package org.civicwindow.app.storeddata

import kotlinx.coroutines.CompletableDeferred
import org.civicwindow.data.localstorage.FetchEvent
import org.civicwindow.data.localstorage.Interest
import org.civicwindow.data.localstorage.Jurisdiction
import org.civicwindow.data.localstorage.LocalStorage
import org.civicwindow.data.localstorage.RecordFilter
import org.civicwindow.data.localstorage.StoredInterest
import org.civicwindow.data.localstorage.StoredRecord

private const val NOT_USED = "These tests don't use this call."

/**
 * A stand-in for Data's storage, used in its place by the unit tests: it holds three lists in
 * memory and opens no database. A pass with it shows nothing about the storage itself.
 */
class StandInLocalStorage(
    interests: List<Interest> = emptyList(),
    jurisdictions: List<Jurisdiction> = emptyList(),
    records: List<StoredRecord> = emptyList()
) : LocalStorage {
    private val storedInterests = interests
        .mapIndexed { index, interest ->
            StoredInterest("made-up-${index + 1}", interest.kind, interest.text)
        }
        .toMutableList()
    private val storedJurisdictions = jurisdictions.toMutableList()
    private val storedRecords = records.toMutableList()

    /** The exception that the list call of a kind throws. */
    val listFailures = mutableMapOf<StoredKind, Exception>()

    /** The exception that `deleteAll` throws, if one is set. */
    var deleteFailure: Exception? = null

    /** The kinds that `deleteAll` leaves in place. */
    var kept: Set<StoredKind> = emptySet()

    /** If one is set, `deleteAll` waits until the test completes it. */
    var gate: CompletableDeferred<Unit>? = null

    /** The number of list calls. */
    var listCalls = 0
        private set

    /** The number of `deleteAll` calls. */
    var deleteCalls = 0
        private set

    /** Returns the stored interests, or throws the exception set for them. */
    override suspend fun listInterests(): List<StoredInterest> =
        list(StoredKind.INTERESTS, storedInterests)

    /** Returns the stored places, or throws the exception set for them. */
    override suspend fun listJurisdictions(): List<Jurisdiction> =
        list(StoredKind.JURISDICTIONS, storedJurisdictions)

    /** Returns the stored records, or throws the exception set for them. */
    override suspend fun listRecords(): List<StoredRecord> = list(StoredKind.RECORDS, storedRecords)

    /** Waits at [gate], then throws [deleteFailure] or empties the lists that aren't [kept]. */
    override suspend fun deleteAll() {
        deleteCalls++
        gate?.await()
        deleteFailure?.let { throw it }
        if (StoredKind.INTERESTS !in kept) storedInterests.clear()
        if (StoredKind.JURISDICTIONS !in kept) storedJurisdictions.clear()
        if (StoredKind.RECORDS !in kept) storedRecords.clear()
    }

    /** Raises an error: the tests don't use this call. */
    override suspend fun storeJurisdiction(jurisdiction: Jurisdiction) {
        error(NOT_USED)
    }

    /** Raises an error: the tests don't use this call. */
    override suspend fun choosePlace(place: Jurisdiction) {
        error(NOT_USED)
    }

    /** Raises an error: the tests don't use this call. */
    override suspend fun listChosenPlaces(): List<Jurisdiction> {
        error(NOT_USED)
    }

    /** Raises an error: the tests don't use this call. */
    override suspend fun storeInterest(interest: Interest): String {
        error(NOT_USED)
    }

    /** Raises an error: the tests don't use this call. */
    override suspend fun changeInterest(id: String, interest: Interest): Boolean {
        error(NOT_USED)
    }

    /** Raises an error: the tests don't use this call. */
    override suspend fun removeInterest(id: String): Boolean {
        error(NOT_USED)
    }

    /** Raises an error: the tests don't use this call. */
    override suspend fun storeRecord(record: StoredRecord) {
        error(NOT_USED)
    }

    /** Raises an error: the tests don't use this call. */
    override suspend fun storeRetrieval(event: FetchEvent, records: List<StoredRecord>): Long {
        error(NOT_USED)
    }

    /** Raises an error: the tests don't use this call. */
    override suspend fun filterRecords(filter: RecordFilter): List<StoredRecord> {
        error(NOT_USED)
    }

    private fun <T> list(kind: StoredKind, items: List<T>): List<T> {
        listCalls++
        listFailures[kind]?.let { throw it }
        return items.toList()
    }
}
