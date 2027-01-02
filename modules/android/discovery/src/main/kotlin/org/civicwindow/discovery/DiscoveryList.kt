// Enforcement: ktlint and Android Lint check this file in `check` and in the
// `android-static-analysis` job of CI (ADR-0006), which runs for `dev` and `main`; detekt is
// added later.
package org.civicwindow.discovery

/** The list behind screen 4, or why there is none. */
sealed interface DiscoveryList {
    /**
     * The items, in the matcher's rank order.
     *
     * @property items one item for each match of a record that was given.
     */
    data class Items(val items: List<DiscoveryItem>) : DiscoveryList

    /**
     * The matcher did not run, so nothing is ranked.
     *
     * @property status why it did not run.
     */
    data class NotRanked(val status: ModelStatus) : DiscoveryList
}

/**
 * Builds the list behind screen 4 from stored records and model results.
 *
 * A match of a record that is not in [records] gives no item, and a record that no match names
 * is not listed.
 *
 * @param records the stored records.
 * @param classifier the classifier's results, at most one for a record.
 * @param matcher the matcher's result for [interest].
 * @param interest the interest the list is for.
 * @return the items, or [DiscoveryList.NotRanked] if the matcher's status is not OK.
 * @throws IllegalArgumentException if the matcher's result is for another interest, or a result
 * with the status OK lacks its list.
 */
fun discoveryList(
    records: List<DiscoveryRecord>,
    classifier: List<ClassifierOutput>,
    matcher: MatcherOutput,
    interest: Interest
): DiscoveryList {
    require(matcher.interestId == interest.id) { "the matcher result is for another interest" }
    if (matcher.status != ModelStatus.OK) {
        return DiscoveryList.NotRanked(matcher.status)
    }
    val matches = requireNotNull(matcher.matches) { "an OK matcher result has no matches" }
    val recordsById = records.associateBy { it.id }
    val resultsById = classifier.associateBy { it.recordId }
    val items =
        matches.mapNotNull { match ->
            recordsById[match.recordId]?.let { record ->
                item(record, topic(resultsById[record.id]), reason(match, interest))
            }
        }
    return DiscoveryList.Items(items)
}

private fun topic(result: ClassifierOutput?): Topic {
    if (result == null) {
        return Topic.NoResult
    }
    if (result.status != ModelStatus.OK) {
        return Topic.Unavailable(result.status)
    }
    return Topic.Labels(requireNotNull(result.labels) { "an OK classifier result has no labels" })
}

private fun reason(match: RankedMatch, interest: Interest): MatchReason {
    return MatchReason(
        interestId = interest.id,
        interestText = interest.text,
        score = match.score,
        rank = match.rank,
        uncertain = match.uncertain
    )
}

private fun item(record: DiscoveryRecord, topic: Topic, reason: MatchReason): DiscoveryItem {
    return DiscoveryItem(
        recordId = record.id,
        sourceState = record.sourceState,
        municipality = record.municipality,
        retrievedAt = record.retrievedAt,
        jurisdictionKind = record.jurisdictionKind,
        bodyName = record.bodyName,
        itemIdentifier = record.itemIdentifier,
        title = record.title,
        meetingDate = record.meetingDate,
        excerptText = record.text,
        topic = topic,
        reason = reason
    )
}
