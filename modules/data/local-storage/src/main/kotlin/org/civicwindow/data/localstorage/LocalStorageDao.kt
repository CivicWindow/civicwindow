package org.civicwindow.data.localstorage

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.Query
import androidx.room.Transaction
import androidx.room.Update

// L329; L333 adds the fetch_event insert, storeRetrievalRows and its delete line; L330 makes the
// record insert inside storeRetrievalRows insert-if-absent; L332 adds the delete lines of
// record_embedding and agenda_item_fts; L311 adds the calls for chosen_place. STORAGE_DESIGN.md
// says what is tested and what isn't.
//
// deleteAll() is the one call that deletes everything the app keeps. It runs one
// `DELETE FROM <table>` query per entity, in one transaction, children first. The offline check
// reads these `@Query("DELETE FROM ...")` lines as text and fails when the set of tables here
// differs from the set of entities: a table added later without a delete line is caught.
//
// L332's order: record_embedding, then agenda_item_fts, both before agenda_item. The vectors are
// agenda_item's children; the full-text table reads agenda_item to remove an entry, so it is
// cleared while its content rows still exist [GK]. Whether Room's delete trigger, which then
// fires for entries already removed, leaves the index sound is unverified (an open item).

@Dao
abstract class LocalStorageDao {
    @Insert
    abstract suspend fun insertJurisdiction(row: JurisdictionEntity): Long

    @Query("SELECT * FROM jurisdiction WHERE name = :name LIMIT 1")
    abstract suspend fun findJurisdictionByName(name: String): JurisdictionEntity?

    @Query("SELECT * FROM jurisdiction ORDER BY name")
    abstract suspend fun listJurisdictions(): List<JurisdictionEntity>

    @Insert
    abstract suspend fun insertChosenPlace(row: ChosenPlaceEntity)

    @Query("SELECT * FROM chosen_place WHERE name = :name")
    abstract suspend fun findChosenPlace(name: String): ChosenPlaceEntity?

    @Query("SELECT * FROM chosen_place ORDER BY name")
    abstract suspend fun listChosenPlaces(): List<ChosenPlaceEntity>

    @Insert
    abstract suspend fun insertInterest(row: InterestProfileEntity): Long

    @Query("SELECT * FROM interest_profile ORDER BY id")
    abstract suspend fun listInterests(): List<InterestProfileEntity>

    /** Replaces the row with the same id. Returns the number of rows changed, 0 or 1. */
    @Update
    abstract suspend fun updateInterest(row: InterestProfileEntity): Int

    /** Deletes one interest. Returns the number of rows deleted, 0 or 1. */
    @Query("DELETE FROM interest_profile WHERE id = :id")
    abstract suspend fun deleteInterest(id: Long): Int

    @Insert
    abstract suspend fun insertSourceArtifact(row: SourceArtifactEntity): Long

    @Query("SELECT * FROM source_artifact ORDER BY id")
    abstract suspend fun listSourceArtifacts(): List<SourceArtifactEntity>

    @Query(
        "SELECT COUNT(*) FROM source_artifact WHERE jurisdiction_id = :jurisdictionId " +
            "AND source_id = :sourceId AND content_hash = :contentHash"
    )
    abstract suspend fun countIdenticalArtifacts(
        jurisdictionId: Long,
        sourceId: String,
        contentHash: String
    ): Int

    @Insert
    abstract suspend fun insertAgendaItem(row: AgendaItemEntity): Long

    @Query("SELECT * FROM agenda_item ORDER BY id")
    abstract suspend fun listAgendaItems(): List<AgendaItemEntity>

    @Insert
    abstract suspend fun insertFetchEvent(row: FetchEventEntity): Long

    @Query("DELETE FROM record_embedding")
    abstract suspend fun deleteRecordEmbeddings()

    @Query("DELETE FROM agenda_item_fts")
    abstract suspend fun deleteAgendaItemFts()

    @Query("DELETE FROM agenda_item")
    abstract suspend fun deleteAgendaItems()

    @Query("DELETE FROM source_artifact")
    abstract suspend fun deleteSourceArtifacts()

    @Query("DELETE FROM fetch_event")
    abstract suspend fun deleteFetchEvents()

    @Query("DELETE FROM interest_profile")
    abstract suspend fun deleteInterestProfiles()

    @Query("DELETE FROM jurisdiction")
    abstract suspend fun deleteJurisdictions()

    @Query("DELETE FROM chosen_place")
    abstract suspend fun deleteChosenPlaces()

    /**
     * Finds the jurisdiction by name or creates it, in one transaction. The unique index on
     * `jurisdiction.name` (Entities.kt) backs the "same name changes nothing" rule.
     */
    @Transaction
    open suspend fun storeJurisdictionRow(name: String, kind: String?): Long {
        val existing = findJurisdictionByName(name)
        if (existing != null) {
            return existing.id
        }
        return insertJurisdiction(JurisdictionEntity(name = name, kind = kind))
    }

    /** Saves a chosen place, in one transaction. A name that is there already stays as it is. */
    @Transaction
    open suspend fun storeChosenPlaceRow(row: ChosenPlaceEntity) {
        if (findChosenPlace(row.name) == null) {
            insertChosenPlace(row)
        }
    }

    /**
     * Stores one record in one transaction: the jurisdiction (found or created), the artifact row,
     * and the agenda item when any item field is present. All rows are written or none is. The
     * caller of this function has already checked `record.fetchEventId` (RoomLocalStorage).
     */
    @Transaction
    open suspend fun storeRecordRows(record: StoredRecord) {
        val jurisdictionId = storeJurisdictionRow(record.municipality, record.jurisdictionKind)
        val artifactId = insertSourceArtifact(
            SourceArtifactEntity(
                jurisdictionId = jurisdictionId,
                sourceId = record.sourceId,
                sourceUrl = record.sourceLink,
                retrievedAt = record.retrievedAt,
                contentHash = record.contentHash,
                fetchEventId = record.fetchEventId
            )
        )
        val hasItem = record.itemIdentifier != null || record.title != null || record.text != null
        if (hasItem) {
            insertAgendaItem(
                AgendaItemEntity(
                    sourceArtifactId = artifactId,
                    itemIdentifier = record.itemIdentifier,
                    title = record.title,
                    text = record.text
                )
            )
        }
    }

    /**
     * Stores a record unless an identical one is held: the same jurisdiction, `source_id` and
     * content hash. A held record is left as it is, so its first `retrieved_at` and
     * `fetch_event_id` stay. A record with no content hash cannot be judged and is always stored.
     */
    @Transaction
    open suspend fun storeRecordRowsIfAbsent(record: StoredRecord) {
        val hash = record.contentHash
        if (hash != null) {
            val jurisdictionId = storeJurisdictionRow(record.municipality, record.jurisdictionKind)
            if (countIdenticalArtifacts(jurisdictionId, record.sourceId, hash) > 0) {
                return
            }
        }
        storeRecordRows(record)
    }

    /**
     * Stores one retrieval in one transaction: the event, then each record that is not already
     * held, with the event's identifier. All rows are written or none is.
     */
    @Transaction
    open suspend fun storeRetrievalRows(
        event: FetchEventEntity,
        records: List<StoredRecord>
    ): Long {
        val eventId = insertFetchEvent(event)
        for (record in records) {
            storeRecordRowsIfAbsent(record.copy(fetchEventId = eventId))
        }
        return eventId
    }

    /**
     * Deletes every table, children first: `record_embedding`, `agenda_item_fts`, `agenda_item`,
     * `source_artifact`, `fetch_event`, `interest_profile`, `jurisdiction` (L332's order), and
     * last `chosen_place`, which no other table refers to.
     */
    @Transaction
    open suspend fun deleteAll() {
        deleteRecordEmbeddings()
        deleteAgendaItemFts()
        deleteAgendaItems()
        deleteSourceArtifacts()
        deleteFetchEvents()
        deleteInterestProfiles()
        deleteJurisdictions()
        deleteChosenPlaces()
    }
}
