package org.civicwindow.app.interests

import kotlin.coroutines.cancellation.CancellationException
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertIs
import kotlin.test.assertNotEquals
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertSame
import kotlinx.coroutines.test.runTest
import org.civicwindow.data.localstorage.Interest as StorageInterest
import org.civicwindow.data.localstorage.InterestRefusedException
import org.civicwindow.data.localstorage.StoredInterest
import org.civicwindow.data.localstorage.validateInterest
import org.civicwindow.interests.Interest
import org.civicwindow.interests.InterestKind
import org.civicwindow.interests.InterestList
import org.civicwindow.interests.InterestResult
import org.civicwindow.interests.interestRefusal
import org.junit.Test

/**
 * The interest list on [StorageInterestStore], with [InterestStandInStorage] for Data's storage.
 */
class StorageInterestStoreTest {
    private val storage = InterestStandInStorage()
    private val list = InterestList(StorageInterestStore(storage))

    // One or more of each rule that refuses an interest.
    private val broken = listOf(
        "made-up kind" to "made-up text",
        "topic" to "",
        "topic" to "a".repeat(2049),
        "topic" to "\uD83D\uDE00".repeat(2049),
        "topic" to " made-up",
        "topic" to "made-up ",
        "topic" to "made  up",
        "topic" to "made\tup",
        "topic" to "made\u00A0up",
        "topic" to "made-up\uD800",
        "topic" to "\uDC00made-up"
    )

    @Test
    fun `adds, changes and deletes in the storage and lists its ids in its order`() = runTest {
        val first = added("topic", "made-up topic")
        val second = added("project", "made-up project")

        assertEquals(
            listOf(
                StoredInterest(first, "topic", "made-up topic"),
                StoredInterest(second, "project", "made-up project")
            ),
            storage.held
        )
        assertEquals(
            listOf(
                Interest(first, InterestKind.TOPIC, "made-up topic"),
                Interest(second, InterestKind.PROJECT, "made-up project")
            ),
            list.interests()
        )

        assertEquals(InterestResult.Done(first), list.change(first, "address", "made-up street"))
        assertEquals(InterestResult.Done(second), list.delete(second))

        assertEquals(listOf(StoredInterest(first, "address", "made-up street")), storage.held)
        assertEquals(
            listOf(Interest(first, InterestKind.ADDRESS, "made-up street")),
            list.interests()
        )
    }

    @Test
    fun `says not found for an unknown id and leaves the storage as it was`() = runTest {
        added("topic", "made-up topic")
        val before = storage.held

        assertEquals(InterestResult.NotFound, list.change("made-up-none", "topic", "made up"))
        assertEquals(InterestResult.NotFound, list.delete("made-up-none"))
        assertEquals(before, storage.held)
    }

    @Test
    fun `calls the storage for no interest that breaks a rule`() = runTest {
        for ((kind, text) in broken) {
            assertIs<InterestResult.Refused>(list.add(kind, text))
            assertIs<InterestResult.Refused>(list.change("made-up-1", kind, text))
        }
        assertEquals(0, storage.calls)
    }

    @Test
    fun `keeps two equal interests, each with an id of its own`() = runTest {
        val first = added("topic", "made-up topic")
        val second = added("topic", "made-up topic")

        assertNotEquals(first, second)
        assertEquals(listOf(first, second), list.interests().map { it.id })
    }

    @Test
    fun `writes each of the five kinds with its word and reads it back`() = runTest {
        val words = listOf("topic", "organization", "project", "address", "radius")

        for (word in words) {
            added(word, "made-up text")
        }

        assertEquals(words, storage.held.map { it.kind })
        assertEquals(InterestKind.entries.toList(), list.interests().map { it.kind })
    }

    @Test
    fun `gives no list, and quotes nothing, when a stored kind is unknown`() = runTest {
        added("topic", "made-up topic")
        storage.put("made-up-kind", "made-up secret")

        val failure = assertFailsWith<IllegalStateException> { list.interests() }

        val message = assertNotNull(failure.message)
        assertFalse(message.contains("made-up-kind"))
        assertFalse(message.contains("made-up secret"))
    }

    @Test
    fun `passes on a failure of each of the four calls unchanged`() = runTest {
        assertEveryCallThrows(IllegalStateException("made up"))
    }

    @Test
    fun `passes on a cancellation of each of the four calls`() = runTest {
        assertEveryCallThrows(CancellationException("made up"))
    }

    @Test
    fun `refuses the kinds and texts that the storage refuses, and no others`() {
        val passing = listOf(
            "topic" to "a",
            "topic" to "a".repeat(2048),
            "topic" to "\uD83D\uDE00".repeat(2048),
            "radius" to "made up"
        )

        for ((kind, text) in broken) {
            assertNotNull(interestRefusal(kind, text))
            assertFailsWith<InterestRefusedException> {
                validateInterest(StorageInterest(kind, text))
            }
        }
        for ((kind, text) in passing) {
            assertNull(interestRefusal(kind, text))
            validateInterest(StorageInterest(kind, text))
        }
    }

    private suspend fun added(kind: String, text: String): String =
        (list.add(kind, text) as InterestResult.Done).id

    private suspend fun assertEveryCallThrows(failure: Exception) {
        storage.failure = failure

        assertSame(failure, assertFailsWith<Exception> { list.interests() })
        assertSame(failure, assertFailsWith<Exception> { list.add("topic", "made-up topic") })
        assertSame(
            failure,
            assertFailsWith<Exception> { list.change("made-up-1", "topic", "made-up topic") }
        )
        assertSame(failure, assertFailsWith<Exception> { list.delete("made-up-1") })
        assertEquals(4, storage.calls)
    }
}
