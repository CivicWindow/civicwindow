package org.civicwindow.data.statelegislative

import org.civicwindow.data.normalization.ConnectorRecord

// No network import.
//
// Maps one bill to a civic record (L327 v0.2) as L330's ConnectorRecord. The rules are
// open_states_model.py's map_bill. Nothing is stripped or repaired.

const val API_HOST = "v3.openstates.org"
const val API_ROOT = "https://v3.openstates.org"

/** The record address ("/bills/ocd-bill/{uuid}"): built, never fetched, no key. */
const val RECORD_LINK_PREFIX = "https://v3.openstates.org/bills/"
const val KEY_HEADER = "X-API-KEY"
const val JURISDICTION_KIND = "state"

/** One bill's fields this connector reads, from the API or a bulk row. */
data class RawBill(val id: String?, val identifier: String?, val title: String?)

object OpenStatesMapper {
    // The L327 checker compiles the schema patterns with Python `re` on str
    // (checker :87-92), so these must match as Python does. [GK] until the first compile:
    // - Python's `\S` is the complement of its `\s`: the Unicode White_Space set plus U+001C to
    //   U+001F. ITEM_ID_CHAR spells that complement out in escapes, so no regex flag is needed.
    // - Python's `.` refuses only `\n`; Java's also refuses \r, U+0085, U+2028 and U+2029,
    //   so it is written `[^\n]`.
    // - `matches` needs the whole text, as the checker's final `\Z` does.
    private val noSpace = Regex("""^$ITEM_ID_CHAR+$""")
    internal val textLine = Regex("""^$ITEM_ID_CHAR[^\n]*$""")
    private val utcSecond = Regex("""^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$""")

    // The complement of Python's `\s`, spelled out: the same text as ITEM_ID_CHAR in
    // Normalizer.kt. This module keeps its own copy.
    private const val ITEM_ID_CHAR =
        """[^\t-\r\x1C-\x20\x85\xA0\u1680\u2000-\u200A\u2028\u2029\u202F\u205F\u3000]"""

    // An item identifier may hold single spaces between parts that have none.
    private val itemId = Regex("""^$ITEM_ID_CHAR+( $ITEM_ID_CHAR+)*+$""")

    /** OI-5: the `id` shape is taken from the record address; another shape stops the run. */
    private val billId = Regex("""^ocd-bill/$ITEM_ID_CHAR+$""")

    /**
     * `municipality` is the state's name; `openstates_url` is never read, so it never reaches
     * `official_page_link`. An absent or empty title is left out.
     */
    fun map(entry: OpenStatesEntry, bill: RawBill, retrievedAt: String): ConnectorRecord {
        val sourceId = bill.id ?: throw OpenStatesException(FailureClass.MISSING_FIELD)
        val identifier = bill.identifier ?: throw OpenStatesException(FailureClass.MISSING_FIELD)
        if (!noSpace.matches(sourceId) || !itemId.matches(identifier)) {
            throw OpenStatesException(FailureClass.IDENTIFIER_WHITESPACE)
        }
        if (!billId.matches(sourceId)) throw OpenStatesException(FailureClass.UNEXPECTED_SHAPE)
        if (!utcSecond.matches(retrievedAt)) throw OpenStatesException(FailureClass.BAD_ENTRY)
        val title = bill.title?.takeIf { it.isNotEmpty() }
        if (title != null && !textLine.matches(title)) {
            throw OpenStatesException(FailureClass.TITLE_SHAPE)
        }
        return ConnectorRecord(
            municipality = entry.stateName,
            sourceId = sourceId,
            sourceLink = RECORD_LINK_PREFIX + sourceId,
            retrievedAt = retrievedAt,
            jurisdictionKind = JURISDICTION_KIND,
            itemIdentifier = identifier,
            title = title
        )
    }
}
