// Enforcement: `testDebugUnitTest` compiles this file (ADR-0009), and ktlint checks it in
// `ktlintCheck`.
package org.civicwindow.discovery

import org.civicwindow.data.localstorage.RecordSearch
import org.civicwindow.data.localstorage.SearchResult

/**
 * Stands in for Data's search of the stored records, which needs a database. It searches nothing:
 * it gives the results it was built with, or throws the failure it was built with, and keeps what
 * it was asked.
 */
internal class StandInRecordSearch(
    private val results: List<SearchResult> = emptyList(),
    private val failure: Throwable? = null
) : RecordSearch {
    /** The text and the largest number of each call of [searchText], in order. */
    val asked = mutableListOf<Pair<String, Int>>()

    override suspend fun searchText(query: String, limit: Int): List<SearchResult> {
        asked.add(query to limit)
        failure?.let { throw it }
        return results
    }

    override suspend fun storeEmbedding(
        agendaItemId: Long,
        modelSha256: String,
        companionsSha256: String,
        vector: FloatArray
    ) {
        error("the stand-in stores no vector")
    }

    override suspend fun searchSimilar(
        modelSha256: String,
        companionsSha256: String,
        vector: FloatArray,
        limit: Int
    ): List<SearchResult> = error("the stand-in ranks nothing")
}
