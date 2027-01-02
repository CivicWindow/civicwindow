package org.civicwindow.evidence

/**
 * One stored civic record, as far as the record screen reads it.
 *
 * It has no field for `source_link`, so no result can give that address as the official one
 * (`contracts/civic_record_contract.md`, "The link rule"). Every value stays as the record holds
 * it.
 *
 * @property id the id that model results name the record by.
 * @property municipality the municipality or state the record is from.
 * @property retrievedAt when the record was retrieved.
 * @property officialPageLink the official page link the record holds, if it has one.
 * @property bodyName the body that handles the item, if the record says it.
 * @property title the item's title, if the record has one.
 * @property itemIdentifier the item's identifier at its source, if the record says it.
 * @property meetingDate the day of the meeting, if the record says it.
 * @property text the record's text, if it has one.
 */
data class EvidenceRecord(
    val id: String,
    val municipality: String,
    val retrievedAt: String,
    val officialPageLink: String? = null,
    val bodyName: String? = null,
    val title: String? = null,
    val itemIdentifier: String? = null,
    val meetingDate: String? = null,
    val text: String? = null
)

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
