package org.civicwindow.app.storeddata

import java.util.concurrent.atomic.AtomicReference
import kotlin.coroutines.cancellation.CancellationException
import org.civicwindow.data.localstorage.LocalStorage

/**
 * What stands behind screen 9: which kinds of data are stored, and delete-all in two steps, asked
 * for and then confirmed. It logs nothing.
 *
 * @param storage Data's local storage.
 */
class StoredDataControl(private val storage: LocalStorage) {
    private val step = AtomicReference(Step.IDLE)

    /** Reads which kinds are stored. */
    suspend fun stored(): StoredData {
        val kinds = readKinds() ?: return StoredData.Unreadable
        return if (kinds.isEmpty()) StoredData.NothingStored else StoredData.Kinds(kinds)
    }

    /**
     * Asks for the deletion of everything and returns whether a question now stands: `false` while
     * a deletion runs.
     */
    fun ask(): Boolean = step.compareAndSet(Step.IDLE, Step.ASKED) || step.get() == Step.ASKED

    /** Takes a standing question back. It changes nothing else. */
    fun leave() {
        step.compareAndSet(Step.ASKED, Step.IDLE)
    }

    /**
     * Deletes everything if a question stands, and reads the storage again.
     *
     * The check sees the three kinds of [StoredKind] only. Retrievals, vectors and the word search
     * can't be read through [LocalStorage], and its `deleteAll` promises them too.
     *
     * @throws CancellationException if the coroutine is cancelled, which is not a failure.
     */
    suspend fun confirm(): DeletionResult {
        if (!step.compareAndSet(Step.ASKED, Step.DELETING)) return DeletionResult.NotAsked
        return try {
            deleteAndCheck()
        } finally {
            step.set(Step.IDLE)
        }
    }

    private suspend fun deleteAndCheck(): DeletionResult {
        try {
            storage.deleteAll()
        } catch (cancellation: CancellationException) {
            throw cancellation
        } catch (failure: Exception) {
            return DeletionResult.Failed
        }
        val left = readKinds() ?: return DeletionResult.NotChecked
        return if (left.isEmpty()) DeletionResult.Deleted else DeletionResult.SomethingLeft(left)
    }

    /** Returns the kinds of which something is stored, or null if a list call fails. */
    private suspend fun readKinds(): Set<StoredKind>? = try {
        buildSet {
            if (storage.listInterests().isNotEmpty()) add(StoredKind.INTERESTS)
            if (storage.listJurisdictions().isNotEmpty()) add(StoredKind.JURISDICTIONS)
            if (storage.listRecords().isNotEmpty()) add(StoredKind.RECORDS)
        }
    } catch (cancellation: CancellationException) {
        throw cancellation
    } catch (failure: Exception) {
        null
    }

    private enum class Step {
        IDLE,
        ASKED,
        DELETING
    }
}
