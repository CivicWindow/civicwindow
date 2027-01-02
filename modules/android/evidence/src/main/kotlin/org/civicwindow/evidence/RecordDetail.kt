package org.civicwindow.evidence

/** The official link of a record, or that there is none. */
sealed interface OfficialLink {
    /**
     * The record's own official page link.
     *
     * @property link the link, as the record holds it. Nothing here follows it.
     */
    data class OfRecord(val link: String) : OfficialLink

    /** The record has no official link. The API address of a record is not one. */
    data object NoOfficialLink : OfficialLink
}

/**
 * The source's own words: values of the record only, and null where the record lacks one.
 *
 * @property municipality the municipality or state the record is from.
 * @property bodyName the body that handles the item.
 * @property title the item's title.
 * @property itemIdentifier the item's identifier at its source.
 * @property meetingDate the day of the meeting.
 * @property retrievedAt when the record was retrieved.
 * @property text the record's text.
 * @property officialLink the record's official link, or that there is none.
 */
data class SourceWords(
    val municipality: String,
    val bodyName: String?,
    val title: String?,
    val itemIdentifier: String?,
    val meetingDate: String?,
    val retrievedAt: String,
    val text: String?,
    val officialLink: OfficialLink
)

/** What the classifier says about a record. */
sealed interface RecordTopics {
    /** There is no classifier result for the record. */
    data object NoResult : RecordTopics

    /**
     * The classifier did not run.
     *
     * @property status why.
     */
    data class NotRun(val status: ModelStatus) : RecordTopics

    /** The classifier ran and reports no topic. */
    data object NoTopic : RecordTopics

    /**
     * The classifier ran and reports topics.
     *
     * @property labels the topics, each with its confidence and its mark, as the result holds them.
     */
    data class Reported(val labels: List<TopicLabel>) : RecordTopics
}

/** The matcher's mark on a ranked record, which is never recomputed. */
enum class MatchMark {
    UNCERTAIN,
    NOT_UNCERTAIN,
    NOT_ASSESSED
}

/** What the matcher says about the record for one interest. */
sealed interface InterestMatch {
    /** The interest the result is for. */
    val interestId: String

    /**
     * The matcher ranked the record for this interest.
     *
     * Whether this counts as a match follows from [mark]: being in the matcher's list is not
     * enough, and only [MatchMark.NOT_UNCERTAIN] counts.
     *
     * @property interestId the interest.
     * @property score the matcher's score.
     * @property rank the record's place, 1 first.
     * @property mark the matcher's mark.
     */
    data class Matched(
        override val interestId: String,
        val score: Double,
        val rank: Int,
        val mark: MatchMark
    ) : InterestMatch

    /**
     * The matcher did not run for this interest, which is not the same as no match.
     *
     * @property interestId the interest.
     * @property status why.
     */
    data class NotRun(override val interestId: String, val status: ModelStatus) : InterestMatch
}

/**
 * The model's inference about a record: values of the model results only.
 *
 * @property topics what the classifier says.
 * @property interests what the matcher says, one entry at most for each interest, in the order of
 * the matcher results.
 */
data class ModelInference(val topics: RecordTopics, val interests: List<InterestMatch>)

/**
 * What stands behind the record screen.
 *
 * @property source the source's own words.
 * @property inference the model's inference, kept apart from the source's words.
 * @property comparison the result of the comparison of shown evidence with the stored record.
 */
data class RecordDetail(
    val source: SourceWords,
    val inference: ModelInference,
    val comparison: EvidenceResult
)

/**
 * Puts together what the record screen holds. No value is changed, trimmed, sorted or computed.
 *
 * @param record the record.
 * @param classifier the classifier's result for this record, or null if there is none.
 * @param matchers one matcher result for each interest.
 * @param comparison the result of the comparison; the caller knows what it shows.
 * @return the source's words, the model's inference and the comparison.
 * @throws IllegalArgumentException if the classifier result is for another record, or a result
 * with status `ok` has no list.
 */
fun recordDetail(
    record: EvidenceRecord,
    classifier: ClassifierOutput?,
    matchers: List<MatcherOutput>,
    comparison: EvidenceResult
): RecordDetail = RecordDetail(
    source = sourceWords(record),
    inference = ModelInference(
        topics = topics(record.id, classifier),
        interests = matchers.mapNotNull { interestMatch(record.id, it) }
    ),
    comparison = comparison
)

private fun sourceWords(record: EvidenceRecord): SourceWords = SourceWords(
    municipality = record.municipality,
    bodyName = record.bodyName,
    title = record.title,
    itemIdentifier = record.itemIdentifier,
    meetingDate = record.meetingDate,
    retrievedAt = record.retrievedAt,
    text = record.text,
    officialLink = record.officialPageLink?.let(OfficialLink::OfRecord)
        ?: OfficialLink.NoOfficialLink
)

private fun topics(recordId: String, classifier: ClassifierOutput?): RecordTopics {
    if (classifier == null) {
        return RecordTopics.NoResult
    }
    require(classifier.recordId == recordId) { "the classifier result is for another record" }
    if (classifier.status != ModelStatus.OK) {
        return RecordTopics.NotRun(classifier.status)
    }
    val labels = requireNotNull(classifier.labels) { "a result with status ok has no list" }
    return if (labels.isEmpty()) RecordTopics.NoTopic else RecordTopics.Reported(labels)
}

// Null when the matcher ran and does not list the record.
private fun interestMatch(recordId: String, matcher: MatcherOutput): InterestMatch? {
    if (matcher.status != ModelStatus.OK) {
        return InterestMatch.NotRun(matcher.interestId, matcher.status)
    }
    val matches = requireNotNull(matcher.matches) { "a result with status ok has no list" }
    return matches.firstOrNull { it.recordId == recordId }?.let {
        InterestMatch.Matched(matcher.interestId, it.score, it.rank, mark(it.uncertain))
    }
}

private fun mark(uncertain: Boolean?): MatchMark = when (uncertain) {
    true -> MatchMark.UNCERTAIN
    false -> MatchMark.NOT_UNCERTAIN
    null -> MatchMark.NOT_ASSESSED
}
