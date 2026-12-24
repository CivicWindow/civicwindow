package org.civicwindow.data.statelegislative.livecheck

import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL
import java.util.concurrent.atomic.AtomicInteger
import javax.net.ssl.HttpsURLConnection
import org.civicwindow.data.statelegislative.HttpReply
import org.civicwindow.data.statelegislative.HttpRequest
import org.civicwindow.data.statelegislative.HttpTransport
import org.civicwindow.data.statelegislative.OpenStatesClient
import org.civicwindow.data.statelegislative.TransportException

// The one place of the real-data check that opens a connection. Everything that can be refused
// is refused before a connection is opened. Time, waiting and the opening of a connection are
// parameters, so a test can hand over a made-up clock and a plain connection to a local server.

/** The real way to open a connection: always an HTTPS one. */
internal fun openHttps(url: URL): HttpURLConnection = url.openConnection() as HttpsURLConnection

/** The real clock: milliseconds from a start that only moves forward. */
internal fun realMillis(): Long = System.nanoTime() / NANOS_PER_MILLI

/** The real wait. */
internal fun realPause(millis: Long) {
    Thread.sleep(millis)
}

private const val NANOS_PER_MILLI = 1_000_000L

/**
 * Sends GET requests one at a time: at least [SPACING_MILLIS] between the starts of two requests,
 * at most [REQUEST_LIMIT] requests, no retry, no redirect, no cache. After a rate-limited answer
 * no further request is sent.
 */
class LiveTransport(
    private val openConnection: (URL) -> HttpURLConnection = ::openHttps,
    private val clock: () -> Long = ::realMillis,
    private val pause: (Long) -> Unit = ::realPause
) : HttpTransport {
    private val sent = AtomicInteger(0)
    private var lastStart: Long? = null

    @Volatile
    private var rateLimited = false

    /** The requests this program started. A repeat that the JDK makes by itself is not counted. */
    val requestsSent: Int
        get() = sent.get()

    /** The reason this transport ended the run itself, or null while it has not. */
    @Volatile
    var stopReason: String? = null
        private set

    override suspend fun send(request: HttpRequest): HttpReply {
        val url = allowedUrl(request.url)
        if (rateLimited) throw TransportException()
        if (sent.get() >= REQUEST_LIMIT) {
            stopReason = REASON_REQUEST_LIMIT
            throw TransportException()
        }
        waitForTurn()
        lastStart = clock()
        sent.incrementAndGet()
        return exchange(url, request.headers)
    }

    private fun allowedUrl(address: String): URL {
        if (!OpenStatesClient.isAllowedAddress(address) || !address.startsWith("https://")) {
            throw TransportException()
        }
        return try {
            URI(address).toURL()
        } catch (error: IOException) {
            throw TransportException()
        }
    }

    private fun waitForTurn() {
        val previous = lastStart ?: return
        while (true) {
            val remaining = previous + SPACING_MILLIS - clock()
            if (remaining <= 0L) return
            pause(remaining)
        }
    }

    private fun exchange(url: URL, headers: Map<String, String>): HttpReply {
        var connection: HttpURLConnection? = null
        try {
            val opened = openConnection(url)
            connection = opened
            opened.requestMethod = "GET"
            opened.instanceFollowRedirects = false
            opened.useCaches = false
            opened.connectTimeout = CONNECT_TIMEOUT_MILLIS
            opened.readTimeout = READ_TIMEOUT_MILLIS
            for ((name, value) in headers) {
                opened.setRequestProperty(name, value)
            }
            opened.setRequestProperty("Connection", "close")
            val status = opened.responseCode
            if (status == RATE_LIMITED) rateLimited = true
            val body = if (status == 200) readBody(opened) else ByteArray(0)
            return HttpReply(status, body)
        } catch (error: IOException) {
            throw TransportException()
        } finally {
            connection?.disconnect()
        }
    }

    private fun readBody(connection: HttpURLConnection): ByteArray {
        connection.inputStream.use { stream ->
            val collected = ByteArrayOutputStream()
            val buffer = ByteArray(BUFFER_BYTES)
            while (true) {
                val count = stream.read(buffer)
                if (count < 0) break
                collected.write(buffer, 0, count)
                if (collected.size() > MAX_BODY_BYTES) throw TransportException()
            }
            return collected.toByteArray()
        }
    }

    companion object {
        /** The most requests that may reach the host, counting any the JDK repeats by itself. */
        const val WIRE_PLACES = 20

        /** How many of those places one request of this program may take. */
        const val PLACES_PER_REQUEST = 2
        const val REQUEST_LIMIT = WIRE_PLACES / PLACES_PER_REQUEST
        const val SPACING_MILLIS = 6_000L
        const val REASON_REQUEST_LIMIT = "request_limit"
        private const val CONNECT_TIMEOUT_MILLIS = 5_000
        private const val READ_TIMEOUT_MILLIS = 10_000
        private const val MAX_BODY_BYTES = 4 * 1024 * 1024
        private const val BUFFER_BYTES = 8 * 1024
        private const val RATE_LIMITED = 429
    }
}
