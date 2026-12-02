package org.civicwindow.data.localstorage

// DRAFT (L329 Phase A). Written, never compiled.
//
// The storage interface: store and read jurisdictions, interests and records, and one deleteAll
// call that deletes everything the app keeps (row L329).
//
// A StoredRecord holds exactly the L327 civic-record fields that have a column (v0.1). The three
// L327 properties with no column (official_page_link, body_name, meeting_date) are not here, so a
// caller cannot hand over a value that would be dropped without notice. See column_map.json for
// the reason each has no column. Mapping a connector's civic record to a StoredRecord is the
// caller's job (L332 and later), not this module's.

/** A jurisdiction the user selected or a record belongs to. `kind` is a proposal (SDD line 812). */
data class Jurisdiction(
    val name: String,
    val kind: String? = null,
)

/** An interest the user entered, stored only on the device (SDD line 823). */
data class Interest(
    val kind: String,
    val text: String,
)

/** One civic record as stored: an artifact row plus, when any item field is present, one agenda item. */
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
)

interface LocalStorage {
    /** Stores a jurisdiction (the user's selection). Storing the same name again changes nothing. */
    suspend fun storeJurisdiction(jurisdiction: Jurisdiction)

    suspend fun listJurisdictions(): List<Jurisdiction>

    suspend fun storeInterest(interest: Interest)

    suspend fun listInterests(): List<Interest>

    /** Stores a record. Its jurisdiction is created when it does not exist yet. */
    suspend fun storeRecord(record: StoredRecord)

    suspend fun listRecords(): List<StoredRecord>

    /** Deletes everything the app keeps: after it returns, every table is empty. */
    suspend fun deleteAll()
}
