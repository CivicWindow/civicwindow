package org.civicwindow.data.statelegislative.livecheck

import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.time.Instant
import java.time.temporal.ChronoUnit
import java.util.concurrent.atomic.AtomicReference
import java.util.zip.ZipFile
import kotlin.system.exitProcess
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.civicwindow.data.normalization.ConnectorRecord
import org.civicwindow.data.statelegislative.BulkColumns
import org.civicwindow.data.statelegislative.BulkFile
import org.civicwindow.data.statelegislative.BulkReader
import org.civicwindow.data.statelegislative.FailureClass
import org.civicwindow.data.statelegislative.OpenStatesClient
import org.civicwindow.data.statelegislative.OpenStatesEntry
import org.civicwindow.data.statelegislative.OpenStatesException
import org.civicwindow.data.statelegislative.OpenStatesResult
import org.civicwindow.data.statelegislative.UtcClock

// The real-data check. It reads the bulk file, asks the live API for 50 bills, and compares the
// first ten of them with the bulk file's rows. The key comes from the environment only. Nothing
// is printed or written that holds the key, a header, a full address, an answer's text or an
// exception's message.
//
// bulk zip -> BulkReader -> known identifiers --\
//                                                 compare ten -> live_check_report.json
// key -> OpenStatesClient -> LiveTransport -----/

internal const val TIME_LIMIT_MILLIS = 400_000L

private const val STATE_NAME = "Wisconsin"
private const val PAGE_SIZE = 10
private const val WANTED_BILLS = 50
private const val COMPARED_BILLS = 10
private const val BULK_SUFFIX = "_bills.csv"
private const val BULK_LIMIT_BYTES = 22_475_102L
private const val SESSION_COLUMN = "session_identifier"
private const val BULK_OPTION = "--bulk-file"
private const val OUT_OPTION = "--out-dir"
private const val REPORT_NAME = "live_check_report.json"
private const val BUFFER_BYTES = 8 * 1024
private const val OPTION_COUNT = 4
private const val HEX_DIGITS = "0123456789abcdef"

private const val PASSED = "passed"
private const val FAILED = "failed"
private const val STOPPED = "stopped"

private const val BAD_OPTIONS = "bad_options"
private const val BAD_ZIP = "bad_zip"
private const val BAD_SESSION = "bad_session"
private const val RATE_LIMITED = "rate_limited"
private const val TIME_LIMIT = "time_limit"
private const val INTERNAL_ERROR = "internal_error"
private const val TOO_FEW_BILLS = "too_few_bills"
private const val NOT_IN_BULK = "not_in_bulk"
private const val ID_DIFFERS = "id_differs"

private val COLUMNS = BulkColumns("id", "identifier", "title")
private val CLASS_PATTERN = Regex("[a-z0-9_]{1,40}")
private val REFUSED_DATA = setOf(
    FailureClass.UNEXPECTED_SHAPE,
    FailureClass.MISSING_FIELD,
    FailureClass.DUPLICATE_IDS,
    FailureClass.IDENTIFIER_WHITESPACE,
    FailureClass.TITLE_SHAPE,
    FailureClass.BAD_DATA
)

/** What a run takes from outside. A test hands over its own; the defaults are the real ones. */
class RunSetup(
    val readVariable: (String) -> String? = { name -> System.getenv(name) },
    val openConnection: (URL) -> HttpURLConnection = ::openHttps,
    val clock: () -> Long = ::realMillis,
    val pause: (Long) -> Unit = ::realPause,
    val now: () -> Instant = { Instant.now() },
    val limitMillis: Long = TIME_LIMIT_MILLIS,
    val print: (String) -> Unit = { line -> println(line) }
)

private class Outcome(val word: String, val failureClass: String?)

/** The check could not be done. */
private class Stop(val failureClass: String) : Exception(failureClass)

/** What the worker has reached so far, for the report. */
private class Progress {
    @Volatile
    var session: String? = null

    @Volatile
    var billsCollected = 0

    @Volatile
    var compared = 0

    @Volatile
    var matched = 0

    @Volatile
    var bulkSha256: String? = null
}

private class Options(val bulkFile: File, val outDir: File)

fun main(args: Array<String>) {
    exitProcess(runLiveCheck(args.toList()))
}

/** Runs the check and returns the exit code: 0 passed, 1 failed, 2 stopped. */
fun runLiveCheck(args: List<String>, setup: RunSetup = RunSetup()): Int {
    val started = setup.now()
    val progress = Progress()
    val transport = LiveTransport(setup.openConnection, setup.clock, setup.pause)
    val outDir = knownOutDir(args)
    if (outDir != null && !outDir.isDirectory) outDir.mkdirs()
    val outcome = runWithinLimit(args, setup, transport, progress)
    val report = reportFor(outcome, progress, transport.requestsSent, started, setup.now())
    if (outDir != null) writeReport(outDir, report)
    val failureClass = outcome.failureClass ?: "null"
    val requests = transport.requestsSent
    setup.print("requests_sent=$requests outcome=${outcome.word} failure_class=$failureClass")
    return when (outcome.word) {
        PASSED -> 0
        FAILED -> 1
        else -> 2
    }
}

/** The work runs on a second thread, so that a run that hangs can still be ended and reported. */
private fun runWithinLimit(
    args: List<String>,
    setup: RunSetup,
    transport: LiveTransport,
    progress: Progress
): Outcome {
    val finished = AtomicReference<Outcome?>(null)
    val worker = Thread { finished.set(work(args, setup, transport, progress)) }
    worker.isDaemon = true
    worker.start()
    worker.join(setup.limitMillis)
    if (worker.isAlive) {
        worker.interrupt()
        return Outcome(STOPPED, TIME_LIMIT)
    }
    return finished.get() ?: Outcome(STOPPED, INTERNAL_ERROR)
}

private fun work(
    args: List<String>,
    setup: RunSetup,
    transport: LiveTransport,
    progress: Progress
): Outcome = try {
    runBlocking { decide(args, setup, transport, progress) }
} catch (stop: Stop) {
    Outcome(STOPPED, safeClass(stop.failureClass))
} catch (refusal: OpenStatesException) {
    Outcome(STOPPED, safeClass(refusal.failureClass))
} catch (anything: Throwable) {
    Outcome(STOPPED, INTERNAL_ERROR)
}

private fun safeClass(name: String): String =
    if (CLASS_PATTERN.matches(name)) name else INTERNAL_ERROR

private suspend fun decide(
    args: List<String>,
    setup: RunSetup,
    transport: LiveTransport,
    progress: Progress
): Outcome {
    val options = parseOptions(args)
    if (!options.outDir.isDirectory) throw Stop(BAD_OPTIONS)
    val keys = EnvKeyProvider(setup.readVariable)
    if (keys.key() == null) throw Stop(FailureClass.NO_KEY)
    val bulk = readBulkFile(options.bulkFile, progress)
    val session = sessionOf(bulk.data)
    progress.session = session
    val entry = OpenStatesEntry(STATE_NAME, STATE_NAME, session, PAGE_SIZE)
    val known = identifiersOf(BulkReader.read(entry, bulk, Int.MAX_VALUE, COLUMNS))
    val clock = UtcClock { utc(setup.now()) }
    val client = OpenStatesClient(entry, keys, transport, clock, COLUMNS)
    val result = client.collect(WANTED_BILLS, null)
    progress.billsCollected = result.records.size
    val reason = transport.stopReason
    if (reason != null) throw Stop(reason)
    return judge(result, known, progress)
}

private fun judge(
    result: OpenStatesResult,
    known: Map<String, Set<String>>,
    progress: Progress
): Outcome {
    val failure = result.failureClass
    if (failure != null) {
        if (failure == FailureClass.http(FailureClass.LIMITED_STATUS)) throw Stop(RATE_LIMITED)
        if (failure in REFUSED_DATA) return Outcome(FAILED, failure)
        throw Stop(failure)
    }
    if (result.records.size < WANTED_BILLS) return Outcome(FAILED, TOO_FEW_BILLS)
    val inOrder = result.records.sortedBy { record -> record.itemIdentifier }
    val firstTen = inOrder.take(COMPARED_BILLS)
    progress.compared = firstTen.size
    var problem: String? = null
    for (record in firstTen) {
        val sourceIds = record.itemIdentifier?.let { identifier -> known[identifier] }
        if (sourceIds == null) {
            problem = problem ?: NOT_IN_BULK
        } else if (record.sourceId !in sourceIds) {
            problem = problem ?: ID_DIFFERS
        } else {
            progress.matched += 1
        }
    }
    return Outcome(if (problem == null) PASSED else FAILED, problem)
}

private fun identifiersOf(records: List<ConnectorRecord>): Map<String, Set<String>> {
    val known = HashMap<String, MutableSet<String>>()
    for (record in records) {
        val identifier = record.itemIdentifier ?: continue
        val sourceId = record.sourceId ?: continue
        known.getOrPut(identifier) { mutableSetOf() }.add(sourceId)
    }
    return known
}

private fun parseOptions(args: List<String>): Options {
    if (args.size != OPTION_COUNT) throw Stop(BAD_OPTIONS)
    val named = mutableMapOf<String, String>()
    for (at in 0 until OPTION_COUNT step 2) {
        val name = args[at]
        if ((name != BULK_OPTION && name != OUT_OPTION) || name in named) throw Stop(BAD_OPTIONS)
        named[name] = args[at + 1]
    }
    val bulk = named[BULK_OPTION]
    val out = named[OUT_OPTION]
    if (bulk.isNullOrEmpty() || out.isNullOrEmpty()) throw Stop(BAD_OPTIONS)
    return Options(File(bulk), File(out))
}

/** The folder named after `--out-dir`, if the arguments name one; the other options may be bad. */
private fun knownOutDir(args: List<String>): File? {
    val at = args.indexOf(OUT_OPTION)
    if (at < 0) return null
    val value = args.getOrNull(at + 1)
    return if (value.isNullOrEmpty() || value.startsWith("--")) null else File(value)
}

private fun readBulkFile(file: File, progress: Progress): BulkFile {
    val hash = try {
        sha256Of(file)
    } catch (error: IOException) {
        throw Stop(BAD_ZIP)
    }
    progress.bulkSha256 = hash
    val data = try {
        bulkMemberOf(file)
    } catch (error: IOException) {
        throw Stop(BAD_ZIP)
    }
    return BulkFile(data, utc(Instant.ofEpochMilli(file.lastModified())))
}

private fun sha256Of(file: File): String {
    val digest = MessageDigest.getInstance("SHA-256")
    file.inputStream().use { stream ->
        val buffer = ByteArray(BUFFER_BYTES)
        while (true) {
            val count = stream.read(buffer)
            if (count < 0) break
            digest.update(buffer, 0, count)
        }
    }
    val hex = StringBuilder()
    for (byte in digest.digest()) {
        hex.append(HEX_DIGITS[(byte.toInt() shr 4) and 0xF])
        hex.append(HEX_DIGITS[byte.toInt() and 0xF])
    }
    return hex.toString()
}

private fun bulkMemberOf(file: File): ByteArray {
    ZipFile(file).use { zip ->
        val members = zip.entries().asSequence()
            .filter { entry -> !entry.isDirectory && entry.name.endsWith(BULK_SUFFIX) }
            .toList()
        val member = members.singleOrNull() ?: throw Stop(BAD_ZIP)
        if (member.size > BULK_LIMIT_BYTES) throw Stop(BAD_ZIP)
        return readCapped(zip.getInputStream(member))
    }
}

private fun readCapped(source: InputStream): ByteArray {
    source.use { stream ->
        val collected = ByteArrayOutputStream()
        val buffer = ByteArray(BUFFER_BYTES)
        while (true) {
            val count = stream.read(buffer)
            if (count < 0) break
            collected.write(buffer, 0, count)
            if (collected.size() > BULK_LIMIT_BYTES) throw Stop(BAD_ZIP)
        }
        return collected.toByteArray()
    }
}

/** The one value of the `session_identifier` column; none, or more than one, is no session. */
private fun sessionOf(data: ByteArray): String {
    val rows = BulkReader.parseCsv(OpenStatesClient.decodeUtf8(data))
    val header = rows.firstOrNull() ?: throw Stop(BAD_SESSION)
    if (header.count { name -> name == SESSION_COLUMN } != 1) throw Stop(BAD_SESSION)
    val at = header.indexOf(SESSION_COLUMN)
    val values = rows.drop(1)
        .filter { row -> row.isNotEmpty() }
        .map { row -> row.getOrNull(at).orEmpty() }
        .toSet()
    val value = values.singleOrNull() ?: throw Stop(BAD_SESSION)
    if (value.isEmpty()) throw Stop(BAD_SESSION)
    return value
}

private fun utc(moment: Instant): String = moment.truncatedTo(ChronoUnit.SECONDS).toString()

private fun textOrNull(value: String?): JsonElement =
    if (value == null) JsonNull else JsonPrimitive(value)

private fun reportFor(
    outcome: Outcome,
    progress: Progress,
    requests: Int,
    started: Instant,
    ended: Instant
): JsonObject = JsonObject(
    linkedMapOf<String, JsonElement>(
        "requests_sent" to JsonPrimitive(requests),
        "outcome" to JsonPrimitive(outcome.word),
        "failure_class" to textOrNull(outcome.failureClass),
        "state" to JsonPrimitive(STATE_NAME),
        "session" to textOrNull(progress.session),
        "started_utc" to JsonPrimitive(utc(started)),
        "ended_utc" to JsonPrimitive(utc(ended)),
        "bills_collected" to JsonPrimitive(progress.billsCollected),
        "compared" to JsonPrimitive(progress.compared),
        "matched" to JsonPrimitive(progress.matched),
        "bulk_sha256" to textOrNull(progress.bulkSha256)
    )
)

private fun writeReport(outDir: File, report: JsonObject) {
    try {
        File(outDir, REPORT_NAME).writeText(report.toString() + "\n", Charsets.UTF_8)
    } catch (error: IOException) {
        // The line on the screen is all that is left; there is nowhere else to say it.
    }
}
