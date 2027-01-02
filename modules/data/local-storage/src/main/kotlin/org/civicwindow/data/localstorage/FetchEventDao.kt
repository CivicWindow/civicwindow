package org.civicwindow.data.localstorage

import androidx.room.Dao
import androidx.room.Query
import kotlinx.coroutines.flow.Flow

// DRAFT (L333 Phase A). Written, never compiled. No network import.
//
// Read-only queries over fetch_event. The inserts and the delete are in LocalStorageDao, so that a
// retrieval and its records are written in one transaction and delete-all stays in one place.
// `finished_at` has one fixed text form (YYYY-MM-DDThh:mm:ssZ), so text order is time order.

@Dao
abstract class FetchEventDao {
    @Query("SELECT * FROM fetch_event WHERE source_key = :sourceKey ORDER BY finished_at, id")
    abstract suspend fun listForSource(sourceKey: String): List<FetchEventEntity>

    @Query("SELECT * FROM fetch_event ORDER BY source_key, finished_at, id")
    abstract suspend fun listAll(): List<FetchEventEntity>

    @Query("SELECT MAX(id) FROM fetch_event")
    abstract fun newestEventId(): Flow<Long?>

    @Query("SELECT source_key FROM fetch_event WHERE id = :id")
    abstract suspend fun sourceKeyOf(id: Long): String?
}
