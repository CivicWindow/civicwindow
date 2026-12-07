package org.civicwindow.data.localstorage

import androidx.room.ColumnInfo
import androidx.room.Entity
import androidx.room.Index
import androidx.room.PrimaryKey

// DRAFT (L333 Phase A). Written, never compiled.
//
// The entity for one retrieval attempt or one missing-model note. It sits in its own file; like
// Entities.kt it holds only entities, because the offline check reads each entity's columns as
// text. See OUTCOMES_DESIGN.md.

/**
 * SDD line 815: fetch_event (retrieved at, outcome, source health). The column names, the counts
 * and the failure class are proposals; "source health" has no stated values and has no column (OI-4
 * of T-013r2).
 */
@Entity(
    tableName = "fetch_event",
    indices = [Index(value = ["source_key"])],
)
data class FetchEventEntity(
    @PrimaryKey(autoGenerate = true) @ColumnInfo(name = "id") val id: Long = 0,
    @ColumnInfo(name = "source_key") val sourceKey: String,
    @ColumnInfo(name = "finished_at") val finishedAt: String,
    @ColumnInfo(name = "outcome") val outcome: String,
    @ColumnInfo(name = "failure_class") val failureClass: String? = null,
    @ColumnInfo(name = "record_count") val recordCount: Int,
    @ColumnInfo(name = "rejected_count") val rejectedCount: Int,
)
