package org.civicwindow.app.storeddata

import kotlin.coroutines.cancellation.CancellationException
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertTrue
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.async
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.yield
import org.civicwindow.data.localstorage.Interest
import org.civicwindow.data.localstorage.Jurisdiction
import org.civicwindow.data.localstorage.StoredRecord
import org.junit.Test

private const val MARKER = "made-up-marker"

/** The stored kinds and delete-all. The tests use [StandInLocalStorage] for Data's storage. */
class StoredDataControlTest {
    private val everyKind = StoredKind.entries.toSet()

    @Test
    fun `says that nothing is stored when the storage is empty`() = runTest {
        val control = StoredDataControl(StandInLocalStorage())

        assertEquals(StoredData.NothingStored, control.stored())
    }

    @Test
    fun `lists each kind that is stored alone, and all three together`() = runTest {
        val interest = Interest("topic", "made-up topic")
        val place = Jurisdiction("made-up place")
        val alone = mapOf(
            StoredKind.INTERESTS to StandInLocalStorage(interests = listOf(interest)),
            StoredKind.JURISDICTIONS to StandInLocalStorage(jurisdictions = listOf(place)),
            StoredKind.RECORDS to StandInLocalStorage(records = listOf(record("made-up text")))
        )

        for ((kind, storage) in alone) {
            assertEquals(StoredData.Kinds(setOf(kind)), StoredDataControl(storage).stored())
        }
        assertEquals(StoredData.Kinds(everyKind), StoredDataControl(filled()).stored())
    }

    @Test
    fun `says that the storage is unreadable when any list call fails`() = runTest {
        for (kind in StoredKind.entries) {
            val storage = filled()
            storage.listFailures[kind] = IllegalStateException("made up")

            assertEquals(StoredData.Unreadable, StoredDataControl(storage).stored())
        }
    }

    @Test
    fun `calls nothing when nobody asked before the confirmation`() = runTest {
        val storage = filled()

        assertEquals(DeletionResult.NotAsked, StoredDataControl(storage).confirm())
        assertEquals(0, storage.deleteCalls)
        assertEquals(0, storage.listCalls)
    }

    @Test
    fun `deletes nothing after the question is left`() = runTest {
        val storage = filled()
        val control = StoredDataControl(storage)

        control.ask()
        control.leave()

        assertEquals(DeletionResult.NotAsked, control.confirm())
        assertEquals(0, storage.deleteCalls)
        assertEquals(StoredData.Kinds(everyKind), control.stored())
    }

    @Test
    fun `deletes everything once when asked and then confirmed`() = runTest {
        val storage = filled()
        val control = StoredDataControl(storage)

        assertTrue(control.ask())
        assertTrue(control.ask())
        assertEquals(DeletionResult.Deleted, control.confirm())
        assertEquals(1, storage.deleteCalls)
        assertEquals(StoredData.NothingStored, control.stored())
    }

    @Test
    fun `deletes once when a second confirmation follows the first`() = runTest {
        val storage = filled()
        val control = StoredDataControl(storage)
        control.ask()

        assertEquals(DeletionResult.Deleted, control.confirm())
        assertEquals(DeletionResult.NotAsked, control.confirm())
        assertEquals(1, storage.deleteCalls)
    }

    /** Checks that nothing is asked, taken back or deleted again while a deletion runs. */
    @Test
    fun `deletes nothing when a second confirmation comes while the first runs`() = runTest {
        val storage = filled()
        val gate = CompletableDeferred<Unit>()
        storage.gate = gate
        val control = StoredDataControl(storage)
        control.ask()
        val first = async { control.confirm() }
        yield()

        assertEquals(1, storage.deleteCalls)
        assertEquals(DeletionResult.NotAsked, control.confirm())
        assertFalse(control.ask())
        control.leave()
        assertFalse(control.ask())

        gate.complete(Unit)
        assertEquals(DeletionResult.Deleted, first.await())
        assertEquals(1, storage.deleteCalls)
        assertTrue(control.ask())
    }

    @Test
    fun `says that the deletion failed and runs it again only when asked again`() = runTest {
        val storage = filled()
        storage.deleteFailure = IllegalStateException("made up")
        val control = StoredDataControl(storage)
        control.ask()

        assertEquals(DeletionResult.Failed, control.confirm())
        assertEquals(DeletionResult.NotAsked, control.confirm())
        assertTrue(control.ask())
        assertEquals(DeletionResult.Failed, control.confirm())
        assertEquals(2, storage.deleteCalls)
    }

    @Test
    fun `names each kind that is still there after the deletion`() = runTest {
        for (kind in StoredKind.entries) {
            val storage = filled()
            storage.kept = setOf(kind)
            val control = StoredDataControl(storage)
            control.ask()

            assertEquals(DeletionResult.SomethingLeft(setOf(kind)), control.confirm())
            assertEquals(DeletionResult.NotAsked, control.confirm())
            assertEquals(1, storage.deleteCalls)
        }
    }

    @Test
    fun `never says deleted when the reading after the deletion fails`() = runTest {
        for (kind in StoredKind.entries) {
            val storage = filled()
            storage.listFailures[kind] = IllegalStateException("made up")
            val control = StoredDataControl(storage)
            control.ask()

            assertEquals(DeletionResult.NotChecked, control.confirm())
            assertEquals(DeletionResult.NotAsked, control.confirm())
            assertEquals(1, storage.deleteCalls)
            assertTrue(control.ask())
        }
    }

    @Test
    fun `passes on a cancellation of the deletion instead of calling it a failure`() = runTest {
        val storage = filled()
        storage.deleteFailure = CancellationException("made up")
        val control = StoredDataControl(storage)
        control.ask()

        assertFailsWith<CancellationException> { control.confirm() }
        assertEquals(DeletionResult.NotAsked, control.confirm())
        assertEquals(1, storage.deleteCalls)
        assertTrue(control.ask())
    }

    @Test
    fun `passes on a cancellation of a list call before and after the deletion`() = runTest {
        for (kind in StoredKind.entries) {
            val storage = filled()
            storage.listFailures[kind] = CancellationException("made up")
            val control = StoredDataControl(storage)

            assertFailsWith<CancellationException> { control.stored() }
            control.ask()
            assertFailsWith<CancellationException> { control.confirm() }
            assertEquals(DeletionResult.NotAsked, control.confirm())
            assertEquals(1, storage.deleteCalls)
            assertTrue(control.ask())
        }
    }

    @Test
    fun `keeps anything read or thrown out of every result`() = runTest {
        val storage = filled(MARKER)
        val control = StoredDataControl(storage)
        val results = mutableListOf<Any>()

        results.add(control.stored())
        results.add(control.confirm())
        storage.deleteFailure = IllegalStateException(MARKER)
        control.ask()
        results.add(control.confirm())
        storage.listFailures[StoredKind.RECORDS] = IllegalStateException(MARKER)
        results.add(control.stored())
        storage.deleteFailure = null
        storage.kept = everyKind
        control.ask()
        results.add(control.confirm())
        storage.listFailures.clear()
        control.ask()
        results.add(control.confirm())
        storage.kept = emptySet()
        control.ask()
        results.add(control.confirm())
        results.add(control.stored())

        val expected = listOf(
            StoredData.Kinds(everyKind),
            DeletionResult.NotAsked,
            DeletionResult.Failed,
            StoredData.Unreadable,
            DeletionResult.NotChecked,
            DeletionResult.SomethingLeft(everyKind),
            DeletionResult.Deleted,
            StoredData.NothingStored
        )
        assertEquals<List<Any>>(expected, results)
        assertTrue(results.none { it.toString().contains(MARKER) })
    }

    private fun filled(text: String = "made-up text"): StandInLocalStorage = StandInLocalStorage(
        interests = listOf(Interest("topic", text)),
        jurisdictions = listOf(Jurisdiction(text)),
        records = listOf(record(text))
    )

    private fun record(text: String): StoredRecord = StoredRecord(
        municipality = text,
        sourceId = "made-up-source",
        sourceLink = "https://example.invalid/$text",
        retrievedAt = "2027-01-01T00:00:00Z",
        title = text,
        text = text
    )
}
