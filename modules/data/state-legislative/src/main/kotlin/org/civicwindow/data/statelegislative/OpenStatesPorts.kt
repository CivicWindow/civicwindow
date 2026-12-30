package org.civicwindow.data.statelegislative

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
 * One state and session. The settled one (ADR 0010) is [WISCONSIN_2023_2024].
 * [pageSize] is the `per_page` asked; the API states no maximum.
 */
data class OpenStatesEntry(
    val stateName: String,
    val jurisdiction: String,
    val session: String,
    val pageSize: Int
) {
    companion object {
        /** The session is the API's identifier in both L325 runs (run_report.json, line 10). */
        val WISCONSIN_2023_2024 = OpenStatesEntry("Wisconsin", "Wisconsin", "2023", 10)
    }
}

/**
 * The bulk CSV header of each field. [OPEN_STATES_CSV] holds the real headers
 * (OPENSTATES_SOURCE_NOTES.md, lines 82, 84 and 85). [EMPTY] maps nothing.
 */
data class BulkColumns(val id: String, val identifier: String, val title: String) {
    companion object {
        val OPEN_STATES_CSV = BulkColumns("id", "identifier", "title")
        val EMPTY: BulkColumns? = null
    }
}

enum class CollectPath(val text: String) {
    API("api"),
    BULK("bulk"),
    NONE("none")
}
