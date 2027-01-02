package org.civicwindow.app.jurisdictions

import java.io.IOException
import kotlin.coroutines.CoroutineContext
import kotlin.coroutines.cancellation.CancellationException
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertIs
import kotlin.test.assertNull
import kotlin.test.assertTrue
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.test.runTest
import org.civicwindow.data.localstorage.PlaceKind as StoragePlaceKind
import org.civicwindow.data.localstorage.ZipLookup
import org.civicwindow.data.localstorage.ZipPlace as StorageZipPlace
import org.civicwindow.data.localstorage.ZipShare
import org.civicwindow.jurisdictions.Place
import org.civicwindow.jurisdictions.PlaceChoice
import org.civicwindow.jurisdictions.SUPPORTED_PLACES
import org.civicwindow.jurisdictions.ZipChoices
import org.civicwindow.jurisdictions.ZipMatcher
import org.civicwindow.jurisdictions.ZipPlace
import org.civicwindow.jurisdictions.ZipTexts
import org.civicwindow.jurisdictions.zipChoices
import org.junit.Test

private const val CODE = "11111"
private const val UNKNOWN_CODE = "33333"
private const val NOT_A_CODE = "made up"

/** The ZIP match on Data's lookup. The tests build a lookup with made-up codes and shares. */
class ZipLookupMatcherTest {
    private val lookup = ZipLookup(
        listOf(
            StorageZipPlace("texas", "Texas", StoragePlaceKind.STATE, "TX"),
            StorageZipPlace("austin-tx", "Austin", StoragePlaceKind.CITY, "TX")
        ),
        mapOf(CODE to listOf(ZipShare("texas", 1.0), ZipShare("austin-tx", 0.5)))
    )
    private val texts = ZipTexts("made-up limits", "made-up notice", listOf("made-up credit"))

    @Test
    fun `gives a partial city before a full state, each with its mark`() {
        val result = choices(CODE, ZipLookupMatcher(lookup))

        assertEquals(
            ZipChoices.Places(
                listOf(
                    ZipPlace(place("austin-tx"), partial = true),
                    ZipPlace(place("texas"), partial = false)
                )
            ),
            result
        )
        assertFalse(result.toString().contains(CODE))
    }

    @Test
    fun `gives no supported place for a code that the lookup does not hold`() {
        val result = choices(UNKNOWN_CODE, ZipLookupMatcher(lookup))

        assertEquals(ZipChoices.NoSupportedPlace, result)
        assertFalse(result.toString().contains(UNKNOWN_CODE))
    }

    @Test
    fun `says of a text that is no ZIP code that it is none`() {
        val result = choices(NOT_A_CODE, ZipLookupMatcher(lookup))

        assertEquals(ZipChoices.NotAZipCode, result)
        assertFalse(result.toString().contains(NOT_A_CODE))
    }

    @Test
    fun `cannot be used when the file does not hold together`() = runTest {
        assertUnusableAfter(IllegalArgumentException("lookup_unavailable"))
    }

    @Test
    fun `cannot be used when the file cannot be read`() = runTest {
        assertUnusableAfter(IOException("made up"))
    }

    @Test
    fun `passes on any other failure and a cancellation`() = runTest {
        val failure = assertFailsWith<IllegalStateException> {
            loadZipLookup { throw IllegalStateException("made up") }
        }

        assertEquals("made up", failure.message)
        assertFailsWith<CancellationException> {
            loadZipLookup { throw CancellationException("made up") }
        }
    }

    @Test
    fun `reads once and then matches without reading again`() = runTest {
        var reads = 0

        val loaded = loadZipLookup {
            reads++
            lookup to texts
        }

        assertEquals(texts, loaded.texts)
        assertIs<ZipChoices.Places>(choices(CODE, loaded.matcher))
        assertEquals(ZipChoices.NoSupportedPlace, choices(UNKNOWN_CODE, loaded.matcher))
        assertEquals(ZipChoices.NotAZipCode, choices(NOT_A_CODE, loaded.matcher))
        assertEquals(1, reads)
    }

    @Test
    fun `reads on the dispatcher it is given`() = runTest {
        val dispatcher = MarkingDispatcher()
        var readThere = false

        loadZipLookup(dispatcher) {
            readThere = dispatcher.running
            lookup to texts
        }

        assertTrue(readThere)
    }

    private suspend fun assertUnusableAfter(failure: Exception) {
        val loaded = loadZipLookup { throw failure }

        assertNull(loaded.texts)
        assertEquals(ZipChoices.LookupUnusable, choices(CODE, loaded.matcher))
        assertEquals(ZipChoices.LookupUnusable, choices(NOT_A_CODE, loaded.matcher))
        assertEquals(listOf(place("texas")), PlaceChoice(SUPPORTED_PLACES).choose("texas").chosen)
    }

    private fun choices(typed: String, matcher: ZipMatcher): ZipChoices =
        zipChoices(typed, SUPPORTED_PLACES, matcher)

    private fun place(key: String): Place = SUPPORTED_PLACES.first { it.key == key }
}

/** Runs each block at once, and says whether one of its blocks is running. */
private class MarkingDispatcher : CoroutineDispatcher() {
    /** True while a block of this dispatcher runs. */
    var running = false
        private set

    /** Runs [block] at once, on the caller's thread. */
    override fun dispatch(context: CoroutineContext, block: Runnable) {
        running = true
        try {
            block.run()
        } finally {
            running = false
        }
    }
}
