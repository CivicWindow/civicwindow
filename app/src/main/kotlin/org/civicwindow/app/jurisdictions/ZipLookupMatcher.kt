package org.civicwindow.app.jurisdictions

import java.io.IOException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.civicwindow.data.localstorage.ZipLookup
import org.civicwindow.data.localstorage.ZipResult
import org.civicwindow.data.localstorage.readZipLookup
import org.civicwindow.jurisdictions.ZipAnswer
import org.civicwindow.jurisdictions.ZipCandidate
import org.civicwindow.jurisdictions.ZipMatcher
import org.civicwindow.jurisdictions.ZipTexts

/**
 * Fulfils the [ZipMatcher] of the jurisdictions module with Data's [ZipLookup]. It reads no file,
 * writes no log and catches nothing.
 *
 * @param lookup Data's lookup, already read.
 */
class ZipLookupMatcher(private val lookup: ZipLookup) : ZipMatcher {
    /** Gives Data's matches for [typed], in Data's order, or says that it is no ZIP code. */
    override fun match(typed: String): ZipAnswer = when (val result = lookup.match(typed)) {
        ZipResult.InputInvalid -> ZipAnswer.NotAZipCode

        is ZipResult.Places -> ZipAnswer.Matches(
            result.matches.map { ZipCandidate(it.key, it.partial) }
        )
    }
}

/**
 * What one load of the lookup file gives.
 *
 * @property matcher the match of a typed ZIP code.
 * @property texts the file's three texts, or null when the file could not be read or used.
 */
class LoadedZipLookup(val matcher: ZipMatcher, val texts: ZipTexts?)

/**
 * Loads the lookup file on [dispatcher] and gives the matcher and the texts. It is one load: every
 * later match reads nothing. Nothing is cached, and who keeps the returned value is issue #64's.
 *
 * When [read] throws an `IllegalArgumentException` or an `IOException`, there are no texts and the
 * matcher answers [ZipAnswer.Unusable] to every text, also to one that is no ZIP code. Any other
 * failure, a cancellation too, reaches the caller. Nothing is logged.
 *
 * @param dispatcher where [read] runs.
 * @param read gives the lookup and its texts; by default from the file packed with Data's module.
 */
suspend fun loadZipLookup(
    dispatcher: CoroutineDispatcher = Dispatchers.IO,
    read: () -> Pair<ZipLookup, ZipTexts> = ::readPackedZipLookup
): LoadedZipLookup = withContext(dispatcher) {
    try {
        val (lookup, texts) = read()
        LoadedZipLookup(ZipLookupMatcher(lookup), texts)
    } catch (_: IllegalArgumentException) {
        unusableLookup()
    } catch (_: IOException) {
        unusableLookup()
    }
}

private fun unusableLookup(): LoadedZipLookup =
    LoadedZipLookup(ZipMatcher { ZipAnswer.Unusable }, texts = null)

private fun readPackedZipLookup(): Pair<ZipLookup, ZipTexts> {
    val file = readZipLookup()
    return file.lookup to ZipTexts(file.limits, file.notice, file.credits)
}
