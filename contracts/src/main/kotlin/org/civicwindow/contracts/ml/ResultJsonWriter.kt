// DRAFT: not compiled.
package org.civicwindow.contracts.ml

import java.math.BigDecimal
import java.math.RoundingMode
import java.util.concurrent.atomic.AtomicInteger

/** The one message for a refused result. It holds no part of the id. */
const val REFUSED_RECORD_ID = "A result was not written: its record id is not valid."

/** Receives [REFUSED_RECORD_ID] once for each refused result. */
fun interface RefusalRecorder {
    fun record(message: String)
}

/**
 * Writes a result as the JSON of `contracts/ml_result_contract.md`: ids and model output only,
 * never a record's or an interest's text.
 *
 * - A property that is null is left out, because the contract allows no `null`.
 * - The contract sets no order for JSON members. The order here is that of its field tables, so
 *   that output can be compared as text. Labels and matches keep their list's order.
 * - A result with a record id that [isValidRecordId] refuses is not written. It is counted, and
 *   the recorder is told.
 * - A confidence, score or threshold that is not finite, or not already rounded to six decimals,
 *   is a programming error and throws [IllegalArgumentException]. Rounding it here could make it
 *   contradict the `uncertain` beside it.
 */
class ResultJsonWriter(private val recorder: RefusalRecorder = RefusalRecorder {}) {
    private val refused = AtomicInteger()

    /** How many results were refused, since this writer was made. */
    val refusedCount: Int
        get() = refused.get()

    /** The result as compact JSON, or null when its record id is not valid. */
    fun write(result: ClassifierResult): String? {
        if (refuses(listOf(result.record))) {
            return null
        }
        return objectOf(
            "contract_version" to string(CONTRACT_VERSION),
            "status" to string(result.status.wireName),
            "record" to record(result.record),
            "model" to result.model?.let { model(it) },
            "taxonomy_version" to result.taxonomyVersion?.let { string(it) },
            "labels" to result.labels?.let { labels -> arrayOf(labels.map { label(it) }) },
        )
    }

    /** The result as compact JSON, or null when any match's record id is not valid. */
    fun write(result: MatcherResult): String? {
        // One bad id refuses the whole result: leaving out its match would leave a gap in the
        // ranks.
        if (refuses(result.matches.orEmpty().map { it.record })) {
            return null
        }
        return objectOf(
            "contract_version" to string(CONTRACT_VERSION),
            "status" to string(result.status.wireName),
            "interest_id" to string(result.interestId),
            "model" to result.model?.let { model(it) },
            "matches" to result.matches?.let { matches -> arrayOf(matches.map { match(it) }) },
            "unranked_count" to result.unrankedCount?.toString(),
        )
    }

    /** True when an id of [records] is not valid. The refusal is then counted and recorded. */
    private fun refuses(records: List<RecordRef>): Boolean {
        if (records.all { isValidRecordId(it.id) }) {
            return false
        }
        refused.incrementAndGet()
        recorder.record(REFUSED_RECORD_ID)
        return true
    }

    private fun record(record: RecordRef): String = objectOf("id" to string(record.id))

    private fun model(model: ModelRef): String =
        objectOf(
            "name" to string(model.name),
            "sha256" to string(model.sha256),
            "companions_sha256" to string(model.companionsSha256),
        )

    private fun label(label: LabelResult): String =
        objectOf(
            "label_id" to string(label.labelId),
            "confidence" to number(label.confidence),
            "threshold" to number(label.threshold),
            "uncertain" to label.uncertain.toString(),
            "chunk_index" to label.chunkIndex?.toString(),
        )

    private fun match(match: MatchResult): String =
        objectOf(
            "record" to record(match.record),
            "score" to number(match.score),
            "rank" to match.rank.toString(),
            "threshold" to match.threshold?.let { number(it) },
            "uncertain" to match.uncertain?.toString(),
            "chunk_index" to match.chunkIndex?.toString(),
        )

    /** An object of the [members] whose JSON is not null, in the order given. */
    private fun objectOf(vararg members: Pair<String, String?>): String =
        members
            .filter { (_, json) -> json != null }
            .joinToString(",", "{", "}") { (name, json) -> "${string(name)}:$json" }

    private fun arrayOf(items: List<String>): String = items.joinToString(",", "[", "]")

    /** A JSON string. Only the quote, the backslash and U+0000 to U+001F are escaped. */
    private fun string(value: String): String =
        buildString {
            append('"')
            for (char in value) {
                when {
                    char == '"' || char == '\\' -> append('\\').append(char)
                    char < ' ' -> append("\\u").append(hex(char))
                    else -> append(char)
                }
            }
            append('"')
        }

    private fun hex(char: Char): String = char.code.toString(16).padStart(4, '0')

    /** A number without an exponent or trailing zeros. The messages never hold the value. */
    private fun number(value: Double): String {
        require(value.isFinite()) { "A number to write is finite." }
        val scaled = BigDecimal(value).setScale(WRITTEN_DECIMALS, RoundingMode.HALF_EVEN)
        require(scaled.toDouble() == value) { "A number to write is already rounded." }
        return scaled.stripTrailingZeros().toPlainString()
    }

    private companion object {
        const val WRITTEN_DECIMALS = 6
    }
}
