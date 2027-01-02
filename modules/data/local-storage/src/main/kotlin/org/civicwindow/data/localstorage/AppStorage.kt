package org.civicwindow.data.localstorage

import android.content.Context
import androidx.room.Room
import java.io.Closeable

// The search needs the time of a source's last success. Neither the time given as `now` nor the
// threshold changes it, so any valid value serves. Who sets the real threshold is open
// (OUTCOMES_DESIGN.md).
private const val ANY_TIME = "2000-01-01T00:00:00Z"

/** The app's storage: three interfaces over one database file. [close] closes the file. */
class AppStorage internal constructor(
    val storage: LocalStorage,
    val log: RetrievalLog,
    val search: RecordSearch,
    private val closeFile: () -> Unit
) : Closeable {
    override fun close() = closeFile()
}

/**
 * Opens the app's database file, [LocalDatabase.FILE_NAME], and creates it when it isn't there.
 *
 * Each call opens the file anew. The app calls this once, and its application object keeps the
 * one instance for as long as the process lives. The file is opened at the first read or write.
 */
fun openLocalStorage(context: Context): AppStorage {
    val database = Room.databaseBuilder(
        context.applicationContext,
        LocalDatabase::class.java,
        LocalDatabase.FILE_NAME
    ).build()
    val storage = RoomLocalStorage(database.dao(), database.filterDao(), database.fetchEventDao())
    val refresh = RetrievalLogRefreshLookup(storage, { ANY_TIME }, staleAfterSeconds = 0)
    val search = RoomRecordSearch(database.searchDao(), refresh)
    return AppStorage(storage, storage, search, database::close)
}
