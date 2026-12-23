package org.civicwindow.data.legistar.countcheck

import java.io.File
import java.io.IOException
import java.net.Proxy
import java.net.URL
import java.nio.file.Files
import java.time.Instant
import java.time.format.DateTimeParseException
import java.time.temporal.ChronoUnit
import javax.net.ssl.HttpsURLConnection
import kotlin.system.exitProcess
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.civicwindow.data.legistar.HealthPolicy
import org.civicwindow.data.legistar.JsonReplyParser
import org.civicwindow.data.legistar.LegistarClock
import org.civicwindow.data.legistar.LegistarConnector
import org.civicwindow.data.legistar.LegistarPause
import org.civicwindow.data.legistar.LegistarRecord
import org.civicwindow.data.legistar.LegistarResult
import org.civicwindow.data.legistar.LegistarTransport
import org.civicwindow.data.legistar.RegistryEntry
import org.civicwindow.data.legistar.UrlConnectionTransport

// The count check of L328: it runs the connector for each city of a list and counts the records.
//
// stored mode:  list + stored IDs --> StoredTransport ---\
//                                                          connector --> records, result file
// network mode: list --> CountingTransport --> source ---/
//
// Nothing from a reply is printed, and the result file holds no title and no reply text.

private const val WANTED = 50
private const val STORED_PAGE_SIZE = 20
private const val NETWORK_PAGE_SIZE = 50
private const val MAX_REQUESTS = 4
private const val LIMIT_MILLIS = 180_000L
private const val CITY_PAUSE_SECONDS = 1.0

private const val RESULT_NAME = "count_check_result.json"
private const val MATTERS_NAME = "matters.jsonl"
private const val SUMMARY_NAME = "run_summary.json"
private const val SETTINGS_NAME = "settings.gradle.kts"

private const val MODE = "--mode"
private const val REGISTRY = "--registry"
private const val OUT_DIR = "--out-dir"
private const val STORED = "--stored"
private const val ALLOW = "--allow-requests"
private const val STORED_MODE = "stored"
private const val NETWORK_MODE = "network"

private const val BAD_OPTIONS = "bad_options"
private const val BAD_LIST = "bad_list"
private const val NO_ENTRIES = "no_entries"
private const val BAD_ENTRY = "bad_entry"
private const val MISSING_STORED_FILE = "missing_stored_file"
private const val SUMMARY_MISMATCH = "summary_mismatch"
private const val STORED_HASH_DIFFERS = "stored_hash_differs"
private const val BAD_STORED_FILE = "bad_stored_file"
private const val MIXED_TIMES = "mixed_times"
private const val OUT_DIR_NOT_EMPTY = "out_dir_not_empty"
private const val OUT_DIR_IN_REPO = "out_dir_in_repo"
private const val INTERNAL_ERROR = "internal_error"

private const val LIST_KEY = "approved_municipalities"
private val ENTRY_KEYS = setOf(
    "client",
    "api_root",
    "municipality",
    "authority",
    "access_method",
    "version",
    "owner",
    "health_policy"
)
private val POLICY_KEYS = setOf(
    "pause_seconds",
    "max_retries",
    "timeout_seconds",
    "max_body_bytes",
    "page_size"
)
private val LINE_KEYS = setOf("municipality", "source_id", "source_link", "retrieved_at")
private val SOURCE_ID = Regex("[1-9][0-9]*")

/** Why the run ends early. The reason is one of the names above or in CountTransports. */
private class Stop(val reason: String) : Exception(reason)

/** What a run takes from outside. A test hands over its own; the defaults are the real ones. */
internal class RunSetup(
    /** Makes the connection for an address. A test points it at its own server. */
    val connect: (URL) -> HttpsURLConnection = ::connectDirect,
    /** The transport of the network mode: the connector's own, sending each request once. */
    val network: LegistarTransport = UrlConnectionTransport(open = connect),
    val now: () -> Instant = { Instant.now() },
    val millis: () -> Long = { System.nanoTime() / 1_000_000 },
    val pause: (Double) -> Unit = { seconds -> Thread.sleep((seconds * 1000).toLong()) },
    val print: (String) -> Unit = { line -> println(line) }
)

private fun connectDirect(url: URL): HttpsURLConnection =
    url.openConnection(Proxy.NO_PROXY) as HttpsURLConnection

private class Options(
    val mode: String,
    val registry: File,
    val outDir: File,
    val allowed: Int?,
    val stored: Map<String, File>
)

private class CityList(val entries: List<RegistryEntry>, val sha256: String)

private class StoredRun(val records: List<LegistarRecord>, val time: Instant, val sha256: String)

/** What the run has reached, for the result file. */
private class Progress {
    var mode: String? = null
    var listSha256: String? = null
    var cities = 0
    var citiesMet = 0
    var counter: RequestCounter? = null
    val rows = mutableListOf<JsonObject>()

    val requestsSent: Int
        get() = counter?.sent ?: 0
}

private class Deadline(private val millis: () -> Long) {
    private val end = millis() + LIMIT_MILLIS

    fun isOver(): Boolean = millis() >= end
}

fun main(args: Array<String>) {
    exitProcess(runCountCheck(args.toList()))
}

/** Runs the check and returns the exit code: 0 every city met, 1 not every city, 2 stopped. */
internal fun runCountCheck(args: List<String>, setup: RunSetup = RunSetup()): Int {
    val started = setup.now()
    val deadline = Deadline(setup.millis)
    val progress = Progress()
    var outDir: File? = null
    var stop: String? = try {
        val options = parseOptions(args)
        val list = readList(options.registry)
        checkAgainstList(options, list.entries)
        prepare(options.outDir)
        outDir = options.outDir
        progress.mode = options.mode
        progress.listSha256 = list.sha256
        progress.cities = list.entries.size
        if (options.mode == STORED_MODE) {
            runStored(options, list.entries, setup, deadline, progress)
        } else {
            runNetwork(options, list.entries, setup, deadline, progress)
        }
        null
    } catch (early: Stop) {
        early.reason
    } catch (_: IOException) {
        WRITE_FAILED
    } catch (_: Exception) {
        INTERNAL_ERROR
    }
    var outcome = when {
        stop != null -> "stopped"
        progress.citiesMet == progress.cities -> "passed"
        else -> "failed"
    }
    val folder = outDir
    if (folder != null) {
        val report = reportOf(progress, outcome, stop, started, setup.now())
        try {
            File(folder, RESULT_NAME).writeText(report.toString() + "\n")
        } catch (_: IOException) {
            stop = WRITE_FAILED
            outcome = "stopped"
        }
    }
    setup.print("requests_sent=${progress.requestsSent} outcome=$outcome stop=$stop")
    return when (outcome) {
        "passed" -> 0
        "failed" -> 1
        else -> 2
    }
}

private fun parseOptions(args: List<String>): Options {
    if (args.size % 2 != 0) throw Stop(BAD_OPTIONS)
    val single = mutableMapOf<String, String>()
    val stored = mutableMapOf<String, File>()
    for ((name, value) in args.chunked(2)) {
        if (value.isEmpty()) throw Stop(BAD_OPTIONS)
        if (name == STORED) {
            val client = value.substringBefore('=', "")
            val folder = value.substringAfter('=', "")
            if (client.isEmpty() || folder.isEmpty()) throw Stop(BAD_OPTIONS)
            if (stored.put(client, File(folder)) != null) throw Stop(BAD_OPTIONS)
        } else if (single.put(name, value) != null) {
            throw Stop(BAD_OPTIONS)
        }
    }
    val mode = single[MODE] ?: throw Stop(BAD_OPTIONS)
    val names = when (mode) {
        STORED_MODE -> setOf(MODE, REGISTRY, OUT_DIR)
        NETWORK_MODE -> setOf(MODE, REGISTRY, OUT_DIR, ALLOW)
        else -> throw Stop(BAD_OPTIONS)
    }
    if (single.keys != names) throw Stop(BAD_OPTIONS)
    if (mode == NETWORK_MODE && stored.isNotEmpty()) throw Stop(BAD_OPTIONS)
    val allowed = single[ALLOW]?.let { it.toIntOrNull() ?: throw Stop(BAD_OPTIONS) }
    val registry = File(single.getValue(REGISTRY))
    return Options(mode, registry, File(single.getValue(OUT_DIR)), allowed, stored)
}

/** The options that can only be judged once the list is read. */
private fun checkAgainstList(options: Options, entries: List<RegistryEntry>) {
    val fits = if (options.mode == STORED_MODE) {
        options.stored.keys == entries.map { it.client }.toSet()
    } else {
        options.allowed == entries.size && entries.size <= MAX_REQUESTS
    }
    if (!fits) throw Stop(BAD_OPTIONS)
}

private fun readList(file: File): CityList {
    val bytes = try {
        file.readBytes()
    } catch (_: IOException) {
        throw Stop(BAD_LIST)
    }
    val root = objectIn(bytes.decodeToString()) ?: throw Stop(BAD_LIST)
    if (root.keys != setOf(LIST_KEY)) throw Stop(BAD_LIST)
    val list = root[LIST_KEY] as? JsonArray ?: throw Stop(BAD_LIST)
    if (list.isEmpty()) throw Stop(NO_ENTRIES)
    val entries = list.map(::entryOf)
    val clients = entries.map { it.client }.toSet()
    if (entries.any { it.check() != null } || clients.size != entries.size) throw Stop(BAD_ENTRY)
    return CityList(entries, sha256Of(bytes))
}

private fun entryOf(element: JsonElement): RegistryEntry {
    val entry = element as? JsonObject ?: throw Stop(BAD_LIST)
    if (entry.keys != ENTRY_KEYS) throw Stop(BAD_LIST)
    val policy = entry["health_policy"] as? JsonObject ?: throw Stop(BAD_LIST)
    if (policy.keys != POLICY_KEYS) throw Stop(BAD_LIST)
    return RegistryEntry(
        client = textOf(entry, "client"),
        apiRoot = textOf(entry, "api_root"),
        municipality = textOf(entry, "municipality"),
        authority = textOf(entry, "authority"),
        accessMethod = textOf(entry, "access_method"),
        version = textOf(entry, "version"),
        owner = textOf(entry, "owner"),
        healthPolicy = HealthPolicy(
            pauseSeconds = decimalOf(policy, "pause_seconds"),
            maxRetries = wholeOf(policy, "max_retries"),
            timeoutSeconds = decimalOf(policy, "timeout_seconds"),
            maxBodyBytes = wholeOf(policy, "max_body_bytes"),
            pageSize = wholeOf(policy, "page_size")
        )
    )
}

private fun objectIn(text: String): JsonObject? = try {
    Json.parseToJsonElement(text) as? JsonObject
} catch (_: SerializationException) {
    null
} catch (_: IllegalArgumentException) {
    null
}

/** The text under [key], or null when there is none or it is not a text. */
private fun textIn(owner: JsonObject, key: String): String? =
    (owner[key] as? JsonPrimitive)?.takeIf { it.isString }?.content

private fun textOf(entry: JsonObject, key: String): String =
    textIn(entry, key) ?: throw Stop(BAD_ENTRY)

private fun numberOf(policy: JsonObject, key: String): String =
    (policy[key] as? JsonPrimitive)?.takeIf { !it.isString }?.content ?: throw Stop(BAD_ENTRY)

private fun decimalOf(policy: JsonObject, key: String): Double =
    numberOf(policy, key).toDoubleOrNull() ?: throw Stop(BAD_ENTRY)

private fun wholeOf(policy: JsonObject, key: String): Int =
    numberOf(policy, key).toIntOrNull() ?: throw Stop(BAD_ENTRY)

/** True when [folder] lies in a repository, as written or behind a link. It may not exist yet. */
private fun isInRepo(folder: File): Boolean {
    val given = folder.absoluteFile
    val present = generateSequence(given) { it.parentFile }.firstOrNull { it.exists() }
    val real = present?.toPath()?.toRealPath()?.toFile()
    return listOfNotNull(given.normalize(), real).any { start ->
        generateSequence(start) { it.parentFile }.any { File(it, SETTINGS_NAME).isFile }
    }
}

/** Makes the output folder and shows that it can be written to, before any request. */
private fun prepare(outDir: File) {
    if (outDir.exists() && !outDir.isDirectory) throw Stop(WRITE_FAILED)
    if (isInRepo(outDir)) throw Stop(OUT_DIR_IN_REPO)
    if (!outDir.list().isNullOrEmpty()) throw Stop(OUT_DIR_NOT_EMPTY)
    Files.createDirectories(outDir.toPath())
    val probe = File(outDir, "probe.tmp")
    probe.writeText("probe")
    Files.delete(probe.toPath())
}

private fun readStored(entry: RegistryEntry, folder: File): StoredRun {
    val matters = File(folder, MATTERS_NAME)
    val summaryFile = File(folder, SUMMARY_NAME)
    if (!matters.isFile || !summaryFile.isFile) throw Stop(MISSING_STORED_FILE)
    val summaryText = storedBytes(summaryFile).decodeToString()
    val summary = objectIn(summaryText) ?: throw Stop(SUMMARY_MISMATCH)
    val sameRun = textIn(summary, "client") == entry.client
    if (!sameRun || textIn(summary, "outcome") != "success") throw Stop(SUMMARY_MISMATCH)
    val bytes = storedBytes(matters)
    val sha256 = sha256Of(bytes)
    if (textIn(summary, "matters_sha256") != sha256) throw Stop(STORED_HASH_DIFFERS)
    val text = bytes.decodeToString().removeSuffix("\n")
    val records = if (text.isEmpty()) emptyList() else text.split("\n").map(::recordOf)
    val times = records.map { it.retrievedAt }.toSet()
    if (times.size > 1) throw Stop(MIXED_TIMES)
    val time = times.singleOrNull()?.let(::instantOf) ?: Instant.EPOCH
    return StoredRun(records, time, sha256)
}

private fun storedBytes(file: File): ByteArray = try {
    file.readBytes()
} catch (_: IOException) {
    throw Stop(MISSING_STORED_FILE)
}

private fun recordOf(line: String): LegistarRecord {
    val fields = objectIn(line) ?: throw Stop(BAD_STORED_FILE)
    if (fields.keys != LINE_KEYS) throw Stop(BAD_STORED_FILE)
    fun field(key: String) = textIn(fields, key) ?: throw Stop(BAD_STORED_FILE)
    val id = field("source_id")
    if (!SOURCE_ID.matches(id) || id.toLongOrNull() == null) throw Stop(BAD_STORED_FILE)
    return LegistarRecord(
        municipality = field("municipality"),
        sourceId = id,
        sourceLink = field("source_link"),
        retrievedAt = field("retrieved_at")
    )
}

private fun instantOf(text: String): Instant = try {
    Instant.parse(text)
} catch (_: DateTimeParseException) {
    throw Stop(BAD_STORED_FILE)
}

private fun runStored(
    options: Options,
    entries: List<RegistryEntry>,
    setup: RunSetup,
    deadline: Deadline,
    progress: Progress
) {
    // Every file is read and checked before the first city is run.
    val runs = entries.map { it to readStored(it, options.stored.getValue(it.client)) }
    for ((entry, run) in runs) {
        if (deadline.isOver()) throw Stop(TIME_LIMIT)
        val transport = StoredTransport(
            "${entry.apiRoot}/${entry.client}/matters",
            run.records.map { it.sourceId.toLong() },
            deadline::isOver
        )
        // A replay must not claim today as the retrieval time.
        val clock = LegistarClock { run.time }
        val result = collect(entry, STORED_PAGE_SIZE, transport, clock, LegistarPause {})
        val met = transport.stop == null && isMet(result, run.records)
        finishCity(entry, result, transport, run.sha256, null, met, options, setup, progress)
    }
}

private fun runNetwork(
    options: Options,
    entries: List<RegistryEntry>,
    setup: RunSetup,
    deadline: Deadline,
    progress: Progress
) {
    val counter = RequestCounter(entries.size)
    progress.counter = counter
    for ((at, entry) in entries.withIndex()) {
        // The connector pauses between its own requests only, and each city has its own.
        if (at > 0) setup.pause(CITY_PAUSE_SECONDS)
        if (deadline.isOver()) throw Stop(TIME_LIMIT)
        val rawFile = File(options.outDir, "raw/${entry.client}.json")
        val transport =
            CountingTransport(entry.client, counter, setup.network, deadline::isOver, rawFile)
        val clock = LegistarClock { setup.now() }
        val pause = LegistarPause(setup.pause)
        val result = collect(entry, NETWORK_PAGE_SIZE, transport, clock, pause)
        val met = transport.stop == null && isMet(result, null)
        val sha256 = transport.replySha256
        val size = transport.replySize
        finishCity(entry, result, transport, sha256, size, met, options, setup, progress)
    }
}

/** Runs the connector for one city, with this program's page size and no retry. */
private fun collect(
    entry: RegistryEntry,
    pageSize: Int,
    transport: LegistarTransport,
    clock: LegistarClock,
    pause: LegistarPause
): LegistarResult {
    val policy = entry.healthPolicy.copy(pageSize = pageSize, maxRetries = 0)
    val own = entry.copy(healthPolicy = policy)
    return LegistarConnector(own, transport, JsonReplyParser(), clock, pause).collect(WANTED)
}

private fun isMet(result: LegistarResult, stored: List<LegistarRecord>?): Boolean {
    val records = result.records
    val complete = result.failure == null &&
        records.map { it.sourceId }.toSet().size >= WANTED &&
        records.all { it.sourceId.isNotBlank() && it.sourceLink.isNotBlank() }
    return complete && (stored == null || stored.take(records.size) == records)
}

/**
 * Writes the city's records and its row, and ends the run if the transport names a reason other
 * than a short reply.
 */
private fun finishCity(
    entry: RegistryEntry,
    result: LegistarResult,
    transport: CheckTransport,
    sha256: String?,
    replySize: Int?,
    met: Boolean,
    options: Options,
    setup: RunSetup,
    progress: Progress
) {
    // After a refusal the connector reports a network error; the stop's name says what happened.
    val failure = transport.stop ?: result.failure?.code
    val ids = result.records.map { it.sourceId }
    progress.rows.add(
        JsonObject(
            linkedMapOf<String, JsonElement>(
                "client" to JsonPrimitive(entry.client),
                "wanted" to JsonPrimitive(WANTED),
                "returned" to JsonPrimitive(ids.size),
                "different_ids" to JsonPrimitive(ids.toSet().size),
                "first_id" to textOrNull(ids.firstOrNull()),
                "last_id" to textOrNull(ids.lastOrNull()),
                "failure_class" to textOrNull(failure),
                "sha256" to textOrNull(sha256),
                "reply_bytes" to JsonPrimitive(replySize),
                "replies" to JsonPrimitive(transport.replies),
                "met" to JsonPrimitive(met)
            )
        )
    )
    if (met) progress.citiesMet++
    writeRecords(File(options.outDir, entry.client), result.records)
    val returned = ids.size
    setup.print("client=${entry.client} returned=$returned met=$met failure_class=$failure")
    // A short city is not met, but the cities after it are still asked.
    transport.stop?.takeIf { it != SHORT_REPLY }?.let { throw Stop(it) }
}

/** One file for each record, with the four names of the civic record schema. */
private fun writeRecords(folder: File, records: List<LegistarRecord>) {
    Files.createDirectories(folder.toPath())
    for (record in records) {
        val fields = JsonObject(
            linkedMapOf<String, JsonElement>(
                "municipality" to JsonPrimitive(record.municipality),
                "source_id" to JsonPrimitive(record.sourceId),
                "source_link" to JsonPrimitive(record.sourceLink),
                "retrieved_at" to JsonPrimitive(record.retrievedAt)
            )
        )
        File(folder, "${record.sourceId}.json").writeText(fields.toString() + "\n")
    }
}

private fun textOrNull(value: String?): JsonElement =
    if (value == null) JsonNull else JsonPrimitive(value)

private fun utc(moment: Instant): String = moment.truncatedTo(ChronoUnit.SECONDS).toString()

private fun reportOf(
    progress: Progress,
    outcome: String,
    stop: String?,
    started: Instant,
    ended: Instant
): JsonObject = JsonObject(
    linkedMapOf<String, JsonElement>(
        "mode" to textOrNull(progress.mode),
        "started_utc" to JsonPrimitive(utc(started)),
        "ended_utc" to JsonPrimitive(utc(ended)),
        "list_sha256" to textOrNull(progress.listSha256),
        "requests_sent" to JsonPrimitive(progress.requestsSent),
        "outcome" to JsonPrimitive(outcome),
        "stop" to textOrNull(stop),
        "cities" to JsonArray(progress.rows)
    )
)
