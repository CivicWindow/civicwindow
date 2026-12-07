package org.civicwindow.data.localstorage

import androidx.room.ColumnInfo
import androidx.room.Dao
import androidx.room.Query

// DRAFT (L340 Phase A, part J only; L333 adds the fetch_event_id column). Written, never compiled.
// No network import.
//
// One read-only query over source_artifact, jurisdiction and agenda_item. Every column in it is
// qualified with a table alias, so the offline check (check_filter_spec.py) can read each name as
// text and compare it with column_map.json. Records with no agenda item are kept (LEFT JOIN).
//
// `j.name = :jurisdictionName` is exact, case-sensitive equality: SQLite compares text bytewise by
// default [P: not run]. A null name does not constrain.

/** One result row: an artifact, its jurisdiction, and its agenda item when it has one. */
data class FilteredRecordRow(
    @ColumnInfo(name = "municipality") val municipality: String,
    @ColumnInfo(name = "jurisdiction_kind") val jurisdictionKind: String?,
    @ColumnInfo(name = "source_id") val sourceId: String,
    @ColumnInfo(name = "source_link") val sourceLink: String,
    @ColumnInfo(name = "retrieved_at") val retrievedAt: String,
    @ColumnInfo(name = "content_hash") val contentHash: String?,
    @ColumnInfo(name = "item_identifier") val itemIdentifier: String?,
    @ColumnInfo(name = "title") val title: String?,
    @ColumnInfo(name = "text") val text: String?,
    @ColumnInfo(name = "fetch_event_id") val fetchEventId: Long?,
)

@Dao
abstract class FilterDao {
    @Query(
        """
        SELECT j.name AS municipality,
               j.kind AS jurisdiction_kind,
               sa.source_id AS source_id,
               sa.source_url AS source_link,
               sa.retrieved_at AS retrieved_at,
               sa.content_hash AS content_hash,
               ai.item_identifier AS item_identifier,
               ai.title AS title,
               ai.text AS text,
               sa.fetch_event_id AS fetch_event_id
        FROM source_artifact AS sa
        JOIN jurisdiction AS j ON j.id = sa.jurisdiction_id
        LEFT JOIN agenda_item AS ai ON ai.source_artifact_id = sa.id
        WHERE (:jurisdictionName IS NULL OR j.name = :jurisdictionName)
        ORDER BY sa.id, ai.id
        """,
    )
    abstract suspend fun filterByJurisdiction(jurisdictionName: String?): List<FilteredRecordRow>
}
