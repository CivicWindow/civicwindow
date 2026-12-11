package org.civicwindow.data.statelegislative

// Not compiled by any role build until BLD-1 and this module's build file are both merged.
// No network import.
//
// What the connector is handed. It reads no file, environment variable or build setting itself.

/**
 * Returns the Open States key, or null when there is none. Where the app gets it on a device is
 * OI-1 (the Android side). A key built into a shipped app can be extracted.
 */
fun interface KeyProvider {
    suspend fun key(): String?
}

/** One GET. [headers] holds the key; its toString shows the address only. */
class HttpRequest(val url: String, val headers: Map<String, String>) {
    override fun toString(): String = "HttpRequest($url)"
}

/** One reply. A 3xx is a reply too: the transport must not follow redirects. */
class HttpReply(val status: Int, val body: ByteArray)

/**
 * Sends one request and returns its reply, off the caller's thread. It must not follow
 * redirects, add query parts or log headers. It throws [TransportException] when no reply came.
 * No HTTP library is in the catalog (the build plan keeps HTTP out); the binding is the app's.
 */
fun interface HttpTransport {
    suspend fun send(request: HttpRequest): HttpReply
}

/** The current UTC time as `YYYY-MM-DDThh:mm:ssZ`. */
fun interface UtcClock {
    fun now(): String
}

/**
 * The bulk file as the connector receives it: bytes, and when it was obtained (never when it was
 * parsed). Who downloads it is OI-2 (the owner, within HA-20).
 */
class BulkFile(val data: ByteArray, val obtainedAt: String)

/**
 * One state and session. WAITS P-1 (L326 decides the state): no value is set in this module.
 * [pageSize] is the `per_page` asked; the API states no maximum.
 */
data class OpenStatesEntry(
    val stateName: String,
    val jurisdiction: String,
    val session: String,
    val pageSize: Int,
)

/** The bulk CSV header of each field. WAITS input 48: [EMPTY] until L325 reads the headers. */
data class BulkColumns(val id: String, val identifier: String, val title: String) {
    companion object {
        val EMPTY: BulkColumns? = null
    }
}

enum class CollectPath(val text: String) {
    API("api"),
    BULK("bulk"),
    NONE("none"),
}
