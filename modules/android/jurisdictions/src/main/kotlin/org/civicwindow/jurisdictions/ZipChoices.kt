package org.civicwindow.jurisdictions

/**
 * A place that the ZIP lookup gives for a ZIP code.
 *
 * @property key the key of the place.
 * @property partial whether the place covers only a part of the ZIP code.
 */
data class ZipCandidate(val key: String, val partial: Boolean)

/** What the ZIP lookup answers for a typed text. No answer holds the text. */
sealed interface ZipAnswer {
    /**
     * The lookup read the text as a ZIP code.
     *
     * @property candidates the places it gives, in the order to show them. Empty means none.
     */
    data class Matches(val candidates: List<ZipCandidate>) : ZipAnswer

    /** The text is not a ZIP code. */
    data object NotAZipCode : ZipAnswer

    /** The lookup cannot be used. */
    data object Unusable : ZipAnswer
}

/**
 * The match of a typed ZIP code, as this module takes it. In the app, `ZipLookupMatcher` connects
 * Data's lookup to it.
 */
fun interface ZipMatcher {
    /** Returns the lookup's answer for [typed]. */
    fun match(typed: String): ZipAnswer
}

/**
 * A supported place of a typed ZIP code.
 *
 * @property place the place.
 * @property partial whether it covers only a part of the ZIP code.
 */
data class ZipPlace(val place: Place, val partial: Boolean)

/** What a typed ZIP code gives. No result holds the typed text. */
sealed interface ZipChoices {
    /**
     * The supported places of the ZIP code.
     *
     * @property places the places in the lookup's order; [zipChoices] never gives an empty list.
     */
    data class Places(val places: List<ZipPlace>) : ZipChoices

    /** The lookup knows no supported place for the ZIP code. */
    data object NoSupportedPlace : ZipChoices

    /** The text is not a ZIP code. */
    data object NotAZipCode : ZipChoices

    /** The lookup cannot be used, or it names a place that is not on the list. */
    data object LookupUnusable : ZipChoices
}

/**
 * Returns what [typed] gives: the places of [places] that [matcher] names. One candidate that no
 * place has makes the whole result [ZipChoices.LookupUnusable]: the lookup and the list don't
 * agree, and dropping it in silence could wrongly say that there is no supported place.
 */
fun zipChoices(typed: String, places: List<Place>, matcher: ZipMatcher): ZipChoices =
    when (val answer = matcher.match(typed)) {
        ZipAnswer.NotAZipCode -> ZipChoices.NotAZipCode
        ZipAnswer.Unusable -> ZipChoices.LookupUnusable
        is ZipAnswer.Matches -> choicesOf(answer.candidates, places)
    }

private fun choicesOf(candidates: List<ZipCandidate>, places: List<Place>): ZipChoices {
    if (candidates.isEmpty()) return ZipChoices.NoSupportedPlace
    val placeByKey = places.associateBy { it.key }
    val found = candidates.map { candidate ->
        val place = placeByKey[candidate.key] ?: return ZipChoices.LookupUnusable
        ZipPlace(place, candidate.partial)
    }
    return ZipChoices.Places(found)
}
