package org.civicwindow.interests

/**
 * What the interest list needs from the storage.
 *
 * By the contract (`contracts/interest_profile_contract.md`, section 2): the storage gives the id,
 * as text; a change keeps it; the id of a removed interest is never given to another one.
 *
 * Assumed, until the storage's own calls can be read (issue #460): the names and types of the four
 * calls, and that [change] and [remove] give false for an unknown id. Issue #68 fits the two
 * together.
 */
interface InterestStore {
    /** Gives the stored interests. */
    suspend fun list(): List<Interest>

    /** Stores a new interest and gives the id the storage gave it. */
    suspend fun add(kind: InterestKind, text: String): String

    /** Replaces the kind and text of the interest [id]; false when no interest has that id. */
    suspend fun change(id: String, kind: InterestKind, text: String): Boolean

    /** Removes the interest [id]; false when no interest has that id. */
    suspend fun remove(id: String): Boolean
}
