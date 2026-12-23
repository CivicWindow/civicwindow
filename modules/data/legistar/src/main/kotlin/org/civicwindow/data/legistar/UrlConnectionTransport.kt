package org.civicwindow.data.legistar

import java.io.ByteArrayOutputStream
import java.io.EOFException
import java.io.IOException
import java.net.HttpURLConnection
import java.net.ProtocolException
import java.net.Proxy
import java.net.SocketTimeoutException
import java.net.URI
import java.net.URISyntaxException
import java.net.URL
import java.util.concurrent.TimeUnit
import javax.net.ssl.HttpsURLConnection

/**
 * A [LegistarTransport] over [HttpURLConnection].
 *
 * It opens HTTPS addresses only, follows no redirect, uses no proxy, sends no credential and
 * keeps the platform's certificate checks. It sends each request once: the second GET that Java
 * sends by itself is refused (see [sendOnce]). One deadline covers the whole request; one
 * blocking step can still overrun it by at most that step's own timeout, and the name lookup
 * may not be bounded. Nothing is thrown. [open] and [nanoTime] are replaced in tests.
 */
class UrlConnectionTransport(
    private val open: (URL) -> HttpURLConnection = ::openDirect,
    private val nanoTime: () -> Long = System::nanoTime
) : LegistarTransport {
    override fun get(url: String, timeoutMillis: Long, readLimit: Int): TransportResult {
        val target = httpsUrl(url) ?: return failed(TransportFailure.NETWORK_ERROR)
        val deadline = nanoTime() + TimeUnit.MILLISECONDS.toNanos(timeoutMillis)
        var connection: HttpURLConnection? = null
        return try {
            connection = open(target)
            if (connection is HttpsURLConnection) sendOnce(connection)
            exchange(connection, deadline, readLimit)
        } catch (_: SocketTimeoutException) {
            failed(TransportFailure.TIMEOUT)
        } catch (_: IOException) {
            failed(TransportFailure.NETWORK_ERROR)
        } catch (_: RuntimeException) {
            // A security error, or an address or header the platform refuses.
            failed(TransportFailure.NETWORK_ERROR)
        } finally {
            connection?.disconnect()
        }
    }

    /** The address, if it is HTTPS, names a host and holds no user information. */
    private fun httpsUrl(url: String): URL? = try {
        val uri = URI(url)
        val usable =
            "https".equals(uri.scheme, ignoreCase = true) &&
                uri.host != null &&
                uri.rawUserInfo == null
        if (usable) uri.toURL() else null
    } catch (_: URISyntaxException) {
        null
    } catch (_: IOException) {
        null
    } catch (_: IllegalArgumentException) {
        null
    }

    private fun exchange(
        connection: HttpURLConnection,
        deadline: Long,
        readLimit: Int
    ): TransportResult {
        connection.instanceFollowRedirects = false
        connection.useCaches = false
        connection.requestMethod = "GET"
        connection.setRequestProperty("Accept", "*/*")
        connection.setRequestProperty("Accept-Encoding", "identity")
        connection.setRequestProperty("User-Agent", USER_AGENT)
        val atStart = millisLeft(deadline) ?: return failed(TransportFailure.TIMEOUT)
        connection.connectTimeout = atStart
        connection.readTimeout = atStart
        connection.connect()
        connection.readTimeout = millisLeft(deadline) ?: return failed(TransportFailure.TIMEOUT)
        val status = connection.responseCode
        if (millisLeft(deadline) == null) return failed(TransportFailure.TIMEOUT)
        return when {
            // The reply was not HTTP.
            status < 0 -> failed(TransportFailure.NETWORK_ERROR)

            status != HttpURLConnection.HTTP_OK ->
                TransportResult.Reply(status, location = connection.getHeaderField("Location"))

            else -> readBody(connection, deadline, readLimit)
        }
    }

    /** Reads at most [readLimit] bytes, checking the deadline after each chunk. */
    private fun readBody(
        connection: HttpURLConnection,
        deadline: Long,
        readLimit: Int
    ): TransportResult {
        val declared = connection.getHeaderField("Content-Length")?.toLongOrNull()
        val body = ByteArrayOutputStream()

        fun isShort() = declared != null && body.size() < declared && body.size() < readLimit

        try {
            // Not closed here: disconnect() ends it without draining what was not read.
            val stream = connection.inputStream
            val chunk = ByteArray(CHUNK_BYTES)
            while (body.size() < readLimit) {
                val count = stream.read(chunk, 0, minOf(chunk.size, readLimit - body.size()))
                if (millisLeft(deadline) == null) return failed(TransportFailure.TIMEOUT)
                if (count < 0) break
                body.write(chunk, 0, count)
            }
        } catch (error: IOException) {
            // Some platforms throw, instead of ending the stream, when a body is cut.
            val cut = error is EOFException || error is ProtocolException
            if (cut && isShort()) return failed(TransportFailure.INCOMPLETE_RESPONSE)
            throw error
        }
        if (isShort()) return failed(TransportFailure.INCOMPLETE_RESPONSE)
        return TransportResult.Reply(HttpURLConnection.HTTP_OK, body.toByteArray())
    }

    /** The time left in milliseconds, rounded up, or null when the deadline has passed. */
    private fun millisLeft(deadline: Long): Int? {
        val nanos = deadline - nanoTime()
        if (nanos <= 0) return null
        val millis = (nanos - 1) / TimeUnit.MILLISECONDS.toNanos(1) + 1
        return millis.coerceAtMost(Int.MAX_VALUE.toLong()).toInt()
    }

    private fun failed(failure: TransportFailure) = TransportResult.Failed(failure)

    private companion object {
        const val CHUNK_BYTES = 8192

        /** Names no person and no address. */
        const val USER_AGENT = "civicwindow-legistar-connector"
    }
}

/** Opens a connection that takes no proxy from the environment. */
private fun openDirect(url: URL): HttpURLConnection =
    url.openConnection(Proxy.NO_PROXY) as HttpURLConnection
