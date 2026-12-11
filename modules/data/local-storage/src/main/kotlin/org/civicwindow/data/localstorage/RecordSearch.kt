package org.civicwindow.data.localstorage

import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.sqrt

// DRAFT (L332 Phase A). Written, never compiled. No network import.
//
// Offline search over stored records: words through the full-text index, and cosine similarity
// over one pair's embeddings (model_sha256 and companions_sha256), computed here in Kotlin. Each
// result says when its own source last refreshed successfully.
//
// From this module's RetrievalLog.kt: sourceKeyOfEvent(fetchEventId: Long?):
// String?, and sourceStatus(sourceKey, now, staleAfterSeconds), whose SourceStatus has
// lastSuccessAt and suspectEmptySince, both String?. Only RetrievalLogRefreshLookup uses them.
//
// Not here (OI-0): the class that implements contracts' VectorIndex and StoredVector. Their text
// is not available; no signature from them is assumed. How StoredVector names a record is
// unknown (OI-6).

/**
 * A vector's length disagrees with its pair [P]. [expected] and [actual] count values, except
 * for a stored blob whose byte size is not `dimension × 4`: then both count bytes. Replaced by
 * contracts' type if it has one (OI-0).
 */
class VectorDimensionMismatch(val expected: Int, val actual: Int) :
    IllegalArgumentException("vector dimension mismatch: expected $expected, actual $actual")

/** What is known about the source a result came from. */
sealed interface RefreshState {
    /** The record has no fetch event id, or the id names no event. */
    data object SourceUnknown : RefreshState

    /**
     * The source's own state. A null [lastSuccessAt] means it never succeeded ("never"). A
     * non-null [suspectEmptySince] means it has answered with nothing after giving records.
     */
    data class Source(
        val sourceKey: String,
        val lastSuccessAt: String?,
        val suspectEmptySince: String?,
    ) : RefreshState
}

/** Looks up the refresh state behind a fetch event. */
fun interface RefreshLookup {
    suspend fun refreshOf(fetchEventId: Long): RefreshState
}

/** [RefreshLookup] over L333's retrieval log. [now] and [staleAfterSeconds] are passed through. */
class RetrievalLogRefreshLookup(
    private val log: RetrievalLog,
    private val now: () -> String,
    private val staleAfterSeconds: Long,
) : RefreshLookup {
    override suspend fun refreshOf(fetchEventId: Long): RefreshState {
        val sourceKey = log.sourceKeyOfEvent(fetchEventId) ?: return RefreshState.SourceUnknown
        val status = log.sourceStatus(sourceKey, now(), staleAfterSeconds)
        return RefreshState.Source(sourceKey, status.lastSuccessAt, status.suspectEmptySince)
    }
}

/**
 * One match. [agendaItemId] is what [RecordSearch.storeEmbedding] takes. [similarity] is the
 * cosine similarity of a vector search, and null for a word search.
 */
data class SearchResult(
    val record: StoredRecord,
    val agendaItemId: Long,
    val refresh: RefreshState,
    val similarity: Double? = null,
)

/** Data's own search interface. It is not contracts' VectorIndex (OI-0). */
interface RecordSearch {
    /**
     * Returns at most [limit] records whose title or text holds every word of [query], in storage
     * order. The words are terms, never search syntax. No word or no match gives an empty list.
     */
    suspend fun searchText(query: String, limit: Int): List<SearchResult>

    /**
     * Stores the embedding of one searchable item under the pair, replacing an earlier one of the
     * same pair. Refuses a blank hash, an unusable vector and an item with no title and no text.
     * A length other than the pair's stored dimension throws [VectorDimensionMismatch].
     */
    suspend fun storeEmbedding(
        agendaItemId: Long,
        modelSha256: String,
        companionsSha256: String,
        vector: FloatArray,
    )

    /**
     * Returns at most [limit] records ranked by cosine similarity to [vector], highest first, over
     * the embeddings of this pair only. Equal scores are in item row ID order. A pair with no
     * embeddings gives an empty list. A query length, or a stored row, that disagrees with the
     * pair's dimension throws [VectorDimensionMismatch]; no row is skipped.
     */
    suspend fun searchSimilar(
        modelSha256: String,
        companionsSha256: String,
        vector: FloatArray,
        limit: Int,
    ): List<SearchResult>
}

class RoomRecordSearch(
    private val dao: SearchDao,
    private val refresh: RefreshLookup,
) : RecordSearch {

    override suspend fun searchText(query: String, limit: Int): List<SearchResult> {
        val match = SearchText.matchExpression(query)
        if (match == null || limit <= 0) {
            return emptyList()
        }
        return results(dao.matchText(match, limit), emptyMap())
    }

    override suspend fun storeEmbedding(
        agendaItemId: Long,
        modelSha256: String,
        companionsSha256: String,
        vector: FloatArray,
    ) {
        requirePair(modelSha256, companionsSha256)
        require(SearchVectors.isUsable(vector)) { "unusable vector" }
        dao.storeEmbeddingRow(
            RecordEmbeddingEntity(
                agendaItemId = agendaItemId,
                modelSha256 = modelSha256,
                companionsSha256 = companionsSha256,
                dimension = vector.size,
                vector = SearchVectors.toBytes(vector),
            ),
        )
    }

    override suspend fun searchSimilar(
        modelSha256: String,
        companionsSha256: String,
        vector: FloatArray,
        limit: Int,
    ): List<SearchResult> {
        requirePair(modelSha256, companionsSha256)
        require(SearchVectors.isUsable(vector)) { "unusable vector" }
        val dimension = dao.dimensionOfPair(modelSha256, companionsSha256)
            ?: return emptyList()
        if (dimension != vector.size) {
            throw VectorDimensionMismatch(expected = dimension, actual = vector.size)
        }
        if (limit <= 0) {
            return emptyList()
        }
        val ranked = dao.embeddingsOfPair(modelSha256, companionsSha256)
            .map { it.agendaItemId to SearchVectors.cosine(vector, SearchVectors.stored(it)) }
            .sortedWith(compareByDescending<Pair<Long, Double>> { it.second }.thenBy { it.first })
            .take(limit)
        // In parts, because SQLite limits the number of bound values in one statement.
        val rows = ranked.map { it.first }
            .chunked(IDS_PER_QUERY)
            .flatMap { dao.rowsOfItems(it) }
            .associateBy { it.agendaItemId }
        val ordered = ranked.mapNotNull { rows[it.first] }
        return results(ordered, ranked.toMap())
    }

    private fun requirePair(modelSha256: String, companionsSha256: String) {
        require(modelSha256.isNotBlank()) { "blank model hash" }
        require(companionsSha256.isNotBlank()) { "blank companions digest" }
    }

    private suspend fun results(
        rows: List<SearchRow>,
        similarities: Map<Long, Double>,
    ): List<SearchResult> {
        // One lookup for each fetch event in this call.
        val states = mutableMapOf<Long, RefreshState>()
        return rows.map { row ->
            val eventId = row.fetchEventId
            val state = if (eventId == null) {
                RefreshState.SourceUnknown
            } else {
                states[eventId] ?: refresh.refreshOf(eventId).also { states[eventId] = it }
            }
            SearchResult(
                record = toRecord(row),
                agendaItemId = row.agendaItemId,
                refresh = state,
                similarity = similarities[row.agendaItemId],
            )
        }
    }

    private fun toRecord(row: SearchRow): StoredRecord = StoredRecord(
        municipality = row.municipality,
        sourceId = row.sourceId,
        sourceLink = row.sourceLink,
        retrievedAt = row.retrievedAt,
        contentHash = row.contentHash,
        jurisdictionKind = row.jurisdictionKind,
        itemIdentifier = row.itemIdentifier,
        title = row.title,
        text = row.text,
        fetchEventId = row.fetchEventId,
    )

    private companion object {
        const val IDS_PER_QUERY = 900
    }
}

/** The word query, as pure functions. */
object SearchText {
    private val SEPARATORS = Regex("[^\\p{L}\\p{M}\\p{N}]+")

    /**
     * Turns the user's text into quoted terms, all of which must match, or null when it has no
     * word. Only letters, marks and digits survive, so no operator or quote can reach the index.
     */
    fun matchExpression(query: String): String? {
        val terms = query.split(SEPARATORS).filter { it.isNotEmpty() }
        return if (terms.isEmpty()) null else terms.joinToString(" ") { "\"$it\"" }
    }
}

/** The vector form and the similarity, as pure functions. */
object SearchVectors {
    /** Not empty, every value finite, and not all zero: a zero vector has no direction. */
    fun isUsable(vector: FloatArray): Boolean =
        vector.isNotEmpty() && vector.all { it.isFinite() } && vector.any { it != 0f }

    fun toBytes(vector: FloatArray): ByteArray {
        val buffer = ByteBuffer.allocate(vector.size * Float.SIZE_BYTES)
            .order(ByteOrder.LITTLE_ENDIAN)
        for (value in vector) {
            buffer.putFloat(value)
        }
        return buffer.array()
    }

    fun fromBytes(bytes: ByteArray): FloatArray {
        val buffer = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
        return FloatArray(bytes.size / Float.SIZE_BYTES) { buffer.float }
    }

    /**
     * The stored vector of [row], after checking its blob: a byte size other than
     * `dimension × 4` throws [VectorDimensionMismatch] in bytes. Never a silent skip.
     */
    fun stored(row: RecordEmbeddingEntity): FloatArray {
        val expectedBytes = row.dimension * Float.SIZE_BYTES
        if (row.vector.size != expectedBytes) {
            throw VectorDimensionMismatch(expected = expectedBytes, actual = row.vector.size)
        }
        return fromBytes(row.vector)
    }

    /**
     * Cosine similarity of two usable vectors. A length difference throws
     * [VectorDimensionMismatch] with the first vector's length as [VectorDimensionMismatch.actual].
     */
    fun cosine(first: FloatArray, second: FloatArray): Double {
        if (first.size != second.size) {
            throw VectorDimensionMismatch(expected = second.size, actual = first.size)
        }
        var dot = 0.0
        var firstSquares = 0.0
        var secondSquares = 0.0
        for (index in first.indices) {
            val a = first[index].toDouble()
            val b = second[index].toDouble()
            dot += a * b
            firstSquares += a * a
            secondSquares += b * b
        }
        return dot / (sqrt(firstSquares) * sqrt(secondSquares))
    }
}
