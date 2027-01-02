package org.civicwindow.data.localstorage

import androidx.room.Database
import androidx.room.RoomDatabase

// L333; L332 adds the agenda_item_fts and record_embedding entities and the searchDao() accessor,
// L311 the chosen_place entity. STORAGE_DESIGN.md says what is tested and what isn't.
//
// L333 adds the fetch_event entity and the fetchEventDao() accessor. The schema stays at version 1,
// edited in place, with exportSchema = true and no migration code, until the first release (PM
// ruling, PM_RULINGS_data_schema_L361_roster.md row 1). There is no fallbackToDestructiveMigration:
// a test device with the older file is reinstalled.

@Database(
    entities = [
        JurisdictionEntity::class,
        InterestProfileEntity::class,
        SourceArtifactEntity::class,
        AgendaItemEntity::class,
        FetchEventEntity::class,
        AgendaItemFtsEntity::class,
        RecordEmbeddingEntity::class,
        ChosenPlaceEntity::class
    ],
    version = 1,
    exportSchema = true
)
abstract class LocalDatabase : RoomDatabase() {
    abstract fun dao(): LocalStorageDao

    abstract fun filterDao(): FilterDao

    abstract fun fetchEventDao(): FetchEventDao

    abstract fun searchDao(): SearchDao

    companion object {
        const val SCHEMA_VERSION = 1
        const val FILE_NAME = "civicwindow_local.db"
    }
}
