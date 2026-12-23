package org.civicwindow.data.statelegislative.livecheck

import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.time.Instant
import java.util.concurrent.CountDownLatch
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

// Tests of the whole real-data check. The API is a made-up one that answers from memory, the
// bulk file is a small zip built here, and the clock and the waiting are made up too, so nothing
// here reaches the real host. The key is a made-up word, not key-shaped.

private const val MADE_UP_KEY = "made-up-key"
private const val KEY_VARIABLE = "OPENSTATES_API_KEY"
private const val SESSION = "synthetic-session"
private const val PAGE = 10
private const val REPORT_FILE = "live_check_report.json"
private const val BULK_HEADER = "id,identifier,title,session_identifier"
private val MOMENT = Instant.parse("2026-12-01T10:00:00Z")
private val CLASS_SHAPE = Regex("[a-z0-9_]{1,40}")
private val TIME_SHAPE = Regex("\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}Z")
private val LINE_SHAPE = Regex(
    "requests_sent=\\d+ outcome=(passed|failed|stopped) failure_class=[a-z0-9_]+"
)
private val REPORT_FIELDS = listOf(
    "requests_sent",
    "outcome",
    "failure_class",
    "state",
    "session",
    "started_utc",
    "ended_utc",
    "bills_collected",
    "compared",
    "matched",
    "bulk_sha256"
)

private fun idFor(n: Int) = "ocd-bill/synthetic-" + n.toString().padStart(4, '0')

private fun identifierFor(n: Int) = "AB " + n.toString().padStart(4, '0')

private fun titleFor(n: Int) = "A synthetic bill $n"

private fun billJson(n: Int) =
    "{\"id\":\"${idFor(n)}\",\"identifier\":\"${identifierFor(n)}\",\"title\":\"${titleFor(n)}\"}"

private fun pageBody(numbers: IntRange, maxPage: Int, page: Int): String {
    val results = numbers.joinToString(",") { n -> billJson(n) }
    return "{\"results\":[$results],\"pagination\":{\"max_page\":$maxPage,\"page\":$page}}"
}

private fun csvBytes(
    count: Int,
    skip: Set<Int> = emptySet(),
    idOf: (Int) -> String = ::idFor,
    sessionOf: (Int) -> String = { SESSION }
): ByteArray {
    val rows = (1..count).filter { n -> n !in skip }.joinToString("") { n ->
        "${idOf(n)},${identifierFor(n)},${titleFor(n)},${sessionOf(n)}\r\n"
    }
    return "$BULK_HEADER\r\n$rows".toByteArray(Charsets.UTF_8)
}

private class Reply(val status: Int, val body: String = "{}", val during: () -> Unit = {})

private fun lastPage(total: Int) = (total + PAGE - 1) / PAGE

private fun pageReply(index: Int, total: Int, maxPage: Int): Reply {
    val first = index * PAGE + 1
    val numbers = first..minOf(total, first + PAGE - 1)
    return Reply(200, pageBody(numbers, maxPage, index + 1))
}

/** The first [total] bills in pages of ten, each answer saying there are [maxPage] pages. */
private fun pagesOf(total: Int, maxPage: Int = lastPage(total)) =
    { index: Int -> pageReply(index, total, maxPage) }

/** A connection that answers from memory, in place of the real HTTPS one. */
private class ScriptedConnection(url: URL, private val reply: Reply) : HttpURLConnection(url) {
    override fun connect() = Unit

    override fun disconnect() = Unit

    override fun usingProxy() = false

    override fun getResponseCode(): Int {
        reply.during()
        return reply.status
    }

    override fun getInputStream(): InputStream =
        ByteArrayInputStream(reply.body.toByteArray(Charsets.UTF_8))
}

/** The made-up API: the n-th request gets the n-th reply, and every address is kept. */
private class MadeUpApi(private val replies: (Int) -> Reply) {
    val addresses = mutableListOf<String>()

    fun open(url: URL): HttpURLConnection {
        val number = addresses.size
        addresses.add(url.toString())
        return ScriptedConnection(url, replies(number))
    }
}

private class Finished(val exit: Int, val report: JsonObject?, val api: MadeUpApi)

class LiveCheckTest {
    @get:Rule
    val folder = TemporaryFolder()

    private var millis = 0L
    private var runs = 0
    private val printed = mutableListOf<String>()

    private fun zipOf(vararg members: Pair<String, ByteArray>): File {
        val file = folder.newFile()
        ZipOutputStream(file.outputStream()).use { out ->
            for ((name, content) in members) {
                out.putNextEntry(ZipEntry(name))
                out.write(content)
                out.closeEntry()
            }
        }
        return file
    }

    private fun bulkZip(csv: ByteArray = csvBytes(60)) = zipOf("synthetic_2023_bills.csv" to csv)

    private fun setupFor(api: MadeUpApi, key: String?, pause: (Long) -> Unit, limit: Long) =
        RunSetup(
            readVariable = { name -> if (name == KEY_VARIABLE) key else null },
            openConnection = { url -> api.open(url) },
            clock = { millis },
            pause = pause,
            now = { MOMENT },
            limitMillis = limit,
            print = { line -> printed.add(line) }
        )

    private fun runCheck(
        zip: File,
        api: MadeUpApi,
        key: String? = MADE_UP_KEY,
        limit: Long = 60_000L,
        pause: (Long) -> Unit = { waited -> millis += waited }
    ): Finished {
        runs += 1
        val outDir = File(folder.root, "out-$runs")
        val args = listOf("--bulk-file", zip.path, "--out-dir", outDir.path)
        val exit = runLiveCheck(args, setupFor(api, key, pause, limit))
        return Finished(exit, readReport(outDir), api)
    }

    private fun readReport(outDir: File): JsonObject? {
        val file = File(outDir, REPORT_FILE)
        if (!file.isFile) return null
        return Json.parseToJsonElement(file.readText(Charsets.UTF_8)).jsonObject
    }

    private fun text(report: JsonObject?, name: String): String? =
        report?.getValue(name)?.jsonPrimitive?.contentOrNull

    private fun number(report: JsonObject?, name: String): Int =
        report!!.getValue(name).jsonPrimitive.int

    private fun assertWholeReport(report: JsonObject?) {
        assertNotNull(report)
        assertEquals(REPORT_FIELDS, report!!.keys.toList())
        val failureClass = text(report, "failure_class")
        assertTrue(failureClass == null || CLASS_SHAPE.matches(failureClass))
        assertTrue(TIME_SHAPE.matches(text(report, "started_utc")!!))
        assertTrue(TIME_SHAPE.matches(text(report, "ended_utc")!!))
        assertEquals("Wisconsin", text(report, "state"))
    }

    private fun assertStopped(finished: Finished, failureClass: String, requests: Int) {
        assertEquals(2, finished.exit)
        assertEquals("stopped", text(finished.report, "outcome"))
        assertEquals(failureClass, text(finished.report, "failure_class"))
        assertEquals(requests, number(finished.report, "requests_sent"))
        assertEquals(requests, finished.api.addresses.size)
        assertWholeReport(finished.report)
    }

    private fun assertFailed(finished: Finished, failureClass: String) {
        assertEquals(1, finished.exit)
        assertEquals("failed", text(finished.report, "outcome"))
        assertEquals(failureClass, text(finished.report, "failure_class"))
        assertWholeReport(finished.report)
    }

    @Test
    fun noKeyOrAnEmptyKeyStopsBeforeAnyRequest() {
        for (key in listOf(null, "", "  ")) {
            val finished = runCheck(bulkZip(), MadeUpApi(pagesOf(50)), key = key)
            assertStopped(finished, "no_key", 0)
        }
    }

    @Test
    fun aRateLimitedSecondAnswerStopsTheCheckAfterTwoRequests() {
        val first = pagesOf(60)
        val api = MadeUpApi { index -> if (index == 0) first(0) else Reply(429) }
        val finished = runCheck(bulkZip(), api)
        assertStopped(finished, "rate_limited", 2)
        assertEquals("stopped", text(finished.report, "outcome"))
        assertEquals(0, number(finished.report, "matched"))
    }

    @Test
    fun fiftyMatchingBillsWithSpacedIdentifiersPass() {
        val zip = bulkZip()
        val finished = runCheck(zip, MadeUpApi(pagesOf(50)))
        assertEquals(0, finished.exit)
        val report = finished.report
        assertWholeReport(report)
        assertEquals("passed", text(report, "outcome"))
        assertNull(text(report, "failure_class"))
        assertEquals(5, number(report, "requests_sent"))
        assertEquals(50, number(report, "bills_collected"))
        assertEquals(10, number(report, "compared"))
        assertEquals(10, number(report, "matched"))
        assertEquals(SESSION, text(report, "session"))
        assertEquals(sha256Of(zip), text(report, "bulk_sha256"))
        assertEquals(listOf("requests_sent=5 outcome=passed failure_class=null"), printed)
        val first = finished.api.addresses.first()
        assertTrue(first.startsWith("https://v3.openstates.org/bills?"))
        assertTrue(first.contains("jurisdiction=Wisconsin"))
        assertTrue(first.contains("session=$SESSION"))
        assertTrue(first.contains("per_page=10"))
        assertTrue(millis >= 4 * 6_000L)
    }

    @Test
    fun fortyNineBillsFailBecauseThereAreTooFew() {
        val finished = runCheck(bulkZip(), MadeUpApi(pagesOf(49, maxPage = 5)))
        assertFailed(finished, "too_few_bills")
        assertEquals(49, number(finished.report, "bills_collected"))
    }

    @Test
    fun aBillThatTheBulkFileLacksFailsAsNotInBulk() {
        val zip = bulkZip(csvBytes(60, skip = setOf(3)))
        val finished = runCheck(zip, MadeUpApi(pagesOf(50)))
        assertFailed(finished, "not_in_bulk")
        assertEquals(10, number(finished.report, "compared"))
        assertEquals(9, number(finished.report, "matched"))
    }

    @Test
    fun theSameIdentifierWithAnotherIdFailsAsIdDiffers() {
        val otherId = "ocd-bill/synthetic-9999"
        val csv = csvBytes(60, idOf = { n -> if (n == 4) otherId else idFor(n) })
        val finished = runCheck(bulkZip(csv), MadeUpApi(pagesOf(50)))
        assertFailed(finished, "id_differs")
        assertEquals(9, number(finished.report, "matched"))
    }

    @Test
    fun theKeyIsNeverInTheOutputOrTheReportEvenWhenAnErrorMessageHoldsIt() {
        val leaking = MadeUpApi {
            Reply(200, during = { throw IOException("failed for $MADE_UP_KEY") })
        }
        val network = runCheck(bulkZip(), leaking)
        assertStopped(network, "network_error", 1)
        val broken = runCheck(
            bulkZip(),
            MadeUpApi(pagesOf(60)),
            pause = { throw IllegalStateException(MADE_UP_KEY) }
        )
        assertStopped(broken, "internal_error", 1)
        val everything = printed.joinToString("\n") +
            File(folder.root, "out-1").resolve(REPORT_FILE).readText() +
            File(folder.root, "out-2").resolve(REPORT_FILE).readText()
        assertFalse(everything.contains(MADE_UP_KEY))
    }

    @Test
    fun missingOrUnknownOptionsStopWithBadOptionsAndNoRequest() {
        val zip = bulkZip().path
        val out = File(folder.root, "named-out").path
        val bad = listOf(
            emptyList<String>(),
            listOf("--bulk-file", zip),
            listOf("--out-dir", out),
            listOf("--bulk-file", zip, "--out-dir", out, "--extra", "x"),
            listOf("--bulk-file", zip, "--bulk-file", zip),
            listOf("--bulk-file", zip, "--other", out),
            listOf("--bulk-file", "", "--out-dir", out)
        )
        for (args in bad) {
            val api = MadeUpApi(pagesOf(50))
            val exit = runLiveCheck(args, setupFor(api, MADE_UP_KEY, { }, 60_000L))
            assertEquals(2, exit)
            assertEquals(0, api.addresses.size)
        }
        val report = readReport(File(out))
        assertWholeReport(report)
        assertEquals("bad_options", text(report, "failure_class"))
        assertEquals(0, number(report, "requests_sent"))
        val expectedLine = "requests_sent=0 outcome=stopped failure_class=bad_options"
        assertTrue(printed.all { line -> line == expectedLine })
        assertEquals(bad.size, printed.size)
    }

    @Test
    fun everyKindOfOutcomeWritesEveryFieldWithAValidClass() {
        val outcomes = listOf(
            runCheck(bulkZip(), MadeUpApi(pagesOf(50))),
            runCheck(bulkZip(), MadeUpApi(pagesOf(49, maxPage = 5))),
            runCheck(bulkZip(), MadeUpApi { Reply(429) }),
            runCheck(bulkZip(), MadeUpApi(pagesOf(50)), key = null),
            runCheck(zipOf("notes.txt" to ByteArray(3)), MadeUpApi(pagesOf(50)))
        )
        assertEquals(listOf(0, 1, 2, 2, 2), outcomes.map { it.exit })
        outcomes.forEach { finished -> assertWholeReport(finished.report) }
        assertTrue(printed.all { line -> LINE_SHAPE.matches(line) })
        assertEquals(5, printed.size)
    }

    @Test
    fun aZipWithNoMemberOrTwoMembersOrNoZipAtAllStopsWithBadZip() {
        val csv = csvBytes(60)
        val notAZip = folder.newFile()
        notAZip.writeText("this is not a zip file")
        val zips = listOf(
            zipOf("notes.txt" to ByteArray(3)),
            zipOf("a_bills.csv" to csv, "b_bills.csv" to csv),
            notAZip,
            File(folder.root, "missing.zip")
        )
        for (zip in zips) {
            assertStopped(runCheck(zip, MadeUpApi(pagesOf(50))), "bad_zip", 0)
        }
    }

    @Test
    fun aMemberOverTheSizeLimitStopsWithBadZip() {
        val zip = zipOf("big_bills.csv" to ByteArray(22_475_103))
        assertStopped(runCheck(zip, MadeUpApi(pagesOf(50))), "bad_zip", 0)
    }

    @Test
    fun noSessionOrTwoSessionsStopWithBadSession() {
        val two = csvBytes(60, sessionOf = { n -> if (n == 7) "another-session" else SESSION })
        val none = csvBytes(60, sessionOf = { "" })
        val noColumn = "id,identifier,title\r\n${idFor(1)},${identifierFor(1)},t\r\n"
        val csvs = listOf(two, none, noColumn.toByteArray(Charsets.UTF_8))
        for (csv in csvs) {
            assertStopped(runCheck(bulkZip(csv), MadeUpApi(pagesOf(50))), "bad_session", 0)
        }
    }

    @Test
    fun aRedirectAnUnauthorizedAndAServerErrorStopTheCheck() {
        val expected = mapOf(302 to "redirect_refused", 401 to "http_401", 500 to "http_500")
        for ((status, failureClass) in expected) {
            val finished = runCheck(bulkZip(), MadeUpApi { Reply(status) })
            assertStopped(finished, failureClass, 1)
        }
    }

    @Test
    fun anAnswerOfTheWrongShapeFailsWithTheClientsClass() {
        val finished = runCheck(bulkZip(), MadeUpApi { Reply(200, "{\"unexpected\":1}") })
        assertFailed(finished, "unexpected_shape")
        assertEquals(1, number(finished.report, "requests_sent"))
    }

    @Test
    fun theRequestLimitStopsTheCheckAndTheReportSaysSo() {
        val api = MadeUpApi { index ->
            Reply(200, pageBody((index + 1)..(index + 1), 100, index + 1))
        }
        val finished = runCheck(bulkZip(), api)
        assertStopped(finished, "request_limit", LiveTransport.REQUEST_LIMIT)
        assertEquals(LiveTransport.REQUEST_LIMIT, number(finished.report, "bills_collected"))
    }

    @Test
    fun aRunThatNeverGetsAnAnswerEndsAtTheTimeLimitWithAReport() {
        val gate = CountDownLatch(1)
        val api = MadeUpApi { Reply(200, during = { gate.await() }) }
        val finished = runCheck(bulkZip(), api, limit = 1_500L)
        gate.countDown()
        assertStopped(finished, "time_limit", 1)
    }

    private fun sha256Of(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(file.readBytes())
        return digest.joinToString("") { byte ->
            (byte.toInt() and 0xFF).toString(16).padStart(2, '0')
        }
    }
}
