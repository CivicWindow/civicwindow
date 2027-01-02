package org.civicwindow.data.localstorage

internal const val LOOKUP_UNAVAILABLE = "lookup_unavailable"
private const val MIN_SHARE = 0.01
private const val PARTIAL_BELOW = 0.99
private const val ZIP_LENGTH = 5
private val ZIP_CODE = Regex("[0-9]{5}")
private val ZIP_INPUT = Regex("[0-9]{5}(?:-[0-9]{4})?")

// Cities first, by share from high to low and then by name, and then the states, by name.
private val SHOWN_ORDER = compareBy<ZipMatch>(
    { it.kind },
    { if (it.kind == PlaceKind.CITY) -it.share else 0.0 },
    { it.name }
)

internal fun requireUsable(usable: Boolean) = require(usable) { LOOKUP_UNAVAILABLE }

/** The kind of a supported place. [text] is the word in the lookup file and in the store. */
enum class PlaceKind(val text: String) {
    CITY("city"),
    STATE("state")
}

/** A supported place, as the lookup file names it. */
data class ZipPlace(val key: String, val name: String, val kind: PlaceKind, val state: String) {
    init {
        requireUsable(key.isNotBlank() && name.isNotBlank() && state.isNotBlank())
    }
}

/** The part of a ZIP code's land area that lies in one place: above 0 and at most 1. */
data class ZipShare(val placeKey: String, val share: Double)

/**
 * A place that may cover the typed ZIP code. [partial] means that it covers only a part. To store
 * the user's choice, pass [name] unchanged and the text of [kind] to `storeJurisdiction`.
 */
data class ZipMatch(
    val key: String,
    val name: String,
    val kind: PlaceKind,
    val state: String,
    val share: Double,
    val partial: Boolean
)

/** What a typed text gives. Neither result holds any part of the text. */
sealed interface ZipResult {
    /** The matches in the order to show them. Empty means that no supported place is known. */
    data class Places(val matches: List<ZipMatch>) : ZipResult

    /** The text is not a ZIP code. */
    data object InputInvalid : ZipResult
}

/**
 * Matches a typed ZIP code to the supported places.
 *
 * The rule is written in `connectors/registry/zip_lookup_format.md`. Its Python twin is
 * `connectors/zip_lookup_match.py`, and the tests of both read the same cases.
 *
 * The match is approximate. The lookup file holds the sentence that says so, and its sources; a
 * match holds neither, so the screen shows them once from the file.
 *
 * This class opens no file, makes no network call and writes no log. [readZipLookup] reads the
 * lookup file and gives this class its values.
 *
 * Version 1. Used by: [readZipLookup]. A change of the rule raises the version and is agreed with
 * every user named here.
 *
 * @throws IllegalArgumentException with the text `lookup_unavailable` if the values are empty or
 * do not hold together. That never means that a place was dropped.
 */
class ZipLookup(places: List<ZipPlace>, zips: Map<String, List<ZipShare>>) {
    private val placeByKey = places.associateBy { it.key }
    private val sharesByZip = zips.mapValues { (_, shares) -> shares.toList() }

    init {
        requireUsable(placeByKey.isNotEmpty() && sharesByZip.isNotEmpty())
        requireUsable(placeByKey.size == places.size)
        requireUsable(places.distinctBy { it.name.lowercase() }.size == places.size)
        for ((zipCode, shares) in sharesByZip) {
            requireUsable(ZIP_CODE.matches(zipCode) && shares.isNotEmpty())
            requireUsable(shares.distinctBy { it.placeKey }.size == shares.size)
            requireUsable(
                shares.all { it.placeKey in placeByKey && it.share > 0.0 && it.share <= 1.0 }
            )
        }
    }

    /** Returns the places for [typed], five digits or a ZIP+4. It throws nothing. */
    fun match(typed: String): ZipResult {
        if (!ZIP_INPUT.matches(typed)) return ZipResult.InputInvalid
        val matches = sharesByZip[typed.take(ZIP_LENGTH)].orEmpty()
            .filter { it.share >= MIN_SHARE }
            .map { matchOf(placeByKey.getValue(it.placeKey), it.share) }
        return ZipResult.Places(matches.sortedWith(SHOWN_ORDER))
    }

    private fun matchOf(place: ZipPlace, share: Double) =
        ZipMatch(place.key, place.name, place.kind, place.state, share, share < PARTIAL_BELOW)
}
