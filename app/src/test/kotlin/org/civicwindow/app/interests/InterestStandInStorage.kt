package org.civicwindow.app.interests

import org.civicwindow.app.storeddata.StandInLocalStorage
import org.civicwindow.data.localstorage.Interest
import org.civicwindow.data.localstorage.LocalStorage
import org.civicwindow.data.localstorage.StoredInterest

/**
 * Stands in for Data's storage in these tests: it holds the interests in memory and opens no
 * database. It checks no rule of an interest. Every other call goes to [StandInLocalStorage], so
 * `deleteAll` leaves these interests in place. A pass with it shows nothing about the storage
 * itself.
 */
class InterestStandInStorage : LocalStorage by StandInLocalStorage() {
    private val stored = LinkedHashMap<String, StoredInterest>()
    private var given = 0

    /** The interests in place, oldest first. Reading them counts no call. */
    val held: List<StoredInterest>
        get() = stored.values.toList()

    /** The number of calls of the four interest functions. */
    var calls = 0
        private set

    /** What each of the four interest functions throws, if one is set. */
    var failure: Exception? = null

    /** Puts an interest in place without a call, with any word for its kind, and gives its id. */
    fun put(kind: String, text: String): String {
        given++
        val id = "made-up-$given"
        stored[id] = StoredInterest(id, kind, text)
        return id
    }

    /** Stores the interest and gives it an id that no other one had. */
    override suspend fun storeInterest(interest: Interest): String {
        count()
        return put(interest.kind, interest.text)
    }

    /** Gives the interests, oldest first. */
    override suspend fun listInterests(): List<StoredInterest> {
        count()
        return held
    }

    /** Replaces the interest [id]; false when none has that id. */
    override suspend fun changeInterest(id: String, interest: Interest): Boolean {
        count()
        if (id !in stored) return false
        stored[id] = StoredInterest(id, interest.kind, interest.text)
        return true
    }

    /** Removes the interest [id]; false when none has that id. */
    override suspend fun removeInterest(id: String): Boolean {
        count()
        return stored.remove(id) != null
    }

    private fun count() {
        calls++
        failure?.let { throw it }
    }
}
