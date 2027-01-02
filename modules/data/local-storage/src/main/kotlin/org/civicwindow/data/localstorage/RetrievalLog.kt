package org.civicwindow.data.localstorage

import java.time.Duration
import java.time.Instant
import java.time.format.DateTimeParseException
import kotlinx.coroutines.flow.Flow

// DRAFT (L333 Phase A). Written, never compiled. No network import.
//
// The retrieval log: the types, the refusal rules and the status computation. The rules are pure
// functions with no database access, and retrieval_outcome_model.py states the same rules in
// Python. See OUTCOMES_DESIGN.md. java.time needs API 26, the project's minimum (ADR-0003).

/** The four outcomes of a retrieval for one source. MISSING_MODEL is not a retrieval attempt. */
enum class RetrievalOutcome {
    SUCCESS,
    EMPTY_SUCCESS,
    FAILED,
    MISSING_MODEL
}

/** One outcome to store. `sourceKey` is the registry entry's `client` value. */
data class FetchEvent(
    val sourceKey: String,
    val finishedAt: String,
    val outcome: RetrievalOutcome,
    val failureClass: String? = null,
    val recordCount: Int = 0,
    val rejectedCount: Int = 0
)

/** Whether a source's last success is recent enough for the caller's threshold. */
enum class Freshness {
    NEVER_SUCCEEDED,
    FRESH,
    STALE
}

/** What the log knows about one source. Every time is a stored `finishedAt` value. */
data class SourceStatus(
    val sourceKey: String,
    val lastAttempt: FetchEvent?,
    val lastSuccessAt: String?,
    val suspectEmptySince: String?,
    val modelMissingSince: String?,
    val freshness: Freshness
)

/** The name of each rule that refuses an input. */
enum class FetchRule {
    BLANK_SOURCE_KEY,
    BAD_TIME,
    NEGATIVE_COUNT,
    SUCCESS_WITH_FAILURE_CLASS,
    SUCCESS_WITHOUT_RECORDS,
    EMPTY_SUCCESS_WITH_FAILURE_CLASS,
    EMPTY_SUCCESS_WITH_COUNTS,
    FAILED_WITHOUT_FAILURE_CLASS,
    MISSING_MODEL_WITH_FAILURE_CLASS,
    MISSING_MODEL_WITH_COUNTS,
    RECORDS_REQUIRE_STORE_RETRIEVAL,
    RECORD_COUNT_MISMATCH,
    CALLER_SET_FETCH_EVENT_ID,
    NEGATIVE_THRESHOLD
}

/** An input was refused. Nothing was written. */
class FetchRefusedException(val rule: FetchRule) : IllegalArgumentException(rule.name)

interface RetrievalLog {
    /** Stores an outcome that has no records (`recordCount` is 0) and returns its identifier. */
    suspend fun recordOutcome(event: FetchEvent): Long

    /** The status of one source at `now`, with the caller's staleness threshold. */
    suspend fun sourceStatus(sourceKey: String, now: String, staleAfterSeconds: Long): SourceStatus

    /**
     * The status of each source that has an event in the log, by the rules of [sourceStatus], in
     * the order of the keys. A source that was never asked has no event and isn't in the list. An
     * empty log gives an empty list.
     */
    suspend fun listSourceStatuses(now: String, staleAfterSeconds: Long): List<SourceStatus>

    /**
     * The number of the newest event, or null while the log is empty: once at the start, and
     * again after each new event. Events in quick succession can come as one value. It says only
     * that the statuses may have changed, so the caller then asks [listSourceStatuses]. A status
     * also grows old with time alone, and this flow gives nothing then: a screen that stays open
     * asks again with the time of that moment.
     */
    fun newestEvent(): Flow<Long?>

    /** The time of the source's last success, or null when it never succeeded. */
    suspend fun lastSuccess(sourceKey: String): String?

    /** The source's outcomes, oldest first. */
    suspend fun listOutcomes(sourceKey: String): List<FetchEvent>

    /** The source of an event. Null (source unknown) for a null identifier or no such event. */
    suspend fun sourceKeyOfEvent(fetchEventId: Long?): String?
}

private val TIME_FORM = Regex(
    "(?!0000)[0-9]{4}-[0-9]{2}-[0-9]{2}T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]Z"
)

private fun refuseIf(condition: Boolean, rule: FetchRule) {
    if (condition) {
        throw FetchRefusedException(rule)
    }
}

private fun parseTime(value: String): Instant {
    refuseIf(!TIME_FORM.matches(value), FetchRule.BAD_TIME)
    return try {
        Instant.parse(value)
    } catch (e: DateTimeParseException) {
        throw FetchRefusedException(FetchRule.BAD_TIME)
    }
}

/** Refuses an event whose fields do not fit its outcome. The first rule that fails is named. */
fun validateFetchEvent(event: FetchEvent) {
    refuseIf(event.sourceKey.isBlank(), FetchRule.BLANK_SOURCE_KEY)
    parseTime(event.finishedAt)
    refuseIf(event.recordCount < 0 || event.rejectedCount < 0, FetchRule.NEGATIVE_COUNT)
    val hasClass = event.failureClass != null
    val hasCounts = event.recordCount != 0 || event.rejectedCount != 0
    when (event.outcome) {
        RetrievalOutcome.SUCCESS -> {
            refuseIf(hasClass, FetchRule.SUCCESS_WITH_FAILURE_CLASS)
            refuseIf(event.recordCount == 0, FetchRule.SUCCESS_WITHOUT_RECORDS)
        }

        RetrievalOutcome.EMPTY_SUCCESS -> {
            refuseIf(hasClass, FetchRule.EMPTY_SUCCESS_WITH_FAILURE_CLASS)
            refuseIf(hasCounts, FetchRule.EMPTY_SUCCESS_WITH_COUNTS)
        }

        RetrievalOutcome.FAILED -> {
            refuseIf(event.failureClass.isNullOrBlank(), FetchRule.FAILED_WITHOUT_FAILURE_CLASS)
        }

        RetrievalOutcome.MISSING_MODEL -> {
            refuseIf(hasClass, FetchRule.MISSING_MODEL_WITH_FAILURE_CLASS)
            refuseIf(hasCounts, FetchRule.MISSING_MODEL_WITH_COUNTS)
        }
    }
}

/** Refuses an event for `recordOutcome`, which writes no records. */
fun validateOutcomeOnly(event: FetchEvent) {
    validateFetchEvent(event)
    refuseIf(event.recordCount != 0, FetchRule.RECORDS_REQUIRE_STORE_RETRIEVAL)
}

/** Refuses a record that arrives with an identifier: only this module assigns one. */
fun validateNewRecord(record: StoredRecord) {
    refuseIf(record.fetchEventId != null, FetchRule.CALLER_SET_FETCH_EVENT_ID)
}

/** Refuses a retrieval whose count and records disagree, before anything is written. */
fun validateRetrieval(event: FetchEvent, records: List<StoredRecord>) {
    validateFetchEvent(event)
    refuseIf(event.recordCount != records.size, FetchRule.RECORD_COUNT_MISMATCH)
    records.forEach { validateNewRecord(it) }
}

/**
 * Computes a source's status from its events, which must all be of that source and ordered oldest
 * first (`finishedAt`, then identifier).
 *
 * An EMPTY_SUCCESS is suspect when an earlier event of the source has a `recordCount` above 0. A
 * suspect one does not move the last success. Stale means that more than `staleAfterSeconds` have
 * passed since the last success; exactly the threshold is still fresh.
 */
fun computeSourceStatus(
    sourceKey: String,
    events: List<FetchEvent>,
    now: String,
    staleAfterSeconds: Long
): SourceStatus {
    val nowInstant = parseTime(now)
    refuseIf(staleAfterSeconds < 0, FetchRule.NEGATIVE_THRESHOLD)
    var lastAttempt: FetchEvent? = null
    var lastSuccessAt: String? = null
    var suspectSince: String? = null
    var missingAt: String? = null
    var hadRecords = false
    for (event in events) {
        when (event.outcome) {
            RetrievalOutcome.SUCCESS -> {
                lastSuccessAt = event.finishedAt
                suspectSince = null
            }

            RetrievalOutcome.EMPTY_SUCCESS ->
                if (hadRecords) {
                    suspectSince = suspectSince ?: event.finishedAt
                } else {
                    lastSuccessAt = event.finishedAt
                }

            RetrievalOutcome.FAILED -> Unit

            RetrievalOutcome.MISSING_MODEL -> missingAt = event.finishedAt
        }
        if (event.outcome != RetrievalOutcome.MISSING_MODEL) {
            lastAttempt = event
        }
        if (event.recordCount > 0) {
            hadRecords = true
        }
    }
    val attemptAt = lastAttempt?.finishedAt
    val modelMissingSince = missingAt?.takeIf { attemptAt == null || it >= attemptAt }
    val freshness = when {
        lastSuccessAt == null -> Freshness.NEVER_SUCCEEDED

        Duration.between(parseTime(lastSuccessAt), nowInstant) >
            Duration.ofSeconds(staleAfterSeconds) -> Freshness.STALE

        else -> Freshness.FRESH
    }
    return SourceStatus(
        sourceKey = sourceKey,
        lastAttempt = lastAttempt,
        lastSuccessAt = lastSuccessAt,
        suspectEmptySince = suspectSince,
        modelMissingSince = modelMissingSince,
        freshness = freshness
    )
}
