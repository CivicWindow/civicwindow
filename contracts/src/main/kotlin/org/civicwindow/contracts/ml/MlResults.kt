// DRAFT: the Kotlin form of the ML result contract (v0.1, not approved). Not compiled.
// It imports no civic-record type: a record's identifiers are opaque text.
package org.civicwindow.contracts.ml

/** The version every result carries. */
const val CONTRACT_VERSION = "v0.1"

/** The one comparison with a threshold. A value equal to it is not uncertain. */
fun isUncertain(value: Double, threshold: Double): Boolean = value < threshold

/** Why a result is or is not usable. [wireName] is the value in JSON. */
enum class ResultStatus(val wireName: String) {
    OK("ok"),
    MODEL_MISSING("model_missing"),
    MODEL_INCOMPATIBLE("model_incompatible"),
    MODEL_HASH_MISMATCH("model_hash_mismatch"),
    MODEL_LOAD_FAILED("model_load_failed"),
    INPUT_INVALID("input_invalid"),
    INFERENCE_FAILED("inference_failed"),

    /** Matcher results only. */
    INDEX_FAILED("index_failed"),
    ;

    /** False for the statuses where nothing was loaded, so a result names no model. */
    val mayNameModel: Boolean
        get() =
            this == OK ||
                this == INPUT_INVALID ||
                this == INFERENCE_FAILED ||
                this == INDEX_FAILED

    companion object {
        /**
         * The status whose [wireName] is [name], exactly as written. Any other name throws
         * [IllegalArgumentException]: an unknown status is refused, never read as a default
         * such as INFERENCE_FAILED.
         */
        fun fromWire(name: String): ResultStatus =
            values().firstOrNull { it.wireName == name }
                ?: throw IllegalArgumentException("Not a status of this contract.")
    }
}

/** The model that produced a result. */
data class ModelRef(val name: String, val sha256: String, val companionsSha256: String) {
    init {
        require(NAME.matches(name)) { "A model name has 1 to 128 of A-Z a-z 0-9 . _ -" }
    }

    /** The pair under which this model's vectors are stored; it checks both hashes. */
    val pair: ModelPair = ModelPair(sha256, companionsSha256)

    private companion object {
        val NAME = Regex("[A-Za-z0-9._-]{1,128}")
    }
}

/**
 * One version of a civic record, by its one opaque id. The storage layer issues the id. Nothing
 * here reads meaning into it; any other field of the record comes from the storage layer by id.
 *
 * - An id names one version of a record, with one fixed title and text. If either differs in
 *   any way, also because it was extracted again, it goes under a new id.
 * - A refresh that changes nothing keeps the id. The same text can come under a new id.
 * - An id is never used again for another record or another text, even after a delete.
 * - All of this holds within one database only. When the database is deleted or reset, ids can
 *   start again, so results saved outside it are cleared with it.
 */
@JvmInline
value class RecordRef(val id: String)

/**
 * L: the most code points a record id holds. It is the schema's `maxLength` for `record.id`,
 * with the same value and source: the schema's limit of 256
 * (`schemas/ml_result/matcher_result.schema.json`), or the storage layer's limit if it sets
 * one. Counted in code points, as the schema counts.
 */
const val RECORD_ID_MAX_CODE_POINTS = 256

/**
 * True when [id] may be a record id: 1 to [RECORD_ID_MAX_CODE_POINTS] code points and no
 * unpaired surrogate. [RecordRef] has no `init` check, so each module
 * calls this on input and refuses a false one as `input_invalid` before any run.
 * `codePoints()` gives an unpaired surrogate as its own value and a valid pair as one code
 * point above U+FFFF.
 */
fun isValidRecordId(id: String): Boolean =
    id.isNotEmpty() &&
        id.codePointCount(0, id.length) <= RECORD_ID_MAX_CODE_POINTS &&
        id.codePoints().noneMatch { it in 0xD800..0xDFFF }

/** The most code points an interest id, a label id or a taxonomy version holds (the schemas). */
const val RESULT_TEXT_MAX_CODE_POINTS = 2048

/** True when [id] may be an interest id: no whitespace anywhere, and within the limit. */
fun isValidInterestId(id: String): Boolean = isBounded(id) && id.none(::isSpace)

/** True when [id] may be a label id: as an interest id, and without a vertical bar. */
fun isValidLabelId(id: String): Boolean = isValidInterestId(id) && '|' !in id

/** True when [version] may be a taxonomy version: no whitespace first, and one line only. */
fun isValidTaxonomyVersion(version: String): Boolean =
    isBounded(version) && !isSpace(version[0]) && version.none { it in LINE_BREAKS }

/** 1 to [RESULT_TEXT_MAX_CODE_POINTS] code points and no unpaired surrogate. */
private fun isBounded(text: String): Boolean =
    text.isNotEmpty() &&
        text.codePointCount(0, text.length) <= RESULT_TEXT_MAX_CODE_POINTS &&
        text.codePoints().noneMatch { it in 0xD800..0xDFFF }

// What `\s` matches differs between regex engines. This also refuses U+0085, a space in Python,
// and U+FEFF, a space in JavaScript. isWhitespace() has neither.
private fun isSpace(char: Char): Boolean =
    char.isWhitespace() || char == '\u0085' || char == '\uFEFF'

private const val LINE_BREAKS = "\n\r\u0085\u2028\u2029"

/** One label of a classifier result. */
data class LabelResult(
    val labelId: String,
    val confidence: Double,
    val threshold: Double,
    val uncertain: Boolean,
    val chunkIndex: Int? = null,
) {
    init {
        require(confidence in 0.0..1.0) { "A confidence is from 0 to 1." }
        require(threshold in 0.0..1.0) { "A threshold is from 0 to 1." }
        require(uncertain == isUncertain(confidence, threshold)) { "uncertain is wrong." }
        require(chunkIndex == null || chunkIndex >= 0) { "A chunk index is 0 or more." }
    }
}

/** The classifier's result for one record. */
data class ClassifierResult(
    val status: ResultStatus,
    val record: RecordRef,
    val model: ModelRef? = null,
    val taxonomyVersion: String? = null,
    val labels: List<LabelResult>? = null,
) {
    init {
        require(status != ResultStatus.INDEX_FAILED) { "A classifier has no index." }
        require((status == ResultStatus.OK) == (labels != null)) { "Only ok has labels." }
        require(status != ResultStatus.OK || (model != null && taxonomyVersion != null)) {
            "An ok result names its model and taxonomy."
        }
        require(status.mayNameModel || model == null) { "Nothing was loaded: no model." }
    }
}

/** One ranked record. [threshold] and [uncertain] are both present or both absent. */
data class MatchResult(
    val record: RecordRef,
    val score: Double,
    val rank: Int,
    val threshold: Double? = null,
    val uncertain: Boolean? = null,
    val chunkIndex: Int? = null,
) {
    init {
        require(score in -1.0..1.0) { "A score is from -1 to 1." }
        require(rank >= 1) { "A rank starts at 1." }
        require((threshold == null) == (uncertain == null)) { "Give both or neither." }
        require(threshold == null || uncertain == isUncertain(score, threshold)) {
            "uncertain is wrong."
        }
        require(chunkIndex == null || chunkIndex >= 0) { "A chunk index is 0 or more." }
    }
}

/**
 * The matcher's result for one interest. It holds the interest's id, never its text.
 *
 * @property unrankedCount records asked for but not ranked for want of a vector from the
 *   loaded model. Null means none. Only an ok result has one
 *   (checked by `count_on_failure` in `schemas/ml_result/check_ml_result.py`).
 */
data class MatcherResult(
    val status: ResultStatus,
    val interestId: String,
    val model: ModelRef? = null,
    val matches: List<MatchResult>? = null,
    val unrankedCount: Int? = null,
) {
    init {
        require((status == ResultStatus.OK) == (matches != null)) { "Only ok has matches." }
        require(status != ResultStatus.OK || model != null) { "An ok result names its model." }
        require(status.mayNameModel || model == null) { "Nothing was loaded: no model." }
        require(unrankedCount == null || unrankedCount >= 0) { "A count is 0 or more." }
        require(unrankedCount == null || status == ResultStatus.OK) {
            "Only ok has an unranked count."
        }
    }
}
