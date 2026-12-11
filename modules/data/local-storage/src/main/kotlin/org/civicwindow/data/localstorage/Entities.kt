package org.civicwindow.data.localstorage

import androidx.room.ColumnInfo
import androidx.room.Entity
import androidx.room.ForeignKey
import androidx.room.Index
import androidx.room.PrimaryKey

// DRAFT (L329 Phase A; L333 adds source_artifact.fetch_event_id). Written, never compiled. Room is
// not in the version catalog yet (BL-PRJ-009).
//
// This file holds the four L329 Room entities and nothing else (L333's fetch_event entity is in
// FetchEventEntity.kt): the offline check (check_local_storage_spec.py) reads each entity's columns
// as text up to the next entity.
//
// Sources: tables and columns come from SDD lines 810 to 828 and from the L327 schema
// (civic_record.schema.json, v0.1). Identifiers, keys, column types and the foreign keys are
// the planner's proposals, because the SDD marks them unsettled (SDD line 802).
// See STORAGE_DESIGN.md for the line-by-line mapping.

/** SDD line 812: jurisdiction (name, kind). `kind` is a proposal (SDD line 812). */
@Entity(
    tableName = "jurisdiction",
    indices = [Index(value = ["name"], unique = true)],
)
data class JurisdictionEntity(
    @PrimaryKey(autoGenerate = true) @ColumnInfo(name = "id") val id: Long = 0,
    @ColumnInfo(name = "name") val name: String,
    @ColumnInfo(name = "kind") val kind: String? = null,
)

/** SDD line 823: interest_profile (interest kind, interest text). Stored only on the device. */
@Entity(tableName = "interest_profile")
data class InterestProfileEntity(
    @PrimaryKey(autoGenerate = true) @ColumnInfo(name = "id") val id: Long = 0,
    @ColumnInfo(name = "interest_kind") val interestKind: String,
    @ColumnInfo(name = "interest_text") val interestText: String,
)

/**
 * SDD line 816: source_artifact (source URL, content hash); source_id and retrieved_at from L327.
 * `fetch_event_id` keeps SDD line 828's link (fetch events yield artifacts). It has no declared
 * foreign key and is null for a record stored outside a retrieval.
 */
@Entity(
    tableName = "source_artifact",
    foreignKeys = [
        ForeignKey(
            entity = JurisdictionEntity::class,
            parentColumns = ["id"],
            childColumns = ["jurisdiction_id"],
            onDelete = ForeignKey.CASCADE,
        ),
    ],
    indices = [
        Index(value = ["jurisdiction_id"]),
        Index(value = ["source_id"]),
        Index(value = ["fetch_event_id"]),
    ],
)
data class SourceArtifactEntity(
    @PrimaryKey(autoGenerate = true) @ColumnInfo(name = "id") val id: Long = 0,
    @ColumnInfo(name = "jurisdiction_id") val jurisdictionId: Long,
    @ColumnInfo(name = "source_id") val sourceId: String,
    @ColumnInfo(name = "source_url") val sourceUrl: String,
    @ColumnInfo(name = "retrieved_at") val retrievedAt: String,
    @ColumnInfo(name = "content_hash") val contentHash: String? = null,
    @ColumnInfo(name = "fetch_event_id") val fetchEventId: Long? = null,
)

/** SDD line 819: agenda_item (item identifier, title, text), linked to its artifact as evidence (SDD line 828). */
@Entity(
    tableName = "agenda_item",
    foreignKeys = [
        ForeignKey(
            entity = SourceArtifactEntity::class,
            parentColumns = ["id"],
            childColumns = ["source_artifact_id"],
            onDelete = ForeignKey.CASCADE,
        ),
    ],
    indices = [Index(value = ["source_artifact_id"])],
)
data class AgendaItemEntity(
    @PrimaryKey(autoGenerate = true) @ColumnInfo(name = "id") val id: Long = 0,
    @ColumnInfo(name = "source_artifact_id") val sourceArtifactId: Long,
    @ColumnInfo(name = "item_identifier") val itemIdentifier: String? = null,
    @ColumnInfo(name = "title") val title: String? = null,
    @ColumnInfo(name = "text") val text: String? = null,
)
