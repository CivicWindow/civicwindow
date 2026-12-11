package org.civicwindow.data.localstorage

import androidx.room.ColumnInfo
import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Transaction

// DRAFT (L332 Phase A). Written, never compiled. No network import.
//
// The reads of the search, and the one write of an embedding. Both search reads select
// source_artifact.fetch_event_id, the column the retrieval log added (OUTCOMES_DESIGN.md). Every
// embedding query filters on both hashes of the pair.

/** One searchable record: its artifact, jurisdiction, agenda item and fetch event. */
data class SearchRow(
    @ColumnInfo(name = "agenda_item_id") val agendaItemId: Long,
    @ColumnInfo(name = "municipality") val municipality: String,
    @ColumnInfo(name = "jurisdiction_kind") val jurisdictionKind: String?,
    @ColumnInfo(name = "source_id") val sourceId: String,
    @ColumnInfo(name = "source_link") val sourceLink: String,
    @ColumnInfo(name = "retrieved_at") val retrievedAt: String,
    @ColumnInfo(name = "content_hash") val contentHash: String?,
    @ColumnInfo(name = "fetch_event_id") val fetchEventId: Long?,
    @ColumnInfo(name = "item_identifier") val itemIdentifier: String?,
    @ColumnInfo(name = "title") val title: String?,
    @ColumnInfo(name = "text") val text: String?,
)

@Dao
abstract class SearchDao {
    /** [match] is a full-text expression built from quoted terms, never the user's own text. */
    @Query(
        """
        SELECT ai.id AS agenda_item_id,
               j.name AS municipality,
               j.kind AS jurisdiction_kind,
               sa.source_id AS source_id,
               sa.source_url AS source_link,
               sa.retrieved_at AS retrieved_at,
               sa.content_hash AS content_hash,
               sa.fetch_event_id AS fetch_event_id,
               ai.item_identifier AS item_identifier,
               ai.title AS title,
               ai.text AS text
        FROM agenda_item_fts
        JOIN agenda_item AS ai ON ai.id = agenda_item_fts.rowid
        JOIN source_artifact AS sa ON sa.id = ai.source_artifact_id
        JOIN jurisdiction AS j ON j.id = sa.jurisdiction_id
        WHERE agenda_item_fts MATCH :match
        ORDER BY ai.id
        LIMIT :limit
        """,
    )
    abstract suspend fun matchText(match: String, limit: Int): List<SearchRow>

    @Query(
        """
        SELECT ai.id AS agenda_item_id,
               j.name AS municipality,
               j.kind AS jurisdiction_kind,
               sa.source_id AS source_id,
               sa.source_url AS source_link,
               sa.retrieved_at AS retrieved_at,
               sa.content_hash AS content_hash,
               sa.fetch_event_id AS fetch_event_id,
               ai.item_identifier AS item_identifier,
               ai.title AS title,
               ai.text AS text
        FROM agenda_item AS ai
        JOIN source_artifact AS sa ON sa.id = ai.source_artifact_id
        JOIN jurisdiction AS j ON j.id = sa.jurisdiction_id
        WHERE ai.id IN (:agendaItemIds)
        """,
    )
    abstract suspend fun rowsOfItems(agendaItemIds: List<Long>): List<SearchRow>

    @Query(
        "SELECT * FROM record_embedding " +
            "WHERE model_sha256 = :modelSha256 AND companions_sha256 = :companionsSha256 " +
            "ORDER BY agenda_item_id",
    )
    abstract suspend fun embeddingsOfPair(
        modelSha256: String,
        companionsSha256: String,
    ): List<RecordEmbeddingEntity>

    @Query(
        "SELECT dimension FROM record_embedding " +
            "WHERE model_sha256 = :modelSha256 AND companions_sha256 = :companionsSha256 " +
            "ORDER BY id LIMIT 1",
    )
    abstract suspend fun dimensionOfPair(modelSha256: String, companionsSha256: String): Int?

    @Query(
        "SELECT COUNT(*) FROM agenda_item " +
            "WHERE id = :agendaItemId AND (title IS NOT NULL OR text IS NOT NULL)",
    )
    abstract suspend fun countSearchableItems(agendaItemId: Long): Int

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    abstract suspend fun insertEmbedding(row: RecordEmbeddingEntity): Long

    /**
     * Checks and stores one embedding in one transaction, so two stores cannot give one pair two
     * dimensions. Storing again for the same item and pair replaces the embedding; another pair
     * for the same item is another row. A dimension other than the pair's stored one throws
     * [VectorDimensionMismatch]; it is never skipped.
     */
    @Transaction
    open suspend fun storeEmbeddingRow(row: RecordEmbeddingEntity) {
        require(countSearchableItems(row.agendaItemId) == 1) {
            "no searchable item: ${row.agendaItemId}"
        }
        val dimension = dimensionOfPair(row.modelSha256, row.companionsSha256)
        if (dimension != null && dimension != row.dimension) {
            throw VectorDimensionMismatch(expected = dimension, actual = row.dimension)
        }
        insertEmbedding(row)
    }
}
