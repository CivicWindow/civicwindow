// Enforcement: ktlint and Android Lint check this file in `check` and in the
// `android-static-analysis` job of CI (ADR-0006), which runs for `dev` and `main`; detekt is
// added later.
package org.civicwindow.discovery

import org.civicwindow.data.localstorage.Freshness
import org.civicwindow.data.localstorage.RetrievalOutcome
import org.civicwindow.data.localstorage.SourceStatus

/** The five states that screen 6 tells. Their order is the order of a result and no priority. */
enum class ScreenState {
    FAILED_FETCH,
    EMPTY_RESULT,
    STALE_DATA,
    MISSING_MODEL,
    UNCERTAIN_MATCH
}

/** Whether a source was asked, and whether it ever succeeded. */
enum class SourceHistory {
    NEVER_ASKED,
    NEVER_SUCCEEDED,
    SUCCEEDED
}

/**
 * The states of one source.
 *
 * @property sourceKey the source.
 * @property states every state that holds, in the order of [ScreenState]; no priority.
 * @property suspectEmpty whether [states] has an empty result that is suspect: the source
 * returned records before.
 * @property history whether the source was asked, and whether it ever succeeded.
 * @property lastSuccessAt when the source last succeeded, or null if it never did.
 */
data class SourceStates(
    val sourceKey: String,
    val states: List<ScreenState>,
    val suspectEmpty: Boolean,
    val history: SourceHistory,
    val lastSuccessAt: String?
)

/**
 * One record with a state of its own.
 *
 * @property recordId the record.
 * @property state the state.
 */
data class RecordState(val recordId: String, val state: ScreenState)

/**
 * Tells the states of a source from Data's status of it.
 *
 * Every state that holds is given, in the order of [ScreenState]; the order is no priority.
 * [ScreenState.UNCERTAIN_MATCH] is never among them: it belongs to a record.
 *
 * A source that was never asked is not in Data's list of statuses: the caller passes the status
 * that `sourceStatus` gives for its key.
 *
 * @param status the source's status; how old a success may be is already decided in it.
 * @return the source's states, its history and its last success.
 */
fun sourceStates(status: SourceStatus): SourceStates {
    val outcome = status.lastAttempt?.outcome
    val states = listOfNotNull(
        ScreenState.FAILED_FETCH.takeIf { outcome == RetrievalOutcome.FAILED },
        ScreenState.EMPTY_RESULT.takeIf { outcome == RetrievalOutcome.EMPTY_SUCCESS },
        ScreenState.STALE_DATA.takeIf { status.freshness == Freshness.STALE },
        ScreenState.MISSING_MODEL.takeIf { status.modelMissingSince != null }
    )
    val history = when {
        status.lastAttempt == null -> SourceHistory.NEVER_ASKED
        status.lastSuccessAt == null -> SourceHistory.NEVER_SUCCEEDED
        else -> SourceHistory.SUCCEEDED
    }
    return SourceStates(
        sourceKey = status.sourceKey,
        states = states,
        suspectEmpty = ScreenState.EMPTY_RESULT in states && status.suspectEmptySince != null,
        history = history,
        lastSuccessAt = status.lastSuccessAt
    )
}

/**
 * Tells which records have an uncertain match.
 *
 * Only the matcher's own mark counts: a match it did not assess is not uncertain, and nothing is
 * computed from the score.
 *
 * @param matcher the matcher's result for one interest.
 * @return one state for each match marked uncertain, in the order of the matches; empty if the
 * matcher gave no result.
 */
fun recordStates(matcher: MatcherOutput): List<RecordState> {
    if (matcher.status != ModelStatus.OK) {
        return emptyList()
    }
    return matcher.matches.orEmpty()
        .filter { it.uncertain == true }
        .map { RecordState(it.recordId, ScreenState.UNCERTAIN_MATCH) }
}
