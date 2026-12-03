package org.civicwindow.data.localstorage

import androidx.room.Database
import androidx.room.RoomDatabase

// DRAFT (L340 Phase A, part J). Written, never compiled.
//
// Whole-file draft of L329's LocalDatabase.kt (L329 draft sha256 2e2603a9...) with ONE addition:
// the filterDao() accessor. No entity, no column and no version change: Room schema version 1
// with exportSchema = true, no migration code.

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

    abstract fun filterDao(): FilterDao

    companion object {
        const val SCHEMA_VERSION = 1
        const val FILE_NAME = "civicwindow_local.db"
    }
}
