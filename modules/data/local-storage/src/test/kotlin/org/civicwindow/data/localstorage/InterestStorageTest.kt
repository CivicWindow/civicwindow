package org.civicwindow.data.localstorage

import java.io.File
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

private const val EXAMPLES = "../../../contracts/src/test/resources/interest_profile_examples.tsv"

// Host tests of the interest calls. Only the database is substituted: ListStorageDao stands in
// for the queries of LocalStorageDao, so the rules, the identifier and the answers run in this
// module's own code. No SQL runs here. That the database never gives an identifier twice is for
// the device test, LocalStorageTest. Every interest is made up.

class InterestStorageTest {
    private val storage: LocalStorage =
        RoomLocalStorage(ListStorageDao(), UnusedFilterDao(), UnusedFetchEventDao())
    private val buses = Interest("topic", "Changes to bus routes")
    private val library = Interest("project", "Sample Creek Library renovation")

    private val broken = listOf(
        Interest("hobby", "Changes to bus routes") to InterestRule.UNKNOWN_KIND,
        Interest("Topic", "Changes to bus routes") to InterestRule.UNKNOWN_KIND,
        Interest("topic", "") to InterestRule.TEXT_EMPTY,
        Interest("topic", "a".repeat(2049)) to InterestRule.TEXT_TOO_LONG,
        Interest("topic", "bus \uD83D") to InterestRule.TEXT_UNPAIRED_SURROGATE,
        Interest("topic", "\uDE8C bus") to InterestRule.TEXT_UNPAIRED_SURROGATE,
        Interest("topic", "bus\troutes") to InterestRule.TEXT_OTHER_WHITESPACE,
        Interest("topic", "bus\u00A0routes") to InterestRule.TEXT_OTHER_WHITESPACE,
        Interest("topic", " bus routes") to InterestRule.TEXT_SPACE_AT_AN_END,
        Interest("topic", "bus routes ") to InterestRule.TEXT_SPACE_AT_AN_END,
        Interest("topic", "bus  routes") to InterestRule.TEXT_TWO_SPACES_TOGETHER
    )

    @Test
    fun `reads a stored interest back with its id`() = runTest {
        val id = storage.storeInterest(buses)
        assertEquals(listOf(StoredInterest(id, buses.kind, buses.text)), storage.listInterests())
        assertTrue("id: $id", id.isNotEmpty() && id.none { it.isWhitespace() })
    }

    @Test
    fun `gives two equal interests two ids`() = runTest {
        val ids = listOf(storage.storeInterest(buses), storage.storeInterest(buses))
        assertEquals(ids, storage.listInterests().map { it.id })
        assertEquals(2, ids.toSet().size)
    }

    @Test
    fun `changes one interest and keeps its id`() = runTest {
        val id = storage.storeInterest(buses)
        val other = storage.storeInterest(buses)
        assertTrue(storage.changeInterest(id, library))
        val expected = listOf(
            StoredInterest(id, library.kind, library.text),
            StoredInterest(other, buses.kind, buses.text)
        )
        assertEquals(expected, storage.listInterests())
    }

    @Test
    fun `removes one interest and no other`() = runTest {
        val id = storage.storeInterest(buses)
        val other = storage.storeInterest(buses)
        assertTrue(storage.removeInterest(id))
        assertEquals(listOf(other), storage.listInterests().map { it.id })
        assertFalse(storage.removeInterest(id))
        assertFalse(storage.changeInterest(id, library))
    }

    @Test
    fun `changes nothing for an id that is not stored`() = runTest {
        val id = storage.storeInterest(buses)
        val before = storage.listInterests()
        // A zero or a plus in front reads as the stored number, but is not the id given out.
        for (unknown in listOf("99", "", "x", "0$id", "+$id", " $id")) {
            assertFalse("change '$unknown'", storage.changeInterest(unknown, library))
            assertFalse("remove '$unknown'", storage.removeInterest(unknown))
        }
        assertEquals(before, storage.listInterests())
    }

    @Test
    fun `refuses a broken interest and names only the rule`() = runTest {
        val id = storage.storeInterest(buses)
        val before = storage.listInterests()
        for ((interest, rule) in broken) {
            val stored = runCatching { storage.storeInterest(interest) }.exceptionOrNull()
            val changed = runCatching { storage.changeInterest(id, interest) }.exceptionOrNull()
            for (failure in listOf(stored, changed)) {
                assertEquals(rule, (failure as? InterestRefusedException)?.rule)
                assertEquals(rule.name, failure?.message)
            }
        }
        assertEquals(before, storage.listInterests())
        assertEquals(InterestRule.entries.toSet(), broken.map { it.second }.toSet())
    }

    // Each of these characters is two Chars, so a count of Chars would refuse the text.
    @Test
    fun `counts the length in code points`() = runTest {
        val longest = Interest("topic", "\uD83D\uDE8C".repeat(2048))
        storage.storeInterest(longest)
        assertEquals(listOf(longest.text), storage.listInterests().map { it.text })
    }

    @Test
    fun `accepts the five examples of the contract`() = runTest {
        val examples = File(EXAMPLES).readLines(Charsets.US_ASCII)
            .filter { it.isNotEmpty() && !it.startsWith("#") }
            .map { it.split('\t') }
            .map { (_, kind, text) -> Interest(kind, text) }
        assertEquals(5, examples.size)
        examples.forEach { storage.storeInterest(it) }
        assertEquals(examples, storage.listInterests().map { Interest(it.kind, it.text) })
    }

    /** What the queries of [LocalStorageDao] that the unit tests need would do, over lists. */
    internal class ListStorageDao : LocalStorageDao() {
        private val rows = mutableListOf<InterestProfileEntity>()
        private var lastId = 0L

        override suspend fun insertInterest(row: InterestProfileEntity): Long {
            lastId += 1
            rows += row.copy(id = lastId)
            return lastId
        }

        override suspend fun listInterests(): List<InterestProfileEntity> = rows.toList()

        override suspend fun updateInterest(row: InterestProfileEntity): Int {
            val index = rows.indexOfFirst { it.id == row.id }
            if (index >= 0) {
                rows[index] = row
            }
            return if (index >= 0) 1 else 0
        }

        override suspend fun deleteInterest(id: Long): Int =
            if (rows.removeAll { it.id == id }) 1 else 0

        private val jurisdictions = mutableListOf<JurisdictionEntity>()
        private val chosen = mutableListOf<ChosenPlaceEntity>()

        override suspend fun insertJurisdiction(row: JurisdictionEntity): Long {
            val id = jurisdictions.size + 1L
            jurisdictions += row.copy(id = id)
            return id
        }

        override suspend fun findJurisdictionByName(name: String): JurisdictionEntity? =
            jurisdictions.find { it.name == name }

        override suspend fun listJurisdictions(): List<JurisdictionEntity> =
            jurisdictions.sortedBy { it.name }

        // No unit test reads an artifact back.
        override suspend fun insertSourceArtifact(row: SourceArtifactEntity): Long = 1

        override suspend fun insertChosenPlace(row: ChosenPlaceEntity) {
            chosen += row
        }

        override suspend fun findChosenPlace(name: String): ChosenPlaceEntity? =
            chosen.find { it.name == name }

        override suspend fun listChosenPlaces(): List<ChosenPlaceEntity> =
            chosen.sortedBy { it.name }

        override suspend fun deleteChosenPlaces() = error("not used")

        override suspend fun listSourceArtifacts() = error("not used")

        override suspend fun countIdenticalArtifacts(
            jurisdictionId: Long,
            sourceId: String,
            contentHash: String
        ) = error("not used")

        override suspend fun insertAgendaItem(row: AgendaItemEntity) = error("not used")

        override suspend fun listAgendaItems() = error("not used")

        override suspend fun insertFetchEvent(row: FetchEventEntity) = error("not used")

        override suspend fun deleteRecordEmbeddings() = error("not used")

        override suspend fun deleteAgendaItemFts() = error("not used")

        override suspend fun deleteAgendaItems() = error("not used")

        override suspend fun deleteSourceArtifacts() = error("not used")

        override suspend fun deleteFetchEvents() = error("not used")

        override suspend fun deleteInterestProfiles() = error("not used")

        override suspend fun deleteJurisdictions() = error("not used")
    }

    internal class UnusedFilterDao : FilterDao() {
        override suspend fun filterByJurisdiction(jurisdictionName: String?) = error("not used")
    }

    internal class UnusedFetchEventDao : FetchEventDao() {
        override suspend fun listForSource(sourceKey: String) = error("not used")

        override suspend fun listAll() = error("not used")

        override suspend fun sourceKeyOf(id: Long) = error("not used")

        override fun newestEventId(): Flow<Long?> = error("not used")
    }
}
