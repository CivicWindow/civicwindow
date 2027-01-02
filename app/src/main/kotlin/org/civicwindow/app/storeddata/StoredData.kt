package org.civicwindow.app.storeddata

/**
 * A kind of data that the app stores. Earlier versions of a record count as records, and a place
 * that a record brought along counts as a jurisdiction.
 */
enum class StoredKind {
    INTERESTS,
    JURISDICTIONS,
    RECORDS
}

/** What the app holds, by kind. */
sealed interface StoredData {
    /**
     * Something is stored.
     *
     * @property kinds the kinds of which something is stored; [StoredDataControl] never gives an
     * empty set.
     */
    data class Kinds(val kinds: Set<StoredKind>) : StoredData

    /** Nothing of the three kinds is stored. */
    data object NothingStored : StoredData

    /** The storage can't be read. */
    data object Unreadable : StoredData
}

/** How a confirmed deletion ended. No result holds an exception or anything read from storage. */
sealed interface DeletionResult {
    /** The deletion returned, and nothing of the three kinds is left. */
    data object Deleted : DeletionResult

    /** No question stood, so nothing was called. */
    data object NotAsked : DeletionResult

    /** The deletion failed. */
    data object Failed : DeletionResult

    /**
     * The deletion returned, but something is still there.
     *
     * @property kinds the kinds of which something is left; [StoredDataControl] never gives an
     * empty set.
     */
    data class SomethingLeft(val kinds: Set<StoredKind>) : DeletionResult

    /** The deletion returned, but the storage couldn't be read afterwards. */
    data object NotChecked : DeletionResult
}
