// Enforcement: ktlint and Android Lint check this file in `check` and in the
// `android-static-analysis` job of CI (ADR-0006), which runs for `dev` and `main`; detekt is
// added later.
package org.civicwindow.discovery

import java.time.Duration
import java.time.Instant
import java.time.format.DateTimeParseException
import kotlin.coroutines.cancellation.CancellationException
import org.civicwindow.data.localstorage.RecordSearch
import org.civicwindow.data.localstorage.RefreshState
import org.civicwindow.data.localstorage.SearchResult
import org.civicwindow.data.localstorage.SearchText
import org.civicwindow.data.localstorage.StoredRecord

/** What a search of the stored records for a typed text gave. */
sealed interface SearchOutcome {
    /** The text has no word, so the storage was not asked. */
    data object NoWord : SearchOutcome

    /** No stored record holds every word of the text. */
    data object NoMatch : SearchOutcome

    /**
     * Records hold every word of the text.
     *
     * @property matches the matches, in the order of the storage.
     */
    data class Matches(val matches: List<SearchMatch>) : SearchOutcome

    /** The storage failed, which is not "no match". Nothing of its error is kept. */
    data object StorageFailed : SearchOutcome
}

/**
 * One record that holds the words.
 *
 * @property record the record, as Data's search gave it.
 * @property storageNumber the number the storage gives with the record. Nothing is read from it;
 * with #495 the storage gives `recordId` instead.
 * @property source what is known about the source of the record.
 */
data class SearchMatch(val record: StoredRecord, val storageNumber: String, val source: MatchSource)

/** What is known about the source of a match. */
sealed interface MatchSource {
    /** It is not known which source the record came from. */
    data object Unknown : MatchSource

    /**
     * The source never succeeded.
     *
     * @property sourceKey the source.
     * @property suspectEmptySince since when the source has answered with nothing after giving
     * records, or null; the value is Data's.
     */
    data class NeverSucceeded(val sourceKey: String, val suspectEmptySince: String?) : MatchSource

    /**
     * The source succeeded before.
     *
     * @property sourceKey the source.
     * @property lastSuccessAt when it last succeeded, as the storage holds it.
     * @property age how old its data is at the moment of the search.
     * @property suspectEmptySince since when the source has answered with nothing after giving
     * records, or null; the value is Data's.
     */
    data class Succeeded(
        val sourceKey: String,
        val lastSuccessAt: String,
        val age: DataAge,
        val suspectEmptySince: String?
    ) : MatchSource
}

/** The age of a source's data at the moment of a search. */
sealed interface DataAge {
    /**
     * The age is known.
     *
     * @property age the time from the last success to the moment of the search.
     * @property aboveLimit whether [age] is above the caller's limit; exactly the limit is not.
     */
    data class Known(val age: Duration, val aboveLimit: Boolean) : DataAge

    /** The last success is later than the moment of the search, so no age is claimed. */
    data object LaterThanNow : DataAge

    /** The time of the last success cannot be read, so no age is claimed. */
    data object UnreadableTime : DataAge
}

/**
 * Searches the stored records for a typed text, and tells for each match what is known about its
 * source. Nothing is logged, and nothing that this function adds to a result or a message holds
 * the typed text.
 *
 * The caller takes [now] once for a search, so that two matches of a source can't differ in age.
 *
 * @param search Data's search of the stored records.
 * @param text the text as typed.
 * @param maxResults the largest number of matches, above 0.
 * @param staleAfterSeconds the limit of the age, not below 0.
 * @param now the moment of the search.
 * @return the matches in the order of the storage, or the name of why there are none.
 * @throws IllegalArgumentException for a number of matches below 1 or a limit below 0.
 */
suspend fun searchStoredRecords(
    search: RecordSearch,
    text: String,
    maxResults: Int,
    staleAfterSeconds: Long,
    now: Instant
): SearchOutcome {
    require(maxResults > 0) { "the largest number of results must be above 0" }
    require(staleAfterSeconds >= 0) { "the limit of the age must not be below 0" }
    if (SearchText.matchExpression(text) == null) return SearchOutcome.NoWord
    val results = try {
        search.searchText(text, maxResults)
    } catch (e: CancellationException) {
        throw e
    } catch (e: Exception) {
        return SearchOutcome.StorageFailed
    }
    if (results.isEmpty()) return SearchOutcome.NoMatch
    val limit = Duration.ofSeconds(staleAfterSeconds)
    return SearchOutcome.Matches(results.map { matchOf(it, limit, now) })
}

private fun matchOf(result: SearchResult, limit: Duration, now: Instant): SearchMatch =
    SearchMatch(
        record = result.record,
        storageNumber = result.agendaItemId.toString(),
        source = sourceOf(result.refresh, limit, now)
    )

private fun sourceOf(refresh: RefreshState, limit: Duration, now: Instant): MatchSource =
    when (refresh) {
        RefreshState.SourceUnknown -> MatchSource.Unknown

        is RefreshState.Source -> {
            val lastSuccessAt = refresh.lastSuccessAt
            if (lastSuccessAt == null) {
                MatchSource.NeverSucceeded(refresh.sourceKey, refresh.suspectEmptySince)
            } else {
                MatchSource.Succeeded(
                    sourceKey = refresh.sourceKey,
                    lastSuccessAt = lastSuccessAt,
                    age = ageOf(lastSuccessAt, limit, now),
                    suspectEmptySince = refresh.suspectEmptySince
                )
            }
        }
    }

private fun ageOf(time: String, limit: Duration, now: Instant): DataAge {
    val succeededAt = try {
        Instant.parse(time)
    } catch (e: DateTimeParseException) {
        return DataAge.UnreadableTime
    }
    if (succeededAt.isAfter(now)) return DataAge.LaterThanNow
    val age = Duration.between(succeededAt, now)
    return DataAge.Known(age, age > limit)
}
