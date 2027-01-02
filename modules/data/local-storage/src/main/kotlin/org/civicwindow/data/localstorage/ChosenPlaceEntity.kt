package org.civicwindow.data.localstorage

import androidx.room.ColumnInfo
import androidx.room.Entity
import androidx.room.PrimaryKey

/**
 * A place the user chose (L311), with the name and the kind handed over. No foreign key joins it
 * to `jurisdiction`: that table holds every place a record names, chosen or not.
 */
@Entity(tableName = "chosen_place")
data class ChosenPlaceEntity(
    @PrimaryKey @ColumnInfo(name = "name") val name: String,
    @ColumnInfo(name = "kind") val kind: String? = null
)
