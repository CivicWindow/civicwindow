package org.civicwindow.data.legistar.countcheck

import java.io.File
import java.io.IOException
import java.net.InetAddress
import java.net.Socket
import java.nio.file.Files
import java.security.MessageDigest
import java.util.concurrent.atomic.AtomicBoolean
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLSocketFactory
import org.civicwindow.data.legistar.LegistarTransport
import org.civicwindow.data.legistar.TransportFailure
import org.civicwindow.data.legistar.TransportResult

internal const val REQUEST_LIMIT = "request_limit"
internal const val RATE_LIMITED = "rate_limited"
internal const val TIME_LIMIT = "time_limit"
internal const val UNEXPECTED_REQUEST = "unexpected_request"
internal const val WRITE_FAILED = "write_failed"

private const val OK = 200
private const val TOO_MANY_REQUESTS = 429

/** A transport of this program, for one city. [stop] names why the run has to end. */
internal abstract class CheckTransport : LegistarTransport {
    var stop: String? = null
        protected set

    /** The replies this city got. */
    var replies = 0
        protected set

    protected fun refuse(reason: String): TransportResult {
        stop = reason
        return TransportResult.Failed(TransportFailure.NETWORK_ERROR)
    }
}

/**
 * Builds each reply from the stored IDs. A reply holds `MatterId` only, the one field the
 * connector reads. It accepts only the address the connector builds for [matters] today.
 */
internal class StoredTransport(
    matters: String,
    private val ids: List<Long>,
    private val isTimeOver: () -> Boolean
) : CheckTransport() {
    private val start = "$matters?\$filter=MatterId%20gt%200&\$orderby=MatterId%20asc&\$top="

    override fun get(url: String, timeoutMillis: Long, readLimit: Int): TransportResult {
        if (isTimeOver()) return refuse(TIME_LIMIT)
        val (top, skip) = pageOf(url) ?: return refuse(UNEXPECTED_REQUEST)
        val items = ids.drop(skip).take(top).joinToString(",") { """{"MatterId":$it}""" }
        replies++
        return TransportResult.Reply(OK, "[$items]".toByteArray())
    }

    private fun pageOf(url: String): Pair<Int, Int>? {
        val numbers = url.removePrefix(start).split("&\$skip=")
        val top = numbers.getOrNull(0)?.toIntOrNull() ?: return null
        val skip = numbers.getOrNull(1)?.toIntOrNull() ?: return null
        val asBuilt = url == "$start$top&\$skip=$skip"
        return if (asBuilt && top > 0 && skip >= 0) top to skip else null
    }
}

/** Counts the requests of a network run: one for each city, and [allowed] in all. */
internal class RequestCounter(private val allowed: Int) {
    private val asked = mutableSetOf<String>()

    val sent: Int
        get() = asked.size

    /** True when [client] may send a request now. The request is counted then. */
    fun take(client: String): Boolean = asked.size < allowed && asked.add(client)
}

/**
 * Stands between the connector and [real]. It refuses a request before anything is sent, and it
 * keeps the reply in [rawFile] as it came, before anything reads it.
 */
internal class CountingTransport(
    private val client: String,
    private val counter: RequestCounter,
    private val real: LegistarTransport,
    private val isTimeOver: () -> Boolean,
    private val rawFile: File
) : CheckTransport() {
    var replySha256: String? = null
        private set

    var replySize: Int? = null
        private set

    override fun get(url: String, timeoutMillis: Long, readLimit: Int): TransportResult {
        if (isTimeOver()) return refuse(TIME_LIMIT)
        if (!counter.take(client)) return refuse(REQUEST_LIMIT)
        val result = real.get(url, timeoutMillis, readLimit)
        if (result !is TransportResult.Reply) return result
        replies++
        if (result.status == TOO_MANY_REQUESTS) stop = RATE_LIMITED
        if (result.status != OK) return result
        return if (keep(result.body)) result else refuse(WRITE_FAILED)
    }

    private fun keep(body: ByteArray): Boolean = try {
        Files.createDirectories(rawFile.toPath().parent)
        rawFile.writeBytes(body)
        replySha256 = sha256Of(body)
        replySize = body.size
        true
    } catch (_: IOException) {
        false
    }
}

internal fun sha256Of(bytes: ByteArray): String = MessageDigest.getInstance("SHA-256")
    .digest(bytes)
    .joinToString("") { "%02x".format(it) }

/**
 * Lets [connection] send its request once.
 *
 * Java sends a GET a second time on its own when the server closes the connection without an
 * answer. That takes a second socket, and the factory set here gives only one. The socket still
 * comes from the factory the connection had, so the certificate and host checks stay.
 */
internal fun sendOnce(connection: HttpsURLConnection): HttpsURLConnection {
    connection.sslSocketFactory = OneSocketFactory(connection.sslSocketFactory)
    return connection
}

private class OneSocketFactory(private val inner: SSLSocketFactory) : SSLSocketFactory() {
    private val used = AtomicBoolean(false)

    private fun <T> once(make: () -> T): T {
        if (!used.compareAndSet(false, true)) throw IOException("a second socket is refused")
        return make()
    }

    override fun getDefaultCipherSuites(): Array<String> = inner.defaultCipherSuites

    override fun getSupportedCipherSuites(): Array<String> = inner.supportedCipherSuites

    override fun createSocket(): Socket = once { inner.createSocket() }

    override fun createSocket(socket: Socket, host: String, port: Int, autoClose: Boolean): Socket =
        once { inner.createSocket(socket, host, port, autoClose) }

    override fun createSocket(host: String, port: Int): Socket =
        once { inner.createSocket(host, port) }

    override fun createSocket(
        host: String,
        port: Int,
        localHost: InetAddress,
        localPort: Int
    ): Socket = once { inner.createSocket(host, port, localHost, localPort) }

    override fun createSocket(host: InetAddress, port: Int): Socket =
        once { inner.createSocket(host, port) }

    override fun createSocket(
        address: InetAddress,
        port: Int,
        localAddress: InetAddress,
        localPort: Int
    ): Socket = once { inner.createSocket(address, port, localAddress, localPort) }
}
