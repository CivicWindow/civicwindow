package org.civicwindow.data.localstorage

import android.content.Context
import android.os.SystemClock
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

// DRAFT (L332 Phase A). Written, never compiled, never run. Instrumented tests: they need
// a device. Every record is made up. The pair hashes and vectors are made-up labels, not a chosen
// model, companion set or dimension.
//
// The refresh state is tested twice: with chosen event ids over a fake SearchDao, and with
// retrievals that storeRetrieval wrote, read back through RetrievalLogRefreshLookup.

class RecordSearchTest {
    private lateinit var database: LocalDatabase
    private lateinit var storage: LocalStorage
    private lateinit var search: RecordSearch

    @Before
    fun createDatabase() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        database = Room.inMemoryDatabaseBuilder(context, LocalDatabase::class.java).build()
        storage = RoomLocalStorage(database.dao(), database.filterDao(), database.fetchEventDao())
        search = RoomRecordSearch(database.searchDao()) { RefreshState.SourceUnknown }
    }

    @After
    fun closeDatabase() {
        database.close()
    }

    private fun record(id: String, title: String? = null, text: String? = null) = StoredRecord(
        municipality = "Example City",
        sourceId = id,
        sourceLink = "https://example.invalid/$id",
        retrievedAt = "2026-01-02T00:00:00Z",
        title = title,
        text = text
    )

    private suspend fun found(query: String): List<String> =
        search.searchText(query, 100).map { it.record.sourceId }

    private suspend fun similar(model: String, companions: String, vector: FloatArray) =
        search.searchSimilar(model, companions, vector, 10).map { it.record.sourceId }

    private suspend fun itemId(query: String): Long =
        search.searchText(query, 1).single().agendaItemId

    private suspend fun storeA(item: Long, vector: FloatArray) =
        search.storeEmbedding(item, MODEL_A, COMPANIONS_A, vector)

    private fun sql(statement: String) {
        database.openHelper.writableDatabase.execSQL(statement)
    }

    private fun embeddingCount(): Long = database.openHelper.writableDatabase
        .query("SELECT COUNT(*) FROM record_embedding")
        .use {
            it.moveToFirst()
            it.getLong(0)
        }

    private fun checkIndex() {
        sql("INSERT INTO agenda_item_fts(agenda_item_fts) VALUES('integrity-check')")
    }

    @Test
    fun wordIsFoundAmong1000RecordsInUnderOneSecond() = runBlocking {
        repeat(1000) { number ->
            val title = if (number == 637) "zebra crossing" else "item $number"
            storage.storeRecord(record("r$number", title = title))
        }
        val start = SystemClock.elapsedRealtime()
        val ids = found("zebra")
        val elapsed = SystemClock.elapsedRealtime() - start
        assertEquals(listOf("r637"), ids)
        assertTrue("took $elapsed ms", elapsed < 1000)
    }

    @Test
    fun noMatchAndNoWordGiveAnEmptyList() = runBlocking {
        storage.storeRecord(record("a", title = "Harbor repairs"))
        assertEquals(emptyList<String>(), found("nosuchword"))
        assertEquals(emptyList<String>(), found(" \"* - "))
    }

    @Test
    fun operatorsInTheQueryAreWords() = runBlocking {
        storage.storeRecord(record("both", title = "harbor OR library"))
        storage.storeRecord(record("one", title = "harbor"))
        assertEquals(listOf("both"), found("harbor OR library"))
        assertEquals(listOf("both"), found("harbor -library"))
        assertEquals(emptyList<String>(), found("harbor\" OR \"x"))
    }

    @Test
    fun recordWithoutTitleAndTextIsNotReturned() = runBlocking {
        storage.storeRecord(record("harbor"))
        assertEquals(emptyList<String>(), found("harbor"))
    }

    @Test
    fun insertAndUpdateAreReflectedInTheIndex() = runBlocking {
        storage.storeRecord(record("a", title = "Harbor repairs"))
        sql("UPDATE agenda_item SET title = 'Quay repairs'")
        assertEquals(listOf("a"), found("quay"))
        assertEquals(emptyList<String>(), found("harbor"))
        checkIndex()
    }

    @Test
    fun vectorAndEntryGoWithTheirItem() = runBlocking {
        storage.storeRecord(record("a", title = "Harbor repairs"))
        storeA(itemId("harbor"), floatArrayOf(1f, 0f))
        sql("DELETE FROM agenda_item")
        assertEquals(emptyList<String>(), found("harbor"))
        assertEquals(0L, embeddingCount())
        checkIndex()
    }

    @Test
    fun vectorAndEntryGoWithTheirArtifact() = runBlocking {
        storage.storeRecord(record("a", title = "Harbor repairs"))
        storeA(itemId("harbor"), floatArrayOf(1f, 0f))
        sql("DELETE FROM source_artifact")
        assertEquals(emptyList<String>(), found("harbor"))
        assertEquals(0L, embeddingCount())
        checkIndex()
    }

    @Test
    fun deleteAllLeavesVectorsAndIndexEmpty() = runBlocking {
        storage.storeRecord(record("a", title = "Harbor repairs"))
        storeA(itemId("harbor"), floatArrayOf(1f, 0f))
        storage.deleteAll()
        checkIndex()
        assertEquals(emptyList<String>(), found("harbor"))
        assertEquals(0L, embeddingCount())
        storage.storeRecord(record("b", title = "Harbor again"))
        assertEquals(listOf("b"), found("harbor"))
        checkIndex()
    }

    @Test
    fun onlyTheAskedPairIsReturned() = runBlocking {
        storage.storeRecord(record("a", title = "alpha"))
        storage.storeRecord(record("b", title = "bravo"))
        storage.storeRecord(record("c", title = "charlie"))
        storeA(itemId("alpha"), floatArrayOf(1f, 0f))
        search.storeEmbedding(itemId("bravo"), MODEL_A, COMPANIONS_B, floatArrayOf(1f, 0f))
        search.storeEmbedding(itemId("charlie"), MODEL_B, COMPANIONS_A, floatArrayOf(1f, 0f))
        assertEquals(listOf("a"), similar(MODEL_A, COMPANIONS_A, floatArrayOf(1f, 0f)))
        assertEquals(listOf("b"), similar(MODEL_A, COMPANIONS_B, floatArrayOf(1f, 0f)))
        assertEquals(listOf("c"), similar(MODEL_B, COMPANIONS_A, floatArrayOf(1f, 0f)))
    }

    @Test
    fun bothHashesAreRequired() = runBlocking {
        storage.storeRecord(record("a", title = "alpha"))
        val item = itemId("alpha")
        assertThrows(IllegalArgumentException::class.java) {
            runBlocking { search.storeEmbedding(item, " ", COMPANIONS_A, floatArrayOf(1f)) }
        }
        assertThrows(IllegalArgumentException::class.java) {
            runBlocking { search.storeEmbedding(item, MODEL_A, "", floatArrayOf(1f)) }
        }
        assertEquals(0L, embeddingCount())
    }

    @Test
    fun replaceWithinAPairAndTwoPairsCoexist() = runBlocking {
        storage.storeRecord(record("a", title = "alpha"))
        val item = itemId("alpha")
        storeA(item, floatArrayOf(1f, 0f))
        storeA(item, floatArrayOf(0f, 1f))
        assertEquals(1L, embeddingCount())
        search.storeEmbedding(item, MODEL_B, COMPANIONS_B, floatArrayOf(0f, 0f, 1f))
        assertEquals(2L, embeddingCount())
        val results = search.searchSimilar(MODEL_A, COMPANIONS_A, floatArrayOf(0f, 1f), 10)
        assertEquals(1.0, results.single().similarity!!, 1e-6)
    }

    @Test
    fun similarRecordsAreRankedWithTiesByItemId() = runBlocking {
        storage.storeRecord(record("a", title = "alpha"))
        storage.storeRecord(record("b", title = "bravo"))
        storage.storeRecord(record("c", title = "charlie"))
        storeA(itemId("alpha"), floatArrayOf(0f, 1f))
        storeA(itemId("bravo"), floatArrayOf(1f, 0f))
        storeA(itemId("charlie"), floatArrayOf(2f, 0f))
        assertEquals(listOf("b", "c", "a"), similar(MODEL_A, COMPANIONS_A, floatArrayOf(1f, 0f)))
    }

    @Test
    fun wrongDimensionIsTheTypedError() = runBlocking {
        storage.storeRecord(record("a", title = "alpha"))
        storage.storeRecord(record("b", title = "bravo"))
        storeA(itemId("alpha"), floatArrayOf(1f, 0f))
        val other = itemId("bravo")
        val onWrite = assertThrows(VectorDimensionMismatch::class.java) {
            runBlocking { storeA(other, floatArrayOf(1f, 0f, 0f)) }
        }
        assertEquals(2 to 3, onWrite.expected to onWrite.actual)
        val onQuery = assertThrows(VectorDimensionMismatch::class.java) {
            runBlocking { search.searchSimilar(MODEL_A, COMPANIONS_A, floatArrayOf(1f), 10) }
        }
        assertEquals(2 to 1, onQuery.expected to onQuery.actual)
        // A 4-byte blob under dimension 2, written around storeEmbedding.
        sql(
            "INSERT INTO record_embedding (agenda_item_id, model_sha256, companions_sha256, " +
                "dimension, vector) VALUES ($other, '$MODEL_A', '$COMPANIONS_A', 2, X'0000803F')"
        )
        val inBlob = assertThrows(VectorDimensionMismatch::class.java) {
            runBlocking { search.searchSimilar(MODEL_A, COMPANIONS_A, floatArrayOf(1f, 0f), 10) }
        }
        assertEquals(8 to 4, inBlob.expected to inBlob.actual)
    }

    @Test
    fun unusableVectorIsRefused() = runBlocking {
        storage.storeRecord(record("a", title = "alpha"))
        val item = itemId("alpha")
        for (vector in listOf(floatArrayOf(), floatArrayOf(0f, 0f), floatArrayOf(Float.NaN, 1f))) {
            assertThrows(IllegalArgumentException::class.java) {
                runBlocking { storeA(item, vector) }
            }
        }
        assertEquals(0L, embeddingCount())
    }

    @Test
    fun twoVersionsAreBothReturned() = runBlocking {
        storage.storeRecord(record("v", title = "Harbor plan").copy(contentHash = "old"))
        storage.storeRecord(record("v", title = "Harbor plan").copy(contentHash = "new"))
        val hashes = search.searchText("harbor", 10).map { it.record.contentHash }
        assertEquals(listOf("old", "new"), hashes)
    }

    @Test
    fun eachResultCarriesItsOwnSourcesStateThroughBothSearches() = runBlocking {
        val states = mapOf(
            1L to RefreshState.Source("alpha-example", "2026-01-02T00:00:00Z", null),
            2L to RefreshState.Source("beta-example", null, null),
            3L to RefreshState.Source(
                "gamma-example",
                "2026-01-05T00:00:00Z",
                "2026-01-06T00:00:00Z"
            )
        )
        val eventIds = listOf(1L, 2L, 3L, null, 99L)
        val fake = FixedSearchDao(eventIds)
        val fixed = RoomRecordSearch(fake) { states[it] ?: RefreshState.SourceUnknown }
        val expected = eventIds.map { id -> states[id] ?: RefreshState.SourceUnknown }

        val words = fixed.searchText("harbor", 10)
        val vectors = fixed.searchSimilar(MODEL_A, COMPANIONS_A, floatArrayOf(1f, 0f), 10)

        for (results in listOf(words, vectors)) {
            assertEquals(eventIds, results.map { it.record.fetchEventId })
            assertEquals(expected, results.map { it.refresh })
        }
    }

    @Test
    fun theLastSuccessfulRefreshComesFromTheStoredRetrievals() = runBlocking {
        val log = storage as RetrievalLog
        val lookup = RetrievalLogRefreshLookup(log, { "2026-01-05T00:00:00Z" }, 86_400)
        val real = RoomRecordSearch(database.searchDao(), lookup)

        suspend fun retrieve(source: String, time: String, id: String) {
            val event = FetchEvent(source, time, RetrievalOutcome.SUCCESS, recordCount = 1)
            storage.storeRetrieval(event, listOf(record(id, title = "harbor $id")))
        }
        retrieve("alpha-example", "2026-01-01T00:00:00Z", "a")
        retrieve("beta-example", "2026-01-02T00:00:00Z", "b")
        retrieve("alpha-example", "2026-01-03T00:00:00Z", "c")
        log.recordOutcome(
            FetchEvent("alpha-example", "2026-01-04T00:00:00Z", RetrievalOutcome.FAILED, "timeout")
        )
        // This record came with no retrieval, so its source is unknown.
        storage.storeRecord(record("d", title = "harbor d"))

        val words = real.searchText("harbor", 10)
        for (result in words) {
            real.storeEmbedding(result.agendaItemId, MODEL_A, COMPANIONS_A, floatArrayOf(1f, 0f))
        }
        val vectors = real.searchSimilar(MODEL_A, COMPANIONS_A, floatArrayOf(1f, 0f), 10)

        val alpha = RefreshState.Source("alpha-example", "2026-01-03T00:00:00Z", null)
        val beta = RefreshState.Source("beta-example", "2026-01-02T00:00:00Z", null)
        for (results in listOf(words, vectors)) {
            assertEquals(listOf("a", "b", "c", "d"), results.map { it.record.sourceId })
            assertEquals(
                listOf(alpha, beta, alpha, RefreshState.SourceUnknown),
                results.map { it.refresh }
            )
        }
    }

    /** Rows with chosen event ids, so the refresh state is tested without L333's writes. */
    private class FixedSearchDao(eventIds: List<Long?>) : SearchDao() {
        private val rows = eventIds.mapIndexed { index, eventId ->
            SearchRow(
                agendaItemId = index + 1L,
                municipality = "Example City",
                jurisdictionKind = null,
                sourceId = "s$index",
                sourceLink = "https://example.invalid/s$index",
                retrievedAt = "2026-01-02T00:00:00Z",
                contentHash = null,
                fetchEventId = eventId,
                itemIdentifier = null,
                title = "harbor",
                text = null
            )
        }

        override suspend fun matchText(match: String, limit: Int): List<SearchRow> = rows

        override suspend fun rowsOfItems(agendaItemIds: List<Long>): List<SearchRow> =
            rows.filter { it.agendaItemId in agendaItemIds }

        override suspend fun embeddingsOfPair(
            modelSha256: String,
            companionsSha256: String
        ): List<RecordEmbeddingEntity> = rows.map {
            RecordEmbeddingEntity(
                agendaItemId = it.agendaItemId,
                modelSha256 = modelSha256,
                companionsSha256 = companionsSha256,
                dimension = 2,
                vector = SearchVectors.toBytes(floatArrayOf(1f, 0f))
            )
        }

        override suspend fun dimensionOfPair(modelSha256: String, companionsSha256: String): Int = 2

        override suspend fun countSearchableItems(agendaItemId: Long): Int = 1

        override suspend fun insertEmbedding(row: RecordEmbeddingEntity): Long = 0
    }

    private companion object {
        const val MODEL_A = "model-hash-a"
        const val COMPANIONS_A = "companions-digest-a"
        const val MODEL_B = "model-hash-b"
        const val COMPANIONS_B = "companions-digest-b"
    }
}
