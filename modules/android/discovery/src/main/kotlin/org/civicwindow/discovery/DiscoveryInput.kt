// Enforcement: ktlint and Android Lint check this file in `check` and in the
// `android-static-analysis` job of CI (ADR-0006), which runs for `dev` and `main`; detekt is
// added later.
package org.civicwindow.discovery

/**
 * The outcome of the retrieval a record came from.
 *
 * The names are the outcomes of the storage design's fetch event. The caller passes the state in;
 * this module imports no type of the storage module.
 */
enum class SourceState {
    SUCCESS,
    EMPTY_SUCCESS,
    FAILED,
    MISSING_MODEL
}

/** The status of a model result, as the ML result contract names it. */
enum class ModelStatus {
    OK,
    MODEL_MISSING,
    MODEL_INCOMPATIBLE,
    MODEL_HASH_MISMATCH,
    MODEL_LOAD_FAILED,
    INPUT_INVALID,
    INFERENCE_FAILED,
    INDEX_FAILED
}

/**
 * One stored civic record, as far as the list reads it.
 *
 * Every date stays the text the record holds: nothing here parses it.
 *
 * @property id the id that model results name the record by.
 * @property sourceState the outcome of the retrieval, or null if no retrieval is known.
 * @property municipality the municipality or state the record is from.
 * @property retrievedAt when the record was retrieved.
 * @property jurisdictionKind the kind of jurisdiction, if the record says it.
 * @property bodyName the body that handles the item, if the record says it.
 * @property itemIdentifier the item's identifier at its source, if the record says it.
 * @property title the item's title, if the record has one.
 * @property meetingDate the day of the meeting, if the record says it.
 * @property text the record's text, if it has one.
 */
data class DiscoveryRecord(
    val id: String,
    val sourceState: SourceState?,
    val municipality: String,
    val retrievedAt: String,
    val jurisdictionKind: String? = null,
    val bodyName: String? = null,
    val itemIdentifier: String? = null,
    val title: String? = null,
    val meetingDate: String? = null,
    val text: String? = null
)

/**
 * One topic the classifier reports for a record.
 *
 * @property labelId the topic's id in the taxonomy.
 * @property confidence the classifier's confidence.
 * @property uncertain whether the classifier marks the label uncertain; it is passed on as given.
 */
data class TopicLabel(val labelId: String, val confidence: Double, val uncertain: Boolean)

/**
 * The classifier's result for one record.
 *
 * @property recordId the record the result is for.
 * @property status whether the classifier ran, and if not, why.
 * @property labels the topics, highest confidence first; null when the classifier did not run.
 */
data class ClassifierOutput(
    val recordId: String,
    val status: ModelStatus,
    val labels: List<TopicLabel>?
)

/**
 * One record that the matcher ranked for an interest.
 *
 * @property recordId the ranked record.
 * @property score the matcher's score.
 * @property rank the record's place, 1 first.
 * @property uncertain whether the match is uncertain, or null if the matcher did not assess it.
 */
data class RankedMatch(
    val recordId: String,
    val score: Double,
    val rank: Int,
    val uncertain: Boolean?
)

/**
 * The matcher's result for one interest.
 *
 * @property interestId the interest the result is for.
 * @property status whether the matcher ran, and if not, why.
 * @property matches the matches in rank order; null when the matcher did not run.
 */
data class MatcherOutput(
    val interestId: String,
    val status: ModelStatus,
    val matches: List<RankedMatch>?
)

/**
 * One interest the user entered.
 *
 * @property id the interest's id, which holds no part of its text.
 * @property text what the user entered. It goes into no log line or error message.
 */
data class Interest(val id: String, val text: String) {
    /** Returns the interest's id, and leaves its text out. */
    override fun toString(): String = "Interest(id=$id)"
}
