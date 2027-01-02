// Enforcement: ktlint and Android Lint check this file in `check` and in the
// `android-static-analysis` job of CI (ADR-0006), which runs for `dev` and `main`; detekt is
// added later.
package org.civicwindow.evidenceexport

/**
 * One civic record, with the fields of the civic record schema that a pack holds.
 *
 * Each value is written as given; no date is read. A field the record lacks stays null.
 *
 * @property municipality the jurisdiction the record is from.
 * @property sourceId the record's identifier at its source.
 * @property sourceLink the stored link, an address of the source's API.
 * @property retrievedAt when the record was retrieved.
 * @property officialPageLink the official page of the item.
 * @property contentHash the hash stored with the record.
 * @property jurisdictionKind the kind of jurisdiction.
 * @property bodyName the body that handles the item.
 * @property meetingDate the day of the meeting.
 * @property itemIdentifier the item's identifier, as the jurisdiction writes it.
 * @property title the item's title.
 */
data class PackRecord(
    val municipality: String,
    val sourceId: String,
    val sourceLink: String,
    val retrievedAt: String,
    val officialPageLink: String? = null,
    val contentHash: String? = null,
    val jurisdictionKind: String? = null,
    val bodyName: String? = null,
    val meetingDate: String? = null,
    val itemIdentifier: String? = null,
    val title: String? = null
)

/**
 * Why a model gave no result: the seven failure statuses of the ML result contract.
 *
 * @property wireName the status as the contract writes it.
 */
enum class FailureStatus(val wireName: String) {
    MODEL_MISSING("model_missing"),
    MODEL_INCOMPATIBLE("model_incompatible"),
    MODEL_HASH_MISMATCH("model_hash_mismatch"),
    MODEL_LOAD_FAILED("model_load_failed"),
    INPUT_INVALID("input_invalid"),
    INFERENCE_FAILED("inference_failed"),
    INDEX_FAILED("index_failed")
}

/**
 * The model that gave a result.
 *
 * @property name the model's name.
 * @property sha256 the hash of the model file.
 * @property companionsSha256 the hash of the files that go with the model.
 */
data class PackModel(val name: String, val sha256: String, val companionsSha256: String)

/**
 * One topic label of a classification.
 *
 * @property labelId the topic's id in the taxonomy.
 * @property confidence the classifier's score; it must be finite.
 * @property threshold the score below which the label is uncertain; it must be finite.
 * @property uncertain the classifier's mark, written as given.
 */
data class PackLabel(
    val labelId: String,
    val confidence: Double,
    val threshold: Double,
    val uncertain: Boolean
) {
    init {
        require(confidence.isFinite() && threshold.isFinite()) { "a label's number is not finite" }
    }
}

/** The classifier's part of a record's model output. */
sealed interface PackClassification {
    /**
     * The classifier ran.
     *
     * @property model the classifier.
     * @property taxonomyVersion the version of the topic list the labels come from.
     * @property labels the labels, in the order given; empty if the model reports no topic.
     */
    data class Done(
        val model: PackModel,
        val taxonomyVersion: String,
        val labels: List<PackLabel>
    ) : PackClassification

    /**
     * The classifier gave no result.
     *
     * @property status why.
     */
    data class Failed(val status: FailureStatus) : PackClassification
}

/** The matcher's part of a record's model output. */
sealed interface PackMatch {
    /**
     * The matcher ran. The pack does not say which interest matched.
     *
     * @property model the matcher.
     * @property score the matcher's score; it must be finite.
     * @property rank the record's place, 1 first.
     * @property threshold the score below which the match is uncertain; finite if present.
     * @property uncertain the matcher's mark, or null if it did not assess the match.
     */
    data class Done(
        val model: PackModel,
        val score: Double,
        val rank: Int,
        val threshold: Double? = null,
        val uncertain: Boolean? = null
    ) : PackMatch {
        init {
            require(score.isFinite() && threshold?.isFinite() != false) {
                "a match's number is not finite"
            }
        }
    }

    /**
     * The matcher gave no result.
     *
     * @property status why.
     */
    data class Failed(val status: FailureStatus) : PackMatch
}

/**
 * One record of a pack, with what goes beside it.
 *
 * @property record the record.
 * @property excerpt the excerpt from the source, written as given.
 * @property classification the classifier's result, or null if there is none.
 * @property match the matcher's result, or null if there is none.
 */
data class PackEntry(
    val record: PackRecord,
    val excerpt: String? = null,
    val classification: PackClassification? = null,
    val match: PackMatch? = null
)
