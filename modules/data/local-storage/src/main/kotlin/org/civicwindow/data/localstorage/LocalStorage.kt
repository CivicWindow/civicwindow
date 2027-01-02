package org.civicwindow.data.localstorage

// L340, part J; L333 adds storeRetrieval and StoredRecord.fetchEventId, L311 the chosen places.
// STORAGE_DESIGN.md says what is tested and what isn't.
//
// The storage interface: store and read jurisdictions, chosen places, interests and records, and
// one deleteAll call that deletes everything the app keeps (row L329). The retrieval log is
// RetrievalLog.kt.
//
// A StoredRecord holds the L327 civic-record fields that have a column (v0.2), and the identifier
// of the retrieval that brought it. The three L327 properties with no column (official_page_link,
// body_name, meeting_date) are not here, so a caller cannot hand over a value that would be
// dropped without notice. See column_map.json for the reason each has no column. Mapping a
// connector's civic record to a StoredRecord is the caller's job (L332 and later), not this
// module's.

/** A jurisdiction the user selected or a record belongs to. `kind` is a proposal (SDD line 812). */
data class Jurisdiction(val name: String, val kind: String? = null)

/** An interest the user entered, stored only on the device (SDD line 823). */
data class Interest(val kind: String, val text: String)

/** A stored interest. This module gives `id`; a reader passes it back and does not parse it. */
data class StoredInterest(val id: String, val kind: String, val text: String)

/**
 * One civic record as stored: an artifact row plus, when any item field is present, one agenda
 * item. `fetchEventId` is set by this module when the record is read; pass it to
 * `RetrievalLog.sourceKeyOfEvent`. A record handed in to be stored leaves it null.
 */
data class StoredRecord(
    val municipality: String,
    val sourceId: String,
    val sourceLink: String,
    val retrievedAt: String,
    val contentHash: String? = null,
    val jurisdictionKind: String? = null,
    val itemIdentifier: String? = null,
    val title: String? = null,
    val text: String? = null,
    val fetchEventId: Long? = null
)

interface LocalStorage {
    /**
     * Stores a jurisdiction. Storing the same name again changes nothing. It doesn't make the
     * place a chosen one: [choosePlace] does.
     */
    suspend fun storeJurisdiction(jurisdiction: Jurisdiction)

    suspend fun listJurisdictions(): List<Jurisdiction>

    /**
     * Saves a place the user chose, with the name and the kind handed over. Choosing the same name
     * again changes nothing. A record of the place, stored before or after, changes nothing here.
     */
    suspend fun choosePlace(place: Jurisdiction)

    /** The places the user chose, by name. A place that only a record names isn't in the list. */
    suspend fun listChosenPlaces(): List<Jurisdiction>

    /**
     * Stores an interest and returns its identifier. An interest that breaks a rule of
     * contracts/interest_profile_contract.md, section 2, is refused ([InterestRefusedException]).
     */
    suspend fun storeInterest(interest: Interest): String

    /** The stored interests with their identifiers, oldest first. */
    suspend fun listInterests(): List<StoredInterest>

    /**
     * Gives the interest with this identifier a new kind and text and keeps the identifier.
     * Returns false, and changes nothing, when no stored interest has it. Refuses what
     * [storeInterest] refuses.
     */
    suspend fun changeInterest(id: String, interest: Interest): Boolean

    /** Removes the interest with this identifier and no other. False when none has it. */
    suspend fun removeInterest(id: String): Boolean

    /**
     * Stores a record outside a retrieval. Its jurisdiction is created when it does not exist yet.
     * A record with a `fetchEventId` is refused (CALLER_SET_FETCH_EVENT_ID).
     */
    suspend fun storeRecord(record: StoredRecord)

    /**
     * Stores one retrieval and its records in one transaction, the event first, and returns the
     * event's identifier. All rows are written or none is. `event.recordCount` must equal the
     * number of records, and no record may carry a `fetchEventId`.
     */
    suspend fun storeRetrieval(event: FetchEvent, records: List<StoredRecord>): Long

    suspend fun listRecords(): List<StoredRecord>

    /**
     * Returns the stored records that match [filter], in storage order. A filter that is not set
     * does not constrain; no match is an empty list, not an error. Reads the local database only.
     */
    suspend fun filterRecords(filter: RecordFilter): List<StoredRecord>

    /** Deletes everything the app keeps: after it returns, every table is empty. */
    suspend fun deleteAll()
}
