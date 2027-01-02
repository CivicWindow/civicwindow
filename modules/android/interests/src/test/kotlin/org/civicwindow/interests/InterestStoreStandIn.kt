package org.civicwindow.interests

/**
 * A store in memory that stands in for Data's storage in these tests: nothing is written to a
 * device. It gives the ids `stand-in-1`, `stand-in-2` and so on, and never gives one again.
 * [calls] counts every call of the store.
 */
class InterestStoreStandIn : InterestStore {
    private val stored = LinkedHashMap<String, Interest>()
    private var given = 0

    var calls = 0
        private set

    override suspend fun list(): List<Interest> {
        calls++
        return stored.values.toList()
    }

    override suspend fun add(kind: InterestKind, text: String): String {
        calls++
        given++
        val id = "stand-in-$given"
        stored[id] = Interest(id, kind, text)
        return id
    }

    override suspend fun change(id: String, kind: InterestKind, text: String): Boolean {
        calls++
        if (id !in stored) return false
        stored[id] = Interest(id, kind, text)
        return true
    }

    override suspend fun remove(id: String): Boolean {
        calls++
        return stored.remove(id) != null
    }
}
