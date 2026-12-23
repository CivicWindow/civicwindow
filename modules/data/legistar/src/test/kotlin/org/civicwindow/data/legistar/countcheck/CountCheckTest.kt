package org.civicwindow.data.legistar.countcheck

import java.io.File
import java.io.IOException
import java.net.InetAddress
import java.net.Proxy
import java.net.ServerSocket
import java.net.URI
import java.net.URL
import java.nio.file.Files
import java.security.KeyStore
import java.time.Instant
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.atomic.AtomicInteger
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.civicwindow.data.legistar.JsonReplyParser
import org.civicwindow.data.legistar.LegistarConnector
import org.civicwindow.data.legistar.LegistarTransport
import org.civicwindow.data.legistar.RegistryEntry
import org.civicwindow.data.legistar.TransportFailure
import org.civicwindow.data.legistar.TransportResult
import org.civicwindow.data.legistar.UrlConnectionTransport
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

private const val ROOT = "https://example.invalid/v1"
private const val TIME = "2026-01-01T00:00:00Z"
private const val AFTER_THE_LIMIT = 181_000L
private const val MARKER = "MARKER-TEXT"
private val NOW: Instant = Instant.parse("2026-01-02T03:04:05Z")

/**
 * The count check over made-up cities and IDs. The tests with [LocalServer] open a socket on
 * 127.0.0.1; no test sends anything outside the machine.
 */
class CountCheckTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val lines = mutableListOf<String>()
    private val pauses = mutableListOf<Double>()
    private var millis = 0L

    @Test
    fun optionsThatCannotBeUsedAreRefused() {
        val list = twoCities()
        val out = outDir()
        val good = networkArgs(list, out, 2)
        val source = Fake { _ -> page(50) }
        val cases = listOf(
            emptyList(),
            good + listOf("--nonsense", "x"),
            good + listOf("--mode", "network"),
            good.drop(2),
            good.dropLast(1),
            listOf("--mode", "other", "--registry", list.path, "--out-dir", out.path),
            storedArgs(list, out)
        )

        for (args in cases) assertStop("bad_options", args, setup(source))

        assertEquals(0, source.urls.size)
        assertFalse(out.exists())
    }

    @Test
    fun theAllowedRequestsHaveToBeTheNumberOfEntries() {
        val source = Fake { _ -> page(50) }
        val five = list(*listOf("a", "b", "c", "d", "e").map { entry(it) }.toTypedArray())
        val withWord = networkArgs(twoCities(), outDir(), 2).dropLast(1) + "two"
        val cases = listOf(
            networkArgs(twoCities(), outDir(), 1),
            networkArgs(twoCities(), outDir(), 3),
            withWord,
            networkArgs(five, outDir(), 5)
        )

        for (args in cases) assertStop("bad_options", args, setup(source))

        assertEquals(0, source.urls.size)
    }

    @Test
    fun aListThatCannotBeUsedIsRefused() {
        val cases = listOf(
            "bad_list" to File(folder.newFolder(), "none.json"),
            "bad_list" to file("{"),
            "bad_list" to list(entry("alpha", extra = """"note":"x",""")),
            "bad_list" to file("""{"approved_municipalities":[],"note":"x"}"""),
            "no_entries" to list(),
            "bad_entry" to list(entry("alpha", root = "http://example.invalid/v1")),
            "bad_entry" to list(entry("alpha"), entry("alpha"))
        )
        val source = Fake { _ -> page(50) }

        for ((stop, list) in cases) {
            assertStop(stop, networkArgs(list, outDir(), 1), setup(source))
        }

        assertEquals(0, source.urls.size)
    }

    @Test
    fun storedIdsArePagedThroughAndEveryCityIsMet() {
        val out = outDir()
        val args = storedArgs(
            twoCities(),
            out,
            "alpha" to stored("alpha"),
            "bravo" to stored("bravo")
        )

        val code = runCountCheck(args, setup())

        assertEquals(0, code)
        assertEquals("0", result(out).text("requests_sent"))
        assertEquals("passed", result(out).text("outcome"))
        for (at in 0..1) {
            assertEquals("3", city(out, at).text("replies"))
            assertEquals("50", city(out, at).text("returned"))
            assertEquals("true", city(out, at).text("met"))
        }
        assertEquals(50, File(out, "alpha").list().orEmpty().size)
        assertEquals(50, File(out, "bravo").list().orEmpty().size)
        val record = Json.parseToJsonElement(File(out, "alpha/7.json").readText()).jsonObject
        val names = listOf("municipality", "source_id", "source_link", "retrieved_at")
        assertEquals(names, record.keys.toList())
        assertEquals(TIME, record.text("retrieved_at"))
    }

    @Test
    fun aStoredFileThatCannotBeUsedStopsTheRun() {
        val good = line("alpha", 1)
        val cases = listOf(
            "missing_stored_file" to folder.newFolder(),
            "summary_mismatch" to stored("alpha", summaryClient = "bravo"),
            "summary_mismatch" to stored("alpha", outcome = "failure"),
            "stored_hash_differs" to stored("alpha", sha256 = "0".repeat(64)),
            "bad_stored_file" to stored("alpha", listOf("""{"source_id":"1"}""")),
            "bad_stored_file" to stored("alpha", listOf(good.dropLast(1) + ""","x":"y"}""")),
            "bad_stored_file" to stored("alpha", listOf(good.replace("\"1\"", "\"x\""))),
            "mixed_times" to stored(
                "alpha",
                listOf(good, line("alpha", 2, "2026-01-01T00:00:01Z"))
            )
        )

        for ((stop, run) in cases) {
            val out = outDir()
            val args = storedArgs(list(entry("alpha")), out, "alpha" to run)

            assertStop(stop, args, setup())

            assertEquals(stop, result(out).text("stop"))
            assertEquals("0", result(out).text("requests_sent"))
        }
    }

    @Test
    fun fortyNineStoredRecordsAreNotEnough() {
        val out = outDir()
        val run = stored("alpha", (1L..49L).map { line("alpha", it) })

        val code = runCountCheck(storedArgs(list(entry("alpha")), out, "alpha" to run), setup())

        assertEquals(1, code)
        assertEquals("49", city(out, 0).text("returned"))
        assertEquals("false", city(out, 0).text("met"))
    }

    @Test
    fun storedIdsOutOfOrderOrRepeatedAreNotMet() {
        val out = outDir()
        val swapped = listOf(2L, 1L) + (3L..50L)
        val repeated = listOf(1L) + (1L..49L)
        val args = storedArgs(
            twoCities(),
            out,
            "alpha" to stored("alpha", swapped.map { line("alpha", it) }),
            "bravo" to stored("bravo", repeated.map { line("bravo", it) })
        )

        val code = runCountCheck(args, setup())

        assertEquals(1, code)
        assertEquals("order_violation", city(out, 0).text("failure_class"))
        assertEquals("duplicate_ids", city(out, 1).text("failure_class"))
    }

    @Test
    fun aStoredLinkThatDiffersIsNotMet() {
        val out = outDir()
        val records = (1L..50L).map { line("alpha", it) }.toMutableList()
        records[9] = records[9].replace("/matters/10", "/matters/1000")
        val run = stored("alpha", records)

        val code = runCountCheck(storedArgs(list(entry("alpha")), out, "alpha" to run), setup())

        assertEquals(1, code)
        assertEquals("false", city(out, 0).text("met"))
        assertEquals("50", city(out, 0).text("returned"))
    }

    @Test
    fun theStoredTransportTakesOnlyTheConnectorsAddress() {
        val transport = StoredTransport("$ROOT/alpha/matters", listOf(1L)) { false }
        val query = "\$filter=MatterId%20gt%200&\$orderby=MatterId%20asc"
        val asked = "$ROOT/alpha/matters?$query&\$top=20&\$skip=0"

        assertTrue(transport.get(asked, 1_000, 100) is TransportResult.Reply)
        assertEquals(null, transport.stop)

        val changed = transport.get("$asked&x=1", 1_000, 100)

        assertTrue(changed is TransportResult.Failed)
        assertEquals("unexpected_request", transport.stop)
    }

    @Test
    fun anOutputFolderThatCannotBeUsedSendsNothing() {
        val full = folder.newFolder()
        File(full, "old.txt").writeText("x")
        val repo = folder.newFolder()
        File(repo, "settings.gradle.kts").writeText("")
        val cases = listOf(
            "out_dir_not_empty" to full,
            "out_dir_in_repo" to File(repo, "out"),
            "write_failed" to file("x")
        )
        val source = Fake { _ -> page(50) }

        for ((stop, out) in cases) {
            assertStop(stop, networkArgs(list(entry("alpha")), out, 1), setup(source))
        }

        assertEquals(0, source.urls.size)
    }

    @Test
    fun theTimeLimitStopsTheNextCityOfANetworkRun() {
        val out = outDir()
        val source = Fake { _ ->
            millis = AFTER_THE_LIMIT
            page(50)
        }

        assertStop("time_limit", networkArgs(twoCities(), out, 2), setup(source))

        assertEquals(1, source.urls.size)
        assertEquals("1", result(out).text("requests_sent"))
    }

    @Test
    fun theTimeLimitStopsTheNextCityOfAStoredRun() {
        val out = outDir()
        val args = storedArgs(
            twoCities(),
            out,
            "alpha" to stored("alpha"),
            "bravo" to stored("bravo")
        )
        val slow = RunSetup(
            millis = { millis },
            print = { printed ->
                lines.add(printed)
                millis = AFTER_THE_LIMIT
            }
        )

        assertStop("time_limit", args, slow)

        assertEquals(1, result(out).getValue("cities").jsonArray.size)
    }

    @Test
    fun eachCityIsAskedOnceAndItsReplyIsKept() {
        val out = outDir()
        val source = Fake { _ -> page(50) }

        val code = runCountCheck(networkArgs(twoCities(), out, 2), setup(source))

        assertEquals(0, code)
        assertEquals(2, source.urls.size)
        assertTrue(source.urls.all { it.endsWith("&\$top=50&\$skip=0") })
        assertEquals(listOf(1.0), pauses)
        for ((at, client) in listOf("alpha", "bravo").withIndex()) {
            val raw = File(out, "raw/$client.json").readBytes()
            assertArrayEquals((page(50) as TransportResult.Reply).body, raw)
            assertEquals(sha256Of(raw), city(out, at).text("sha256"))
            assertEquals(raw.size.toString(), city(out, at).text("reply_bytes"))
        }
    }

    @Test
    fun aReplysTextGoesToTheRawFileOnly() {
        val out = outDir()
        val source = Fake { _ -> page(50, ""","MatterTitle":"$MARKER"""") }

        val code = runCountCheck(networkArgs(list(entry("alpha")), out, 1), setup(source))

        assertEquals(0, code)
        assertTrue(File(out, "raw/alpha.json").readText().contains(MARKER))
        val others = File(out, "alpha").listFiles().orEmpty().toList() +
            File(out, "count_check_result.json")
        assertEquals(51, others.size)
        assertTrue(others.none { it.readText().contains(MARKER) })
        assertTrue(lines.none { it.contains(MARKER) })
    }

    @Test
    fun aRedirectIsNotFollowedPastTheFirstRequest() {
        // Without the counter the connector follows the redirect, so this test can fail.
        redirectingServer().use { server ->
            val connector = LegistarConnector(
                madeUp("alpha"),
                UrlConnectionTransport(open = server::connect),
                JsonReplyParser(),
                { NOW },
                {}
            )

            assertEquals(50, connector.collect(50).records.size)
            assertEquals(2, server.requests.size)
        }
        val out = outDir()
        redirectingServer().use { server ->
            assertStop("request_limit", networkArgs(twoCities(), out, 2), over(server))

            assertEquals(1, server.requests.size)
        }
        assertEquals("1", result(out).text("requests_sent"))
        assertEquals(1, result(out).getValue("cities").jsonArray.size)
    }

    @Test
    fun fortyNineInAReplyEndsTheRunAtTheRequestLimit() {
        val out = outDir()
        val source = Fake { _ -> page(49) }

        assertStop("request_limit", networkArgs(twoCities(), out, 2), setup(source))

        assertEquals(1, source.urls.size)
        assertEquals("49", city(out, 0).text("returned"))
        assertEquals("1", result(out).text("requests_sent"))
        assertTrue(File(out, "raw/alpha.json").isFile)
    }

    @Test
    fun aDroppedConnectionIsAskedOnce() {
        // Java's own connection sends the GET a second time, so this test can fail.
        LocalServer { null }.use { server ->
            UrlConnectionTransport(open = server::connect).get("$ROOT/x", 5_000, 100)

            assertEquals(2, server.requests.size)
        }
        val out = outDir()
        LocalServer { null }.use { server ->
            val code = runCountCheck(networkArgs(list(entry("alpha")), out, 1), over(server))

            assertEquals(1, code)
            assertEquals(1, server.requests.size)
        }
        assertEquals("network_error", city(out, 0).text("failure_class"))
        assertEquals("false", city(out, 0).text("met"))
        assertEquals("1", result(out).text("requests_sent"))
    }

    @Test
    fun aReplyIsReadThroughTheProgramsOwnConnection() {
        val out = outDir()
        LocalServer { http("200 OK", matters(50)) }.use { server ->
            val code = runCountCheck(networkArgs(list(entry("alpha")), out, 1), over(server))

            assertEquals(0, code)
            assertEquals(1, server.requests.size)
        }
        assertEquals("50", city(out, 0).text("returned"))
    }

    @Test
    fun theOneSocketConnectionStillChecksTheCertificateAndTheName() {
        LocalServer { http("200 OK", matters(1)) }.use { server ->
            // The certificate is not in the platform's own list.
            val untrusted = UrlConnectionTransport(open = { sendOnce(server.open(it)) })
            // The certificate is for 127.0.0.1 and not for this name.
            val wrongName = UrlConnectionTransport(
                open = { sendOnce(server.connect(it, "localhost")) }
            )

            for (transport in listOf(untrusted, wrongName)) {
                val result = transport.get("$ROOT/x", 5_000, 100)

                assertTrue(result is TransportResult.Failed)
            }

            assertEquals(0, server.requests.size)
            assertEquals(2, server.connections)
        }
    }

    @Test
    fun tooManyRequestsEndsTheRun() {
        val out = outDir()
        val source = Fake { _ -> TransportResult.Reply(429) }

        assertStop("rate_limited", networkArgs(twoCities(), out, 2), setup(source))

        assertEquals(1, source.urls.size)
        assertEquals("1", result(out).text("requests_sent"))
    }

    @Test
    fun anErrorNobodyNamedIsAStop() {
        val out = outDir()
        val source = Fake { _ -> error("made up") }

        assertStop("internal_error", networkArgs(twoCities(), out, 2), setup(source))

        assertEquals("internal_error", result(out).text("stop"))
    }

    // What a run is given.

    private fun setup(source: LegistarTransport = Fake { _ -> failed() }) = RunSetup(
        network = source,
        now = { NOW },
        millis = { millis },
        pause = { pauses.add(it) },
        print = { lines.add(it) }
    )

    /** The program's own transport, with its connections pointed at [server]. */
    private fun over(server: LocalServer) = RunSetup(
        connect = server::connect,
        now = { NOW },
        millis = { millis },
        pause = { pauses.add(it) },
        print = { lines.add(it) }
    )

    private fun assertStop(stop: String, args: List<String>, setup: RunSetup) {
        assertEquals(stop, 2, runCountCheck(args, setup))
        assertTrue(lines.last(), lines.last().endsWith("outcome=stopped stop=$stop"))
    }

    // Made-up files.

    private fun file(text: String): File =
        File(folder.newFolder(), "file.json").apply { writeText(text) }

    private fun entry(client: String, root: String = ROOT, extra: String = ""): String =
        """{"client":"$client","api_root":"$root","municipality":"Synthetic $client",""" +
            """"authority":"test","access_method":"test","version":"v0.1","owner":"test",""" +
            extra +
            """"health_policy":{"pause_seconds":1.0,"max_retries":2,""" +
            """"timeout_seconds":30.0,"max_body_bytes":20000000,"page_size":50}}"""

    private fun list(vararg entries: String): File =
        file("""{"approved_municipalities":[${entries.joinToString(",")}]}""")

    private fun twoCities(): File = list(entry("alpha"), entry("bravo"))

    private fun madeUp(client: String) =
        RegistryEntry(client, ROOT, "Synthetic $client", "test", "test", "v0.1", "test")

    private fun line(client: String, id: Long, time: String = TIME): String =
        """{"municipality":"Synthetic $client","source_id":"$id",""" +
            """"source_link":"$ROOT/$client/matters/$id","retrieved_at":"$time"}"""

    private fun stored(
        client: String,
        records: List<String> = (1L..50L).map { line(client, it) },
        summaryClient: String = client,
        outcome: String = "success",
        sha256: String? = null
    ): File {
        val run = folder.newFolder()
        val text = records.joinToString("") { "$it\n" }
        File(run, "matters.jsonl").writeText(text)
        val hash = sha256 ?: sha256Of(text.toByteArray())
        File(run, "run_summary.json").writeText(
            """{"client":"$summaryClient","outcome":"$outcome","matters_sha256":"$hash"}"""
        )
        return run
    }

    private fun outDir(): File = File(folder.newFolder(), "out")

    private fun storedArgs(list: File, out: File, vararg runs: Pair<String, File>): List<String> =
        listOf("--mode", "stored", "--registry", list.path, "--out-dir", out.path) +
            runs.flatMap { (client, run) -> listOf("--stored", "$client=${run.path}") }

    private fun networkArgs(list: File, out: File, allowed: Int): List<String> = listOf(
        "--mode",
        "network",
        "--registry",
        list.path,
        "--out-dir",
        out.path,
        "--allow-requests",
        allowed.toString()
    )

    // What a run wrote.

    private fun result(out: File): JsonObject =
        Json.parseToJsonElement(File(out, "count_check_result.json").readText()).jsonObject

    private fun city(out: File, at: Int): JsonObject =
        result(out).getValue("cities").jsonArray[at].jsonObject

    private fun JsonObject.text(key: String): String = getValue(key).jsonPrimitive.content
}

private fun matters(count: Int, extra: String = ""): String =
    (1..count).joinToString(",", "[", "]") { """{"MatterId":$it$extra}""" }

private fun page(count: Int, extra: String = ""): TransportResult =
    TransportResult.Reply(200, matters(count, extra).toByteArray())

private fun failed(): TransportResult = TransportResult.Failed(TransportFailure.NETWORK_ERROR)

private fun http(status: String, body: String = "", header: String = ""): ByteArray {
    val length = body.toByteArray().size
    val head = "HTTP/1.1 $status\r\n${header}Content-Length: $length\r\nConnection: close\r\n\r\n"
    return (head + body).toByteArray()
}

/** Answers the first request with a redirect and every later one with 50 matters. */
private fun redirectingServer(): LocalServer {
    var asked = 0
    return LocalServer {
        asked++
        if (asked == 1) {
            http("302 Found", header = "Location: https://example.invalid/second\r\n")
        } else {
            http("200 OK", matters(50))
        }
    }
}

/** A made-up source behind the transport's interface. It gets the number of the call. */
private class Fake(private val answer: (Int) -> TransportResult) : LegistarTransport {
    val urls = mutableListOf<String>()

    override fun get(url: String, timeoutMillis: Long, readLimit: Int): TransportResult {
        urls.add(url)
        return answer(urls.size)
    }
}

/** A certificate for 127.0.0.1, made for this test run and kept in no file afterwards. */
private object TestTls {
    private const val WORD = "changeit"

    val context: SSLContext by lazy(::build)

    private fun build(): SSLContext {
        val folder = Files.createTempDirectory("count-check-tls").toFile()
        val store = File(folder, "server.p12")
        val windows = System.getProperty("os.name").startsWith("Windows")
        val name = if (windows) "bin/keytool.exe" else "bin/keytool"
        val command = listOf(
            File(System.getProperty("java.home"), name).path,
            "-genkeypair", "-alias", "server", "-keyalg", "RSA", "-keysize", "2048",
            "-validity", "2", "-dname", "CN=127.0.0.1", "-ext", "SAN=ip:127.0.0.1",
            "-storetype", "PKCS12", "-keystore", store.path, "-storepass", WORD
        )
        val process = ProcessBuilder(command).redirectErrorStream(true).start()
        val said = process.inputStream.bufferedReader().readText()
        check(process.waitFor() == 0) { said }
        val keys = KeyStore.getInstance("PKCS12")
        store.inputStream().use { keys.load(it, WORD.toCharArray()) }
        folder.deleteRecursively()
        val own = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm())
        own.init(keys, WORD.toCharArray())
        val trusted = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
        trusted.init(keys)
        val context = SSLContext.getInstance("TLS")
        context.init(own.keyManagers, trusted.trustManagers, null)
        return context
    }
}

/** A TLS server on 127.0.0.1. [answer] gets a request line and gives the reply, or null. */
private class LocalServer(private val answer: (String) -> ByteArray?) : AutoCloseable {
    private val socket: ServerSocket = TestTls.context.serverSocketFactory
        .createServerSocket(0, 10, InetAddress.getByName("127.0.0.1"))
    private val received = CopyOnWriteArrayList<String>()
    private val opened = AtomicInteger()
    private val thread = Thread(::serve)

    val requests: List<String>
        get() = received.toList()

    /** The connections the server accepted, whether or not a request came over them. */
    val connections: Int
        get() = opened.get()

    init {
        thread.isDaemon = true
        thread.start()
    }

    /** A connection to this server for the path of [url], with the platform's own trust. */
    fun open(url: URL, host: String = "127.0.0.1"): HttpsURLConnection {
        val local = URI("https://$host:${socket.localPort}${url.file}").toURL()
        return local.openConnection(Proxy.NO_PROXY) as HttpsURLConnection
    }

    /** The same, trusting this server's certificate. */
    fun connect(url: URL, host: String = "127.0.0.1"): HttpsURLConnection {
        val connection = open(url, host)
        connection.sslSocketFactory = TestTls.context.socketFactory
        return connection
    }

    private fun serve() {
        while (!socket.isClosed) {
            try {
                socket.accept().use { client ->
                    opened.incrementAndGet()
                    client.soTimeout = 5_000
                    val reader = client.getInputStream().bufferedReader(Charsets.ISO_8859_1)
                    val first = reader.readLine() ?: return@use
                    var header = reader.readLine()
                    while (!header.isNullOrEmpty()) header = reader.readLine()
                    received.add(first)
                    answer(first)?.let { reply ->
                        client.getOutputStream().write(reply)
                        client.getOutputStream().flush()
                    }
                }
            } catch (_: IOException) {
                // The server was closed, or the client gave up.
            }
        }
    }

    override fun close() {
        socket.close()
        thread.join(1_000)
    }
}
