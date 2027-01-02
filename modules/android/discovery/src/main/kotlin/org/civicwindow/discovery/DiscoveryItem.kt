// Enforcement: ktlint and Android Lint check this file in `check` and in the
// `android-static-analysis` job of CI (ADR-0006), which runs for `dev` and `main`; detekt is
// added later.
package org.civicwindow.discovery

/** What one list item can say about the topic of its record. */
sealed interface Topic {
    /**
     * The topics the classifier reports, in its order. An empty list says that the model reports
     * no topic.
     *
     * @property labels the classifier's labels.
     */
    data class Labels(val labels: List<TopicLabel>) : Topic

    /**
     * The classifier did not run for the record.
     *
     * @property status why it did not run.
     */
    data class Unavailable(val status: ModelStatus) : Topic

    /** There is no classifier result for the record. */
    data object NoResult : Topic
}

/**
 * Why a record is in the list: the interest it matched, and how the matcher ranked it.
 *
 * @property interestId the interest's id.
 * @property interestText what the user entered. It goes into no log line or error message.
 * @property score the matcher's score.
 * @property rank the record's place, 1 first.
 * @property uncertain whether the match is uncertain, or null if the matcher did not assess it.
 */
data class MatchReason(
    val interestId: String,
    val interestText: String,
    val score: Double,
    val rank: Int,
    val uncertain: Boolean?
) {
    /** Returns the reason without the interest's text. */
    override fun toString(): String =
        "MatchReason(interestId=$interestId, score=$score, rank=$rank, uncertain=$uncertain)"
}

/**
 * One item of the list behind screen 4.
 *
 * A value the record does not hold stays null; none is made up or taken from another one.
 *
 * @property recordId the record's id.
 * @property sourceState the outcome of the retrieval, or null if no retrieval is known.
 * @property municipality the municipality or state the record is from.
 * @property retrievedAt when the record was retrieved, as the record holds it.
 * @property jurisdictionKind the kind of jurisdiction.
 * @property bodyName the body that handles the item.
 * @property itemIdentifier the item's identifier at its source.
 * @property title the item's title.
 * @property meetingDate the day of the meeting, as the record holds it.
 * @property excerptText the record's whole text, which a screen takes its excerpt from.
 * @property topic what is known about the record's topic.
 * @property reason why the record is in the list.
 */
data class DiscoveryItem(
    val recordId: String,
    val sourceState: SourceState?,
    val municipality: String,
    val retrievedAt: String,
    val jurisdictionKind: String?,
    val bodyName: String?,
    val itemIdentifier: String?,
    val title: String?,
    val meetingDate: String?,
    val excerptText: String?,
    val topic: Topic,
    val reason: MatchReason
)
