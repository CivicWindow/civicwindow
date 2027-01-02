package org.civicwindow.interests

/**
 * The list of the user's interests: it lists, adds, changes and deletes them through [store].
 * [add] and [change] check the rules of the interest profile contract first, so a refused interest
 * reaches no call of the store.
 */
class InterestList(private val store: InterestStore) {
    /** Gives the stored interests. */
    suspend fun interests(): List<Interest> = store.list()

    /** Adds an interest of [kind] with [text], or refuses it with the first rule it breaks. */
    suspend fun add(kind: String, text: String): InterestResult {
        interestRefusal(kind, text)?.let { return InterestResult.Refused(it) }
        return InterestResult.Done(store.add(kindOf(kind), text))
    }

    /** Changes the interest [id] to [kind] and [text]; it keeps its id. */
    suspend fun change(id: String, kind: String, text: String): InterestResult {
        interestRefusal(kind, text)?.let { return InterestResult.Refused(it) }
        return resultFor(id, store.change(id, kindOf(kind), text))
    }

    /** Deletes the interest [id]. */
    suspend fun delete(id: String): InterestResult = resultFor(id, store.remove(id))

    private fun resultFor(id: String, found: Boolean): InterestResult =
        if (found) InterestResult.Done(id) else InterestResult.NotFound

    // Called only after the rules passed, so the word is one of the kinds.
    private fun kindOf(wireName: String): InterestKind =
        InterestKind.entries.first { it.wireName == wireName }
}
