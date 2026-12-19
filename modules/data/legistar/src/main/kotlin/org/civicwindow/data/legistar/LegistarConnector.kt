package org.civicwindow.data.legistar

import java.net.URI
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.ceil

/**
 * What one collection gave.
 *
 * Read [failure] first. When it is not null the list is partial, whatever its length.
 * [attempts] counts tries of a page; the redirects followed inside a try are not counted.
 */
data class LegistarResult(
    val records: List<LegistarRecord>,
    val failure: FailureClass?,
    val attempts: Int
) {
    /** The source answered, and it had no matter to give. */
    val answeredWithNothing: Boolean
        get() = failure == null && records.isEmpty() && attempts > 0
}

/**
 * Pages through the matters of one registry entry and maps each to a record.
 *
 * Requests go one at a time, with the entry's pause before every request but the first this
 * instance sends. The calls block, so a caller keeps them off the main thread.
 */
class LegistarConnector(
    private val entry: RegistryEntry,
    private val transport: LegistarTransport,
    private val parser: LegistarReplyParser,
    private val clock: LegistarClock,
    private val pause: LegistarPause
) {
    private var hasSentRequest = false

    /**
     * Returns the first matters, at most [wanted] of them, in ascending ID order.
     *
     * An empty page ends the collection with no failure. Records mapped before a failure are
     * returned with it. A [wanted] of zero or less sends no request.
     */
    @Synchronized
    fun collect(wanted: Int): LegistarResult {
        entry.check()?.let { return LegistarResult(emptyList(), it, 0) }
        val progress = Progress()
        val failure = readPages(wanted, progress)
        return LegistarResult(progress.records.toList(), failure, progress.attempts)
    }

    private fun readPages(wanted: Int, progress: Progress): FailureClass? {
        while (progress.records.size < wanted) {
            val held = progress.records.size
            val top = minOf(entry.healthPolicy.pageSize, wanted - held)
            val body =
                when (val fetched = fetch(pageUrl(top, held), progress)) {
                    is Fetched.Failed -> return fetched.failure
                    is Fetched.Body -> fetched.bytes
                }
            val reply = parser.parse(body)
            val retrievedAt = TIME_FORMAT.format(clock.now())
            val items =
                when (reply) {
                    ParsedReply.NotJson -> return FailureClass.BadData
                    ParsedReply.NotAList -> return FailureClass.UnexpectedShape
                    is ParsedReply.Page -> reply.items
                }
            if (items.size > top) return FailureClass.UnexpectedShape
            if (items.isEmpty()) return null
            for (item in items) {
                val failure = add(item, retrievedAt, progress)
                if (failure != null) return failure
            }
        }
        return null
    }

    private fun add(item: ParsedItem, retrievedAt: String, progress: Progress): FailureClass? {
        val id =
            when (item) {
                ParsedItem.NotAnObject -> return FailureClass.UnexpectedShape
                ParsedItem.NoMatterId -> return FailureClass.MissingField
                ParsedItem.OtherMatterId -> return FailureClass.UnexpectedShape
                is ParsedItem.WholeMatterId -> item.value
            }
        if (id <= 0) return FailureClass.UnexpectedShape
        if (id in progress.seen) return FailureClass.DuplicateIds
        if (id <= progress.lastId) return FailureClass.OrderViolation
        progress.seen.add(id)
        progress.lastId = id
        progress.records.add(
            LegistarRecord(
                municipality = entry.municipality,
                sourceId = id.toString(),
                sourceLink = "${entry.apiRoot}/${entry.client}/matters/$id",
                retrievedAt = retrievedAt
            )
        )
        return null
    }

    private fun pageUrl(top: Int, skip: Int): String =
        "${entry.apiRoot}/${entry.client}/matters" +
            "?\$filter=MatterId%20gt%200&\$orderby=MatterId%20asc" +
            "&\$top=$top&\$skip=$skip"

    /** Tries one page, again for a retried failure, up to the entry's limit. */
    private fun fetch(url: String, progress: Progress): Fetched {
        var retries = 0
        while (true) {
            progress.attempts++
            val fetched = attempt(url)
            val tryAgain =
                fetched is Fetched.Failed &&
                    fetched.failure.isRetried &&
                    retries < entry.healthPolicy.maxRetries
            if (!tryAgain) return fetched
            retries++
        }
    }

    /** One try: the request and the redirects it leads to. */
    private fun attempt(url: String): Fetched {
        var current = url
        var redirects = 0
        while (true) {
            // The HTTPS rule, for the first address and for every redirect target.
            if (!current.startsWith("https://", ignoreCase = true)) {
                return Fetched.Failed(FailureClass.NotHttps)
            }
            val reply =
                when (val result = send(current)) {
                    is TransportResult.Failed -> return Fetched.Failed(classOf(result.failure))
                    is TransportResult.Reply -> result
                }
            val location = reply.location
            val isRedirect = reply.status in REDIRECT_STATUSES && redirects < MAX_REDIRECTS
            if (isRedirect && location != null) {
                current =
                    resolve(current, location)
                        ?: return Fetched.Failed(FailureClass.Http(reply.status))
                redirects++
                continue
            }
            if (reply.status != 200) return Fetched.Failed(FailureClass.Http(reply.status))
            // The size cap. The transport stops reading one byte past it.
            if (reply.body.size > entry.healthPolicy.maxBodyBytes) {
                return Fetched.Failed(FailureClass.ResponseTooLarge)
            }
            return Fetched.Body(reply.body)
        }
    }

    private fun send(url: String): TransportResult {
        val health = entry.healthPolicy
        if (hasSentRequest) pause.pause(health.pauseSeconds)
        hasSentRequest = true
        // Rounded up and at least 1: a timeout of 0 means "no limit" to many HTTP clients.
        val timeoutMillis = ceil(health.timeoutSeconds * 1000).toLong().coerceAtLeast(1L)
        return transport.get(url, timeoutMillis, health.maxBodyBytes + 1)
    }

    private fun resolve(base: String, location: String): String? =
        try {
            URI(base).resolve(location).toString()
        } catch (_: IllegalArgumentException) {
            null
        } catch (_: java.net.URISyntaxException) {
            null
        }

    private fun classOf(failure: TransportFailure): FailureClass =
        when (failure) {
            TransportFailure.TIMEOUT -> FailureClass.Timeout
            TransportFailure.NETWORK_ERROR -> FailureClass.NetworkError
            TransportFailure.INCOMPLETE_RESPONSE -> FailureClass.IncompleteResponse
        }

    private class Progress {
        val records = mutableListOf<LegistarRecord>()
        val seen = mutableSetOf<Long>()
        var lastId = 0L
        var attempts = 0
    }

    private sealed interface Fetched {
        class Body(val bytes: ByteArray) : Fetched

        class Failed(val failure: FailureClass) : Fetched
    }

    private companion object {
        val REDIRECT_STATUSES = setOf(301, 302, 303, 307, 308)

        /** The limit of the HTTP library that the L323 script used. */
        const val MAX_REDIRECTS = 10

        val TIME_FORMAT: DateTimeFormatter =
            DateTimeFormatter
                .ofPattern("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.ROOT)
                .withZone(ZoneOffset.UTC)
    }
}
