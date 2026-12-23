package org.civicwindow.data.legistar

import java.time.Instant

/*
 * What the connector needs from outside. Each port reports a failure as a value and does
 * not throw: an exception would lose the records already mapped.
 */

/** Why a request got no complete reply. */
enum class TransportFailure {
    TIMEOUT,
    NETWORK_ERROR,
    INCOMPLETE_RESPONSE
}

/** What one request gave. */
sealed interface TransportResult {
    /** A reply. [location] is the redirect target the source sent, if it sent one. */
    class Reply(val status: Int, val body: ByteArray = ByteArray(0), val location: String? = null) :
        TransportResult

    /** No complete reply. */
    class Failed(val failure: TransportFailure) : TransportResult
}

/**
 * Sends one GET request.
 *
 * An implementation must:
 * - send the request once and never repeat it by itself, so that the connector's pause and
 *   retry limit cover every request;
 * - follow no redirect itself, and return the status and the Location header, so that the
 *   connector applies the HTTPS rule and the pause to every request;
 * - give up after [timeoutMillis] and report [TransportFailure.TIMEOUT];
 * - read at most [readLimit] bytes of the body and then stop;
 * - report [TransportFailure.INCOMPLETE_RESPONSE] when the body ends before the declared
 *   length;
 * - send no credential, and take no proxy from the environment.
 */
fun interface LegistarTransport {
    fun get(url: String, timeoutMillis: Long, readLimit: Int): TransportResult
}

/** One element of a reply's list, reduced to what the connector reads. */
sealed interface ParsedItem {
    /** Not a JSON object. */
    data object NotAnObject : ParsedItem

    /** An object with no MatterId key. */
    data object NoMatterId : ParsedItem

    /** A MatterId that is not a whole number that fits a Long: a text, a decimal, a flag. */
    data object OtherMatterId : ParsedItem

    /** A whole-number MatterId. The connector checks that it is positive. */
    data class WholeMatterId(val value: Long) : ParsedItem
}

/** A reply body after parsing. */
sealed interface ParsedReply {
    /** Not UTF-8 JSON. */
    data object NotJson : ParsedReply

    /** JSON that is not a list. */
    data object NotAList : ParsedReply

    /** A list, in the order of the reply. */
    data class Page(val items: List<ParsedItem>) : ParsedReply
}

/** Parses a reply body as UTF-8 JSON, with or without a byte order mark. */
fun interface LegistarReplyParser {
    fun parse(body: ByteArray): ParsedReply
}

/** The current time. */
fun interface LegistarClock {
    fun now(): Instant
}

/** Waits between two requests. */
fun interface LegistarPause {
    fun pause(seconds: Double)
}
