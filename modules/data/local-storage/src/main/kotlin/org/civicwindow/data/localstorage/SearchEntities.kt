package org.civicwindow.data.localstorage

import androidx.room.ColumnInfo
import androidx.room.Entity
import androidx.room.ForeignKey
import androidx.room.Fts4
import androidx.room.FtsOptions
import androidx.room.Index
import androidx.room.PrimaryKey

// DRAFT (L332 Phase A). Written, never compiled. Room annotations are unverified [GK].
//
// This file holds only the two search entities: the offline check
// (check_local_storage_spec.py) reads each entity's columns as text up to the next entity, so the
// full-text annotation stands above the entity annotation.
//
// agenda_item_fts is a full-text index over agenda_item.title and agenda_item.text with
// agenda_item as its content table. Room is expected to create the triggers that keep the two in
// step on insert, update and delete [GK: unverified until a compile and a device run].
// The unicode61 tokenizer is expected to fold case beyond ASCII [GK: unverified on API 26].
//
// record_embedding is keyed by the pair (model_sha256, companions_sha256), never by a model name.
// Their exact text form comes with the contracts types (OI-0); here each is a non-blank text.

/** The full-text index over the title and text of an agenda item. Its rowid is the item's id. */
@Fts4(contentEntity = AgendaItemEntity::class, tokenizer = FtsOptions.TOKENIZER_UNICODE61)
@Entity(tableName = "agenda_item_fts")
data class AgendaItemFtsEntity(
    @ColumnInfo(name = "title") val title: String?,
    @ColumnInfo(name = "text") val text: String?,
)

/**
 * One embedding of an agenda item under one pair: the model's hash and the companions' digest.
 * The vector is 32-bit floats, little-endian, so its size is `dimension × 4` bytes. No model and
 * no dimension is chosen here (L121). An item has at most one embedding per pair; the row goes
 * with its item, and so with the item's artifact, by cascade.
 */
@Entity(
    tableName = "record_embedding",
    foreignKeys = [
        ForeignKey(
            entity = AgendaItemEntity::class,
            parentColumns = ["id"],
            childColumns = ["agenda_item_id"],
            onDelete = ForeignKey.CASCADE,
        ),
    ],
    indices = [
        Index(value = ["agenda_item_id", "model_sha256", "companions_sha256"], unique = true),
        Index(value = ["model_sha256", "companions_sha256"]),
    ],
)
class RecordEmbeddingEntity(
    @PrimaryKey(autoGenerate = true) @ColumnInfo(name = "id") val id: Long = 0,
    @ColumnInfo(name = "agenda_item_id") val agendaItemId: Long,
    @ColumnInfo(name = "model_sha256") val modelSha256: String,
    @ColumnInfo(name = "companions_sha256") val companionsSha256: String,
    @ColumnInfo(name = "dimension") val dimension: Int,
    @ColumnInfo(name = "vector") val vector: ByteArray,
)
