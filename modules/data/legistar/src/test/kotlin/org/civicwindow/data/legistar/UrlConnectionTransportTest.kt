package org.civicwindow.data.legistar

import java.io.ByteArrayInputStream
import java.io.EOFException
import java.io.IOException
import java.io.InputStream
import java.net.ConnectException
import java.net.HttpURLConnection
import java.net.ProtocolException
import java.net.SocketTimeoutException
import java.net.URL
import java.net.UnknownHostException
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLHandshakeException
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Offline tests of [UrlConnectionTransport], most over a fake connection and a fake time source.
 *
 * Those show what the class asks of a connection, not what the platform's connection does with
 * it. Two tests use [LocalServer], which opens a socket on 127.0.0.1; nothing is sent outside
 * the machine.
 */
class UrlConnectionTransportTest {
    private var nanos = 0L
    private val opened = mutableListOf<URL>()
    private val connection = FakeConnection()
    private val transport =
        UrlConnectionTransport(
            open = { url ->
                opened.add(url)
                connection
            },
            nanoTime = { nanos }
        )

    private class FakeConnection : HttpURLConnection(URL("https://example.invalid/")) {
        var status = 200
        val headers = mutableMapOf<String, String>()
        var stream: InputStream = ByteArrayInputStream(ByteArray(0))
        var onConnect: () -> Unit = {}
        var onStatus: () -> Unit = {}
        var streamAsked = false
        var disconnected = false

        override fun connect() = onConnect()

        override fun disconnect() {
            disconnected = true
        }

        override fun usingProxy() = false

        override fun getResponseCode(): Int {
            onStatus()
            return status
        }

        override fun getHeaderField(name: String?): String? = headers[name]

        override fun getInputStream(): InputStream {
            streamAsked = true
            return stream
        }
    }

    private fun pass(millis: Long) {
        nanos += TimeUnit.MILLISECONDS.toNanos(millis)
    }

    private fun body(size: Int) {
        connection.stream = ByteArrayInputStream(ByteArray(size) { it.toByte() })
    }

    private fun get(readLimit: Int = 100, url: String = "https://example.invalid/v1/x?a=1") =
        transport.get(url, 1000, readLimit)

    private fun reply(result: TransportResult = get()) = result as TransportResult.Reply

    private fun assertFailed(expected: TransportFailure, result: TransportResult = get()) =
        assertEquals(expected, (result as TransportResult.Failed).failure)

    /** A stream that gives [first] bytes and then does what [then] does. */
    private fun streamThatThen(first: Int, then: () -> Int) = object : InputStream() {
        private var given = 0

        override fun read(): Int = if (given++ < first) 1 else then()

        override fun read(target: ByteArray, offset: Int, length: Int): Int {
            if (given >= first) return then()
            val count = minOf(length, first - given)
            target.fill(1, offset, offset + count)
            given += count
            return count
        }
    }

    @Test
    fun anAddressThatIsNotUsableOpensNoConnection() {
        val addresses =
            listOf(
                "http://example.invalid/",
                "ftp://example.invalid/",
                "https://user:word@example.invalid/",
                "https://user@example.invalid/",
                "https:///path",
                "not an address",
                ""
            )
        for (address in addresses) {
            assertFailed(TransportFailure.NETWORK_ERROR, get(url = address))
        }
        assertTrue(opened.isEmpty())
    }

    @Test
    fun theRequestHasExactlyTheseSettings() {
        body(3)
        get()
        assertEquals("https://example.invalid/v1/x?a=1", opened.single().toString())
        assertEquals("GET", connection.requestMethod)
        assertFalse(connection.instanceFollowRedirects)
        assertFalse(connection.useCaches)
        assertEquals(1000, connection.connectTimeout)
        assertEquals(1000, connection.readTimeout)
        assertEquals(
            mapOf(
                "Accept" to listOf("*/*"),
                "Accept-Encoding" to listOf("identity"),
                "User-Agent" to listOf("civicwindow-legistar-connector")
            ),
            connection.requestProperties
        )
        assertTrue(connection.disconnected)
    }

    @Test
    fun aRedirectIsReturnedAndNotFollowed() {
        connection.status = 302
        connection.headers["Location"] = "https://example.invalid/other"
        val result = reply()
        assertEquals(302, result.status)
        assertEquals("https://example.invalid/other", result.location)
        assertEquals(0, result.body.size)
        assertEquals(1, opened.size)
        assertFalse(connection.streamAsked)
    }

    @Test
    fun theBodyOfAnotherStatusIsNotRead() {
        for (status in listOf(204, 401, 403, 429, 500)) {
            connection.status = status
            val result = reply()
            assertEquals(status, result.status)
            assertNull(result.location)
            assertEquals(0, result.body.size)
        }
        assertFalse(connection.streamAsked)
    }

    @Test
    fun aWholeBodyIsReturnedWithOrWithoutADeclaredLength() {
        body(20_000)
        assertEquals(20_000, reply(get(readLimit = 30_000)).body.size)
        body(3)
        connection.headers["Content-Length"] = "3"
        assertArrayEquals(byteArrayOf(0, 1, 2), reply().body)
    }

    @Test
    fun theReadStopsAtTheLimit() {
        body(9)
        assertEquals(9, reply(get(readLimit = 10)).body.size)
        body(10)
        assertEquals(10, reply(get(readLimit = 10)).body.size)
        body(11)
        connection.headers["Content-Length"] = "11"
        assertEquals(10, reply(get(readLimit = 10)).body.size)
    }

    @Test
    fun anEndlessBodyIsCutAtTheLimit() {
        connection.stream =
            object : InputStream() {
                override fun read() = 1

                override fun read(target: ByteArray, offset: Int, length: Int) = length
            }
        assertEquals(20_001, reply(get(readLimit = 20_001)).body.size)
    }

    @Test
    fun aBodyShorterThanDeclaredIsIncomplete() {
        body(4)
        connection.headers["Content-Length"] = "10"
        assertFailed(TransportFailure.INCOMPLETE_RESPONSE)
    }

    @Test
    fun aPlatformThatThrowsOnACutBodyGivesTheSameResult() {
        connection.headers["Content-Length"] = "10"
        for (error in listOf(EOFException(), ProtocolException("SYNTHETIC"))) {
            connection.stream = streamThatThen(4) { throw error }
            assertFailed(TransportFailure.INCOMPLETE_RESPONSE)
        }
        connection.stream = streamThatThen(4) { throw IOException("SYNTHETIC reset") }
        assertFailed(TransportFailure.NETWORK_ERROR)
    }

    @Test
    fun theDeadlinePassesDuringASlowBody() {
        // Each read takes less than the timeout; together they take more.
        connection.stream =
            object : InputStream() {
                override fun read() = 1

                override fun read(target: ByteArray, offset: Int, length: Int): Int {
                    pass(400)
                    target[offset] = 1
                    return 1
                }
            }
        assertFailed(TransportFailure.TIMEOUT)
    }

    @Test
    fun theDeadlinePassesWhileConnectingOrWaitingForTheStatus() {
        connection.onConnect = { pass(1000) }
        assertFailed(TransportFailure.TIMEOUT)
        connection.onConnect = {}
        connection.onStatus = { pass(1000) }
        assertFailed(TransportFailure.TIMEOUT)
        assertFalse(connection.streamAsked)
    }

    @Test
    fun theTimeLeftIsGivenToTheReadAfterConnecting() {
        connection.onConnect = { pass(600) }
        get()
        assertEquals(1000, connection.connectTimeout)
        assertEquals(400, connection.readTimeout)
    }

    @Test
    fun aSocketTimeoutAtAnyStepIsATimeout() {
        connection.onConnect = { throw SocketTimeoutException() }
        assertFailed(TransportFailure.TIMEOUT)
        connection.onConnect = {}
        connection.onStatus = { throw SocketTimeoutException() }
        assertFailed(TransportFailure.TIMEOUT)
        connection.onStatus = {}
        connection.stream = streamThatThen(2) { throw SocketTimeoutException() }
        assertFailed(TransportFailure.TIMEOUT)
    }

    @Test
    fun everyOtherErrorIsANetworkErrorAndNothingIsThrown() {
        val errors =
            listOf(
                SSLHandshakeException("SYNTHETIC"),
                UnknownHostException("SYNTHETIC"),
                ConnectException("SYNTHETIC"),
                IOException("SYNTHETIC"),
                SecurityException("SYNTHETIC"),
                IllegalStateException("SYNTHETIC")
            )
        for (error in errors) {
            connection.disconnected = false
            connection.onConnect = { throw error }
            assertFailed(TransportFailure.NETWORK_ERROR)
            assertTrue(connection.disconnected)
        }
    }

    @Test
    fun aReplyThatIsNotHttpIsANetworkError() {
        connection.status = -1
        assertFailed(TransportFailure.NETWORK_ERROR)
    }

    @Test
    fun aFailureToOpenIsANetworkError() {
        val broken = UrlConnectionTransport(open = { throw IOException("SYNTHETIC") })
        assertFailed(
            TransportFailure.NETWORK_ERROR,
            broken.get("https://example.invalid/", 1000, 10)
        )
    }

    @Test
    fun aServerThatClosesWithoutAnAnswerIsAskedOnce() {
        val url = "https://example.invalid/x"
        // Java's own connection sends the GET a second time, so this test can fail.
        LocalServer { null }.use { server ->
            val plain = server.connect(URL(url))
            plain.readTimeout = 5_000

            runCatching { plain.responseCode }

            assertEquals(2, server.requests.size)
        }
        LocalServer { null }.use { server ->
            val result = UrlConnectionTransport(open = server::connect).get(url, 5_000, 100)

            assertFailed(TransportFailure.NETWORK_ERROR, result)
            assertEquals(listOf("GET /x HTTP/1.1"), server.requests)
        }
    }

    @Test
    fun theOneSocketConnectionStillChecksTheCertificateAndTheName() {
        LocalServer { http("200 OK", "[]") }.use { server ->
            // The certificate is not in the platform's own list.
            val untrusted = UrlConnectionTransport(open = { server.open(it) })
            // The certificate is for 127.0.0.1 and not for this name.
            val wrongName = UrlConnectionTransport(open = { server.connect(it, "localhost") })

            for (transport in listOf(untrusted, wrongName)) {
                val result = transport.get("https://example.invalid/v1/x", 5_000, 100)

                assertTrue(result is TransportResult.Failed)
            }

            assertEquals(0, server.requests.size)
            assertEquals(2, server.connections)
        }
    }
}
