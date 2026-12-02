package org.civicwindow.data.localstorage

import androidx.room.Database
import androidx.room.RoomDatabase

// DRAFT (L329 Phase A). Written, never compiled.
//
// Room schema version 1 with an exported schema (ruling OI-5). There is no migration code:
// version 1 has nothing to migrate from. The schema JSON is written by a build, and the folder it
// goes to is a build setting; both belong to BL-PRJ-009, so nothing here sets that folder.

@Database(
    entities = [
        JurisdictionEntity::class,
        InterestProfileEntity::class,
        SourceArtifactEntity::class,
        AgendaItemEntity::class,
    ],
    version = 1,
    exportSchema = true,
)
abstract class LocalDatabase : RoomDatabase() {
    abstract fun dao(): LocalStorageDao

    companion object {
        const val SCHEMA_VERSION = 1
        const val FILE_NAME = "civicwindow_local.db"
    }
}
