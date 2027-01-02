package org.civicwindow.interests

import java.io.File
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

// The interest list and its rules, on a store in memory that stands in for Data's storage
// (InterestStoreStandIn). No database runs here, and every text is made up.

private const val EXAMPLES = "../../../contracts/src/test/resources/interest_profile_examples.tsv"

// U+1F68C, one code point of two UTF-16 units.
private const val OUTSIDE_BMP = "\uD83D\uDE8C"

class InterestListTest {
    private val store = InterestStoreStandIn()
    private val list = InterestList(store)

    // One case or two for each rule of section 2 of the interest profile contract.
    private val refusedCases = listOf(
        Triple("person", "Bus routes", InterestRefusal.UNKNOWN_KIND),
        Triple("Topic", "Bus routes", InterestRefusal.UNKNOWN_KIND),
        Triple("topic", "", InterestRefusal.EMPTY_TEXT),
        Triple("topic", "a".repeat(2049), InterestRefusal.TEXT_TOO_LONG),
        Triple("topic", OUTSIDE_BMP.repeat(2049), InterestRefusal.TEXT_TOO_LONG),
        Triple("topic", " Bus routes", InterestRefusal.SPACE_AT_AN_END),
        Triple("topic", "Bus routes ", InterestRefusal.SPACE_AT_AN_END),
        Triple("topic", "Bus  routes", InterestRefusal.TWO_SPACES),
        Triple("topic", "Bus\troutes", InterestRefusal.OTHER_WHITESPACE),
        Triple("topic", "Bus\nroutes", InterestRefusal.OTHER_WHITESPACE),
        Triple("topic", "Bus\u00A0routes", InterestRefusal.OTHER_WHITESPACE),
        Triple("topic", "Bus \uD800", InterestRefusal.UNPAIRED_SURROGATE),
        Triple("topic", "\uDC00 bus", InterestRefusal.UNPAIRED_SURROGATE),
        Triple("topic", "Bus \uDC00\uD800", InterestRefusal.UNPAIRED_SURROGATE)
    )

    private suspend fun added(kind: String, text: String): String =
        (list.add(kind, text) as InterestResult.Done).id

    @Test
    fun `adds and lists the five examples of the contract`() = runTest {
        val examples = File(EXAMPLES).readLines()
            .filterNot { it.isEmpty() || it.startsWith("#") }
            .map { it.split('\t') }
            .map { (_, kind, text) -> kind to text }
        assertEquals(5, examples.size)

        val ids = examples.map { (kind, text) -> added(kind, text) }

        val listed = list.interests()
        assertEquals(ids, listed.map { it.id })
        assertEquals(examples, listed.map { it.kind.wireName to it.text })
    }

    @Test
    fun `refuses each broken rule with its reason and calls no store function`() = runTest {
        added("topic", "Bus timetables")
        val before = list.interests()
        val calls = store.calls

        for ((kind, text, reason) in refusedCases) {
            assertEquals(InterestResult.Refused(reason), list.add(kind, text))
        }

        assertEquals(calls, store.calls)
        assertEquals(before, list.interests())
    }

    @Test
    fun `gives the first broken rule in the order of the reasons`() {
        assertEquals(InterestRefusal.UNKNOWN_KIND, interestRefusal("person", ""))
        val tooLong = " " + "a".repeat(2048)
        assertEquals(InterestRefusal.TEXT_TOO_LONG, interestRefusal("topic", tooLong))
        assertEquals(InterestRefusal.SPACE_AT_AN_END, interestRefusal("topic", " a  b\tc"))
        assertEquals(InterestRefusal.TWO_SPACES, interestRefusal("topic", "a  b\tc"))
        assertEquals(InterestRefusal.OTHER_WHITESPACE, interestRefusal("topic", "a\tb \uD800"))
    }

    @Test
    fun `accepts 2048 code points, also outside the BMP`() = runTest {
        val plain = "a".repeat(2048)
        val outside = OUTSIDE_BMP.repeat(2048)

        added("topic", plain)
        added("topic", outside)

        assertEquals(listOf(plain, outside), list.interests().map { it.text })
    }

    @Test
    fun `keeps two interests with the same kind and text, each with its own id`() = runTest {
        val first = added("project", "Sample Creek Library renovation")
        val second = added("project", "Sample Creek Library renovation")

        assertNotEquals(first, second)
        assertEquals(listOf(first, second), list.interests().map { it.id })
    }

    @Test
    fun `changes an interest of each kind and keeps its id`() = runTest {
        val kinds = InterestKind.entries
        for (kind in kinds) {
            val id = added(kind.wireName, "Sample ${kind.wireName}")
            val next = kinds[(kind.ordinal + 1) % kinds.size]

            val result = list.change(id, next.wireName, "Changed $id")

            assertEquals(InterestResult.Done(id), result)
            assertEquals(Interest(id, next, "Changed $id"), list.interests().last())
        }
        assertEquals(kinds.size, list.interests().size)
    }

    @Test
    fun `deletes that one interest only, for each kind`() = runTest {
        val ids = InterestKind.entries.map { added(it.wireName, "Sample ${it.wireName}") }
        val left = ids.toMutableList()

        for (id in ids) {
            assertEquals(InterestResult.Done(id), list.delete(id))
            left.remove(id)
            assertEquals(left, list.interests().map { it.id })
        }
    }

    @Test
    fun `gives NotFound for an unknown id and leaves the list as it was`() = runTest {
        added("topic", "Bus timetables")
        val removed = added("topic", "Park hours")
        list.delete(removed)
        val before = list.interests()

        for (id in listOf("stand-in-99", removed)) {
            assertEquals(InterestResult.NotFound, list.change(id, "topic", "Other text"))
            assertEquals(InterestResult.NotFound, list.delete(id))
        }

        assertEquals(before, list.interests())
    }

    @Test
    fun `leaves an interest as it was when a change is refused`() = runTest {
        val id = added("topic", "Bus timetables")
        val before = list.interests()
        val calls = store.calls

        for ((kind, text, reason) in refusedCases) {
            assertEquals(InterestResult.Refused(reason), list.change(id, kind, text))
        }
        // The rules come first, so an unknown id is not looked up either.
        val unknown = list.change("stand-in-99", "topic", "")

        assertEquals(InterestResult.Refused(InterestRefusal.EMPTY_TEXT), unknown)
        assertEquals(calls, store.calls)
        assertEquals(before, list.interests())
    }

    @Test
    fun `holds no part of the text in a refusal or in the string of an interest`() = runTest {
        val marker = "zzqmarker"
        val broken = listOf(
            "topic" to " $marker",
            "topic" to "$marker ",
            "topic" to "$marker  $marker",
            "topic" to "$marker\t",
            "topic" to marker.repeat(300),
            "topic" to "$marker\uD800",
            "person" to marker
        )

        for ((kind, text) in broken) {
            val result = list.add(kind, text)
            assertTrue(result is InterestResult.Refused)
            assertFalse(result.toString().contains(marker))
        }

        added("topic", marker)
        assertFalse(list.interests().single().toString().contains(marker))
    }
}
