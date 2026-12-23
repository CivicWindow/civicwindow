package org.civicwindow.data.statelegislative.livecheck

import java.io.ByteArrayInputStream
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.URI
import java.net.URL
import java.util.concurrent.atomic.AtomicInteger
import kotlinx.coroutines.test.runTest
import org.civicwindow.data.statelegislative.BulkColumns
import org.civicwindow.data.statelegislative.HttpRequest
import org.civicwindow.data.statelegislative.OpenStatesClient
import org.civicwindow.data.statelegislative.OpenStatesEntry
import org.civicwindow.data.statelegislative.TransportException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// Tests of the transport that the real-data check uses. A made-up clock and a made-up wait
// stand in for real time, a made-up connection stands in for the real host, and two tests use a
// small server on the loopback address. Nothing here reaches the real host. The key below is a
// made-up word, not key-shaped.

private const val KEY = "made-up-key"
private const val ADDRESS = "https://v3.openstates.org/bills?jurisdiction=Wisconsin&page=1"
private const val OVER_THE_BODY_LIMIT = 5 * 1024 * 1024
private const val STAMP = "2026-12-01T10:00:00Z"

private val ENTRY = OpenStatesEntry("Wisconsin", "Wisconsin", "2023", 10)
private val COLUMNS = BulkColumns("id", "identifier", "title")

private fun aRequest() = HttpRequest(ADDRESS, mapOf("X-API-KEY" to KEY))

/** A connection that answers from memory and records what the transport set on it. */
private class CannedConnection(
    url: URL,
    private val answerStatus: Int,
    private val answerBody: String
) : HttpURLConnection(url) {
    override fun connect() = Unit

    override fun disconnect() = Unit

    override fun usingProxy() = false

    override fun getResponseCode(): Int = answerStatus

    override fun getInputStream(): InputStream {
        check(answerStatus == 200) { "the body of an answer other than 200 was read" }
        return ByteArrayInputStream(answerBody.toByteArray(Charsets.UTF_8))
    }
}

private enum class Mode {
    REDIRECT,
    CLOSE
}

/** Answers on the loopback address only, and counts the requests that it read. */
private class LocalServer(private val mode: Mode) : AutoCloseable {
    private val socket = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
    private val seen = AtomicInteger(0)
    private val worker = Thread { serve() }

    init {
        worker.isDaemon = true
        worker.start()
    }

    fun requestsSeen(): Int = seen.get()

    /** A plain connection to this server, whatever address the caller names. */
    fun connection(): HttpURLConnection {
        val url = URI("http://127.0.0.1:${socket.localPort}/bills").toURL()
        return url.openConnection() as HttpURLConnection
    }

    override fun close() = socket.close()

    private fun serve() {
        while (!socket.isClosed) {
            try {
                socket.accept().use { client -> answer(client) }
            } catch (error: IOException) {
                // The server was closed while it waited, or the other side went away.
            }
        }
    }

    private fun answer(client: Socket) {
        client.soTimeout = 5_000
        val reader = client.getInputStream().bufferedReader()
        if (reader.readLine() == null) return
        seen.incrementAndGet()
        while (!reader.readLine().isNullOrEmpty()) {
            // The rest of the request's head is read and dropped.
        }
        if (mode == Mode.REDIRECT) {
            val reply = "HTTP/1.1 302 Found\r\n" +
                "Location: http://127.0.0.1:${socket.localPort}/next\r\n" +
                "Content-Length: 0\r\nConnection: close\r\n\r\n"
            client.getOutputStream().write(reply.toByteArray(Charsets.US_ASCII))
            client.getOutputStream().flush()
        }
    }
}

class LiveTransportTest {
    private var millis = 0L
    private val starts = mutableListOf<Long>()
    private val opened = mutableListOf<CannedConnection>()

    private fun transport(status: Int = 200, body: String = "{}") = LiveTransport(
        openConnection = { url ->
            starts.add(millis)
            val connection = CannedConnection(url, status, body)
            opened.add(connection)
            connection
        },
        clock = { millis },
        pause = { waited -> millis += waited }
    )

    private fun transportFor(server: LocalServer) = LiveTransport(
        openConnection = { _ -> server.connection() },
        clock = { millis },
        pause = { waited -> millis += waited }
    )

    private suspend fun failsToSend(transport: LiveTransport, request: HttpRequest) = try {
        transport.send(request)
        false
    } catch (error: TransportException) {
        true
    }

    @Test
    fun otherAddressesAreRefusedBeforeAnyConnectionIsOpened() = runTest {
        val transport = transport()
        val refused = listOf(
            "https://example.org/bills",
            "http://v3.openstates.org/bills?page=1",
            "https://v3.openstates.org:8443/bills",
            "https://someone@v3.openstates.org/bills",
            "https://v3.openstates.org/bills?apikey=$KEY",
            "not an address"
        )
        for (address in refused) {
            assertTrue(failsToSend(transport, HttpRequest(address, mapOf("X-API-KEY" to KEY))))
        }
        assertTrue(opened.isEmpty())
        assertEquals(0, transport.requestsSent)
    }

    @Test
    fun requestsStartAtLeastSixSecondsApartAndTheFirstOneDoesNotWait() = runTest {
        val transport = transport()
        repeat(3) { transport.send(aRequest()) }
        assertEquals(3, starts.size)
        assertEquals(0L, starts.first())
        assertTrue(starts.zipWithNext { first, second -> second - first }.all { it >= 6_000L })
        assertEquals(3, transport.requestsSent)
    }

    @Test
    fun theRequestAfterTheLimitIsRefusedAndTheReasonIsRemembered() = runTest {
        val transport = transport()
        repeat(LiveTransport.REQUEST_LIMIT) { transport.send(aRequest()) }
        assertNull(transport.stopReason)
        assertTrue(failsToSend(transport, aRequest()))
        assertEquals("request_limit", transport.stopReason)
        assertEquals(LiveTransport.REQUEST_LIMIT, transport.requestsSent)
        assertEquals(LiveTransport.REQUEST_LIMIT, opened.size)
    }

    @Test
    fun noRequestFollowsARateLimitedAnswer() = runTest {
        val transport = transport(status = 429)
        assertEquals(429, transport.send(aRequest()).status)
        assertTrue(failsToSend(transport, aRequest()))
        assertEquals(1, opened.size)
        assertEquals(1, transport.requestsSent)
    }

    @Test
    fun onlyTheClientsHeaderAndConnectionCloseAreSetAndNoRedirectOrCacheIsUsed() = runTest {
        val transport = transport()
        transport.send(aRequest())
        val connection = opened.single()
        assertEquals(setOf("X-API-KEY", "Connection"), connection.requestProperties.keys)
        assertEquals("close", connection.getRequestProperty("Connection"))
        assertEquals(KEY, connection.getRequestProperty("X-API-KEY"))
        assertEquals("GET", connection.requestMethod)
        assertFalse(connection.instanceFollowRedirects)
        assertFalse(connection.useCaches)
        assertEquals(5_000, connection.connectTimeout)
        assertEquals(10_000, connection.readTimeout)
    }

    @Test
    fun anAnswerOverTheSizeLimitIsRefused() = runTest {
        val transport = transport(body = "x".repeat(OVER_THE_BODY_LIMIT))
        assertTrue(failsToSend(transport, aRequest()))
        assertEquals(1, transport.requestsSent)
    }

    @Test
    fun aRedirectIsNotFollowedAndTheServerSeesOneRequest() = runTest {
        LocalServer(Mode.REDIRECT).use { server ->
            val transport = transportFor(server)
            val client = OpenStatesClient(ENTRY, { KEY }, transport, { STAMP }, COLUMNS)
            val result = client.collect(50)
            assertEquals("redirect_refused", result.failureClass)
            assertEquals(1, server.requestsSeen())
        }
    }

    @Test
    fun aConnectionClosedWithoutAnAnswerIsRepeatedOnceByTheJdkAndTakesTwoPlaces() = runTest {
        LocalServer(Mode.CLOSE).use { server ->
            val transport = transportFor(server)
            assertTrue(failsToSend(transport, aRequest()))
            assertEquals(1, transport.requestsSent)
            val seen = server.requestsSeen()
            println("The server read $seen request(s) for one send of the transport.")
            assertEquals(LiveTransport.PLACES_PER_REQUEST, seen)
        }
    }
}
