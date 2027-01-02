package org.civicwindow.app.interests

import org.civicwindow.data.localstorage.Interest as StorageInterest
import org.civicwindow.data.localstorage.LocalStorage
import org.civicwindow.interests.Interest
import org.civicwindow.interests.InterestKind
import org.civicwindow.interests.InterestStore

/**
 * Fulfils the interest list's [InterestStore] with the calls of Data's [LocalStorage]. It keeps no
 * interest itself, opens no database and writes no log. It catches nothing, so an error of the
 * storage and a cancelled coroutine go on unchanged.
 *
 * [LocalStorage] refuses an interest that breaks a rule, with `InterestRefusedException`. Through
 * [org.civicwindow.interests.InterestList] none is expected, as its rules refuse what the storage
 * refuses; a caller who uses this class directly can get it.
 *
 * @param storage Data's local storage.
 */
class StorageInterestStore(private val storage: LocalStorage) : InterestStore {
    /**
     * Gives the stored interests with their ids, in the storage's order.
     *
     * @throws IllegalStateException if one has a kind that [InterestKind] does not hold; then no
     * list is given.
     */
    override suspend fun list(): List<Interest> = storage.listInterests().map {
        Interest(it.id, kindOf(it.kind), it.text)
    }

    /** Stores a new interest and gives the id the storage gave it. */
    override suspend fun add(kind: InterestKind, text: String): String =
        storage.storeInterest(StorageInterest(kind.wireName, text))

    /** Replaces the kind and text of the interest [id]; false when no interest has that id. */
    override suspend fun change(id: String, kind: InterestKind, text: String): Boolean =
        storage.changeInterest(id, StorageInterest(kind.wireName, text))

    /** Removes the interest [id]; false when no interest has that id. */
    override suspend fun remove(id: String): Boolean = storage.removeInterest(id)

    // The message is fixed: it holds neither the text nor the stored word for the kind.
    private fun kindOf(wireName: String): InterestKind =
        checkNotNull(InterestKind.entries.find { it.wireName == wireName }) {
            "A stored interest has a kind that the app does not know."
        }
}
