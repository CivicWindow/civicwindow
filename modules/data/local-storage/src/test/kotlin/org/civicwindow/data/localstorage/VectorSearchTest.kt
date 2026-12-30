package org.civicwindow.data.localstorage

import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Test

// Host tests of the vector query. Only the database and the refresh lookup are substituted:
// ListSearchDao stands in for the queries of SearchDao, so the ranking, the vector bytes and the
// pair's dimension check run in this module's own code. No SQL runs here: the word search and the
// full-text table need the database and are in RecordSearchTest, the device test. Every record is
// made up, and the pair hashes and vectors are made-up test values, not a chosen model or
// dimension.

class VectorSearchTest {
    private val states = mapOf(
        10L to RefreshState.Source("alpha-example", "2026-01-02T00:00:00Z", null),
        20L to RefreshState.Source("beta-example", "2026-01-03T00:00:00Z", null),
        30L to RefreshState.Source("gamma-example", null, null)
    )
    private val dao = ListSearchDao()
    private val search = RoomRecordSearch(dao) { eventId ->
        states[eventId] ?: RefreshState.SourceUnknown
    }

    private suspend fun store(item: Long, vector: FloatArray, companions: String = COMPANIONS) =
        search.storeEmbedding(item, MODEL, companions, vector)

    private suspend fun query(vector: FloatArray, limit: Int = 10) =
        search.searchSimilar(MODEL, COMPANIONS, vector, limit)

    // Stored in this order, which is not the ranked order.
    private suspend fun storeFive() {
        store(item = 1, vector = floatArrayOf(0f, 1f))
        store(item = 2, vector = floatArrayOf(10f, 10f))
        store(item = 5, vector = floatArrayOf(2f, 0f))
        store(item = 3, vector = floatArrayOf(0.5f, 0f))
        store(item = 4, vector = floatArrayOf(-1f, 0f))
    }

    @Test
    fun `ranks records by cosine similarity to a test embedding`() = runTest {
        storeFive()
        val results = query(floatArrayOf(1f, 0f))
        // Items 3 and 5 point the same way as the query, so they tie and come in id order.
        assertEquals(listOf(3L, 5L, 2L, 1L, 4L), results.map { it.agendaItemId })
        assertEquals(listOf("s3", "s5", "s2", "s1", "s4"), results.map { it.record.sourceId })
        val expected = listOf(1.0, 1.0, 0.70710678, 0.0, -1.0)
        for ((result, similarity) in results.zip(expected)) {
            assertEquals(similarity, result.similarity!!, 1e-6)
        }
    }

    @Test
    fun `keeps the best matches up to the limit`() = runTest {
        storeFive()
        val results = query(floatArrayOf(1f, 0f), limit = 2)
        assertEquals(listOf(3L, 5L), results.map { it.agendaItemId })
    }

    @Test
    fun `gives nothing for a limit of zero or less`() = runTest {
        storeFive()
        for (limit in listOf(0, -1)) {
            assertEquals(0, query(floatArrayOf(1f, 0f), limit = limit).size)
        }
    }

    @Test
    fun `searches only the asked pair`() = runTest {
        store(item = 1, vector = floatArrayOf(0f, 1f))
        store(item = 3, vector = floatArrayOf(1f, 0f), companions = OTHER_COMPANIONS)
        val asked = query(floatArrayOf(1f, 0f))
        assertEquals(listOf(1L), asked.map { it.agendaItemId })
        val unknown = search.searchSimilar(OTHER_MODEL, COMPANIONS, floatArrayOf(1f, 0f), 10)
        assertEquals(0, unknown.size)
    }

    @Test
    fun `refuses a query with a blank hash`() = runTest {
        val vector = floatArrayOf(1f, 0f)
        val noModel = runCatching { search.searchSimilar(" ", COMPANIONS, vector, 10) }
        assertEquals("blank model hash", noModel.exceptionOrNull()?.message)
        val noDigest = runCatching { search.searchSimilar(MODEL, "", vector, 10) }
        assertEquals("blank companions digest", noDigest.exceptionOrNull()?.message)
    }

    @Test
    fun `refuses a query of another length than the pair's`() = runTest {
        store(item = 1, vector = floatArrayOf(1f, 0f))
        val failure = runCatching { query(floatArrayOf(1f, 0f, 0f)) }.exceptionOrNull()
        val mismatch = failure as? VectorDimensionMismatch
        assertEquals(2 to 3, mismatch?.expected to mismatch?.actual)
    }

    // With a limit of zero no row is compared, so only the check against the pair's stored
    // dimension can throw. The test above would still pass without that check.
    @Test
    fun `checks the query length even when the limit is zero`() = runTest {
        store(item = 1, vector = floatArrayOf(1f, 0f))
        val failure = runCatching { query(floatArrayOf(1f, 0f, 0f), limit = 0) }.exceptionOrNull()
        val mismatch = failure as? VectorDimensionMismatch
        assertEquals(2 to 3, mismatch?.expected to mismatch?.actual)
    }

    // A row written outside storeEmbedding: it says two values and holds the bytes of one. The
    // two numbers of this error count bytes.
    @Test
    fun `refuses a stored vector of the wrong size`() = runTest {
        dao.insertEmbedding(
            RecordEmbeddingEntity(
                agendaItemId = 1,
                modelSha256 = MODEL,
                companionsSha256 = COMPANIONS,
                dimension = 2,
                vector = ByteArray(4)
            )
        )
        val failure = runCatching { query(floatArrayOf(1f, 0f)) }.exceptionOrNull()
        val mismatch = failure as? VectorDimensionMismatch
        assertEquals(8 to 4, mismatch?.expected to mismatch?.actual)
    }

    @Test
    fun `refuses an unusable query vector`() = runTest {
        store(item = 1, vector = floatArrayOf(1f, 0f))
        val unusable = listOf(floatArrayOf(), floatArrayOf(0f, 0f), floatArrayOf(Float.NaN, 1f))
        for (vector in unusable) {
            val failure = runCatching { query(vector) }.exceptionOrNull()
            assertEquals("unusable vector", failure?.message)
        }
    }

    @Test
    fun `gives each result the refresh state of its own source`() = runTest {
        storeFive()
        val results = query(floatArrayOf(1f, 0f))
        // In ranked order. gamma never succeeded; the last record has no fetch event.
        val expected = listOf(
            states.getValue(10L),
            states.getValue(30L),
            states.getValue(20L),
            states.getValue(10L),
            RefreshState.SourceUnknown
        )
        assertEquals(expected, results.map { it.refresh })
    }

    @Test
    fun `looks each fetch event up once in a call`() = runTest {
        storeFive()
        val asked = mutableListOf<Long>()
        val counting = RoomRecordSearch(dao) { eventId ->
            asked += eventId
            RefreshState.SourceUnknown
        }
        counting.searchSimilar(MODEL, COMPANIONS, floatArrayOf(1f, 0f), 10)
        // Five records: two of event 10, one each of 20 and 30, and one with no event.
        assertEquals(listOf(10L, 20L, 30L), asked.sorted())
    }

    /** What the queries of [SearchDao] would return, over lists. */
    private class ListSearchDao : SearchDao() {
        // Item id to fetch event id.
        private val rows = listOf(1L to 10L, 2L to 20L, 3L to 10L, 4L to null, 5L to 30L)
            .map { (item, eventId) -> row(item, eventId) }
        private val embeddings = mutableListOf<RecordEmbeddingEntity>()

        override suspend fun matchText(match: String, limit: Int): List<SearchRow> =
            error("the word search is not tested here")

        // In item id order, which is not the ranked order.
        override suspend fun rowsOfItems(agendaItemIds: List<Long>): List<SearchRow> =
            rows.filter { it.agendaItemId in agendaItemIds }

        // In the order stored, so that only the ranking orders equal scores.
        override suspend fun embeddingsOfPair(
            modelSha256: String,
            companionsSha256: String
        ): List<RecordEmbeddingEntity> = embeddings.filter {
            it.modelSha256 == modelSha256 && it.companionsSha256 == companionsSha256
        }

        override suspend fun dimensionOfPair(modelSha256: String, companionsSha256: String): Int? =
            embeddingsOfPair(modelSha256, companionsSha256).firstOrNull()?.dimension

        override suspend fun countSearchableItems(agendaItemId: Long): Int =
            rows.count { it.agendaItemId == agendaItemId }

        override suspend fun insertEmbedding(row: RecordEmbeddingEntity): Long {
            embeddings += row
            return embeddings.size.toLong()
        }

        private fun row(item: Long, eventId: Long?) = SearchRow(
            agendaItemId = item,
            municipality = "Example City",
            jurisdictionKind = null,
            sourceId = "s$item",
            sourceLink = "https://example.invalid/s$item",
            retrievedAt = "2026-01-02T00:00:00Z",
            contentHash = null,
            fetchEventId = eventId,
            itemIdentifier = null,
            title = "item $item",
            text = null
        )
    }

    private companion object {
        const val MODEL = "model-hash-a"
        const val OTHER_MODEL = "model-hash-b"
        const val COMPANIONS = "companions-digest-a"
        const val OTHER_COMPANIONS = "companions-digest-b"
    }
}
