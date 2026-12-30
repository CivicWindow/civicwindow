package org.civicwindow.data.normalization

import kotlin.coroutines.cancellation.CancellationException
import org.civicwindow.data.localstorage.FetchEvent
import org.civicwindow.data.localstorage.FetchRefusedException
import org.civicwindow.data.localstorage.LocalStorage
import org.civicwindow.data.localstorage.RetrievalLog
import org.civicwindow.data.localstorage.RetrievalOutcome
import org.civicwindow.data.localstorage.StoredRecord

// DRAFT (L330 Phase A). Written, never compiled. No network import.
//
// Converts a connector result into stored records and one retrieval outcome. planNormalization() is
// a pure function; Normalizer writes the plan through LocalStorage.storeRetrieval, the one joint
// write of L333. normalization_model.py states the same rules in Python. See
// NORMALIZATION_DESIGN.md.

const val ALL_REJECTED = "all_rejected"
const val STORAGE_ERROR = "storage_error"
const val WRONG_JURISDICTION = "wrong_jurisdiction"

private val TRANSPORT_CLASSES =
    setOf("timeout", "network_error", "incomplete_response", "response_too_large")
private val HTTP_CLASS = Regex("http_[0-9]{3}")

private class FieldRule(
    val name: String,
    val required: Boolean,
    val pattern: Regex,
    val value: (ConnectorRecord) -> String?
)

// The complement of Python's `\s`, spelled out; the same text as KOTLIN_CONSTANTS in
// normalization_model.py.
private const val ITEM_ID_CHAR =
    """[^\t-\r\x1C-\x20\x85\xA0\u1680\u2000-\u200A\u2028\u2029\u202F\u205F\u3000]"""

// The patterns are the L327 schema's, without the anchors: each is applied to the whole value.
private val FIELD_RULES = listOf(
    FieldRule("municipality", true, Regex("""\S.*""")) { it.municipality },
    FieldRule("source_id", true, Regex("""\S+""")) { it.sourceId },
    FieldRule("source_link", true, Regex("""https://\S+""")) { it.sourceLink },
    FieldRule(
        "retrieved_at",
        true,
        Regex("""[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z""")
    ) { it.retrievedAt },
    FieldRule("official_page_link", false, Regex("""https://\S+""")) { it.officialPageLink },
    FieldRule("content_hash", false, Regex("""[0-9a-f]{64}""")) { it.contentHash },
    FieldRule("jurisdiction_kind", false, Regex("""\S.*""")) { it.jurisdictionKind },
    FieldRule("body_name", false, Regex("""\S.*""")) { it.bodyName },
    FieldRule("meeting_date", false, Regex("""[0-9]{4}-[0-9]{2}-[0-9]{2}""")) { it.meetingDate },
    FieldRule(
        "item_identifier",
        false,
        // The outer repeat is possessive so that a value with many parts can't use up the stack.
        Regex("""$ITEM_ID_CHAR+( $ITEM_ID_CHAR+)*+""")
    ) { it.itemIdentifier },
    FieldRule("title", false, Regex("""\S.*""")) { it.title },
    FieldRule("text", false, Regex("""[\s\S]*\S[\s\S]*""")) { it.text }
)

/** One refused record: its position, its source ID when that is itself valid, and the reason. */
data class Rejection(val position: Int, val sourceId: String?, val reason: String)

/** What a connector result turns into, before anything is written. */
data class NormalizationPlan(
    val event: FetchEvent,
    val records: List<StoredRecord>,
    val rejections: List<Rejection>,
    val fieldsNotStored: Set<String>
)

sealed interface NormalizationResult {
    val plan: NormalizationPlan
    val eventId: Long

    /** The planned event and records were written. */
    data class Stored(override val plan: NormalizationPlan, override val eventId: Long) :
        NormalizationResult

    /**
     * The joint write failed and no record was kept. `eventId` is the separate FAILED event of
     * class storage_error; `error` is what the write threw.
     */
    data class StorageFailed(
        override val plan: NormalizationPlan,
        override val eventId: Long,
        val error: Exception
    ) : NormalizationResult
}

/** Whether the records of a retrieval that ended with this class are validated and kept. */
fun keepsRecords(failureClass: String): Boolean =
    failureClass in TRANSPORT_CLASSES || HTTP_CLASS.matches(failureClass)

private fun fieldProblem(record: ConnectorRecord): String? {
    for (rule in FIELD_RULES) {
        val value = rule.value(record)
        if (value == null) {
            if (rule.required) {
                return "missing_${rule.name}"
            }
        } else if (!rule.pattern.matches(value)) {
            return "bad_${rule.name}"
        }
    }
    return null
}

/** The reason a record is refused, or null when it is accepted. */
fun rejectionReason(record: ConnectorRecord, jurisdictionName: String): String? =
    fieldProblem(record)
        ?: if (record.municipality != jurisdictionName) WRONG_JURISDICTION else null

private fun validSourceId(record: ConnectorRecord): String? =
    record.sourceId?.takeIf { Regex("""\S+""").matches(it) }

private fun toStoredRecord(record: ConnectorRecord, kindFromResult: String?): StoredRecord {
    val municipality = requireNotNull(record.municipality)
    val sourceId = requireNotNull(record.sourceId)
    val sourceLink = requireNotNull(record.sourceLink)
    return StoredRecord(
        municipality = municipality,
        sourceId = sourceId,
        sourceLink = sourceLink,
        retrievedAt = requireNotNull(record.retrievedAt),
        contentHash = record.contentHash ?: contentHashOf(
            municipality,
            sourceId,
            sourceLink,
            record.itemIdentifier,
            record.title,
            record.text
        ),
        jurisdictionKind = record.jurisdictionKind
            ?: kindFromResult?.takeIf { Regex("""\S.*""").matches(it) },
        itemIdentifier = record.itemIdentifier,
        title = record.title,
        text = record.text
    )
}

private fun fieldsWithoutColumn(record: ConnectorRecord): List<String> = listOfNotNull(
    "official_page_link".takeIf { record.officialPageLink != null },
    "body_name".takeIf { record.bodyName != null },
    "meeting_date".takeIf { record.meetingDate != null }
)

/**
 * Applies the rules, in order:
 * 1. a failure class that does not keep records: nothing is validated or kept, FAILED;
 * 2. a transport class: the accepted records are kept, FAILED with the connector's class;
 * 3. no failure and no records: EMPTY_SUCCESS;
 * 4. no failure and every record refused: FAILED, all_rejected;
 * 5. otherwise SUCCESS with the accepted records.
 */
fun planNormalization(result: ConnectorResult): NormalizationPlan {
    val failure = result.failureClass
    fun event(outcome: RetrievalOutcome, failureClass: String?, accepted: Int, rejected: Int) =
        FetchEvent(
            sourceKey = result.sourceKey,
            finishedAt = result.finishedAt,
            outcome = outcome,
            failureClass = failureClass,
            recordCount = accepted,
            rejectedCount = rejected
        )
    if (failure != null && !keepsRecords(failure)) {
        val dropped = event(RetrievalOutcome.FAILED, failure, 0, 0)
        return NormalizationPlan(dropped, emptyList(), emptyList(), emptySet())
    }
    val accepted = mutableListOf<StoredRecord>()
    val rejections = mutableListOf<Rejection>()
    val notStored = mutableSetOf<String>()
    result.records.forEachIndexed { position, record ->
        val reason = rejectionReason(record, result.jurisdictionName)
        if (reason == null) {
            accepted.add(toStoredRecord(record, result.jurisdictionKind))
            notStored.addAll(fieldsWithoutColumn(record))
        } else {
            rejections.add(Rejection(position, validSourceId(record), reason))
        }
    }
    val (outcome, failureClass) = when {
        failure != null -> RetrievalOutcome.FAILED to failure
        result.records.isEmpty() -> RetrievalOutcome.EMPTY_SUCCESS to null
        accepted.isEmpty() -> RetrievalOutcome.FAILED to ALL_REJECTED
        else -> RetrievalOutcome.SUCCESS to null
    }
    return NormalizationPlan(
        event = event(outcome, failureClass, accepted.size, rejections.size),
        records = accepted,
        rejections = rejections,
        fieldsNotStored = notStored
    )
}

class Normalizer(private val storage: LocalStorage, private val log: RetrievalLog) {
    /**
     * Writes the plan in one transaction. A refused event or record (FetchRefusedException) reaches
     * the caller unchanged. Any other failure of the write records a separate FAILED event of class
     * storage_error; if that write fails too, the first error reaches the caller.
     */
    suspend fun normalize(result: ConnectorResult): NormalizationResult {
        val plan = planNormalization(result)
        return try {
            NormalizationResult.Stored(plan, storage.storeRetrieval(plan.event, plan.records))
        } catch (e: CancellationException) {
            throw e
        } catch (e: FetchRefusedException) {
            throw e
        } catch (e: Exception) {
            NormalizationResult.StorageFailed(plan, recordStorageError(plan, e), e)
        }
    }

    private suspend fun recordStorageError(plan: NormalizationPlan, cause: Exception): Long {
        val event = plan.event.copy(
            outcome = RetrievalOutcome.FAILED,
            failureClass = STORAGE_ERROR,
            recordCount = 0
        )
        return try {
            log.recordOutcome(event)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            cause.addSuppressed(e)
            throw cause
        }
    }
}
