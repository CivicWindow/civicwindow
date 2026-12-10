package org.civicwindow.data.statelegislative

import org.civicwindow.data.normalization.ConnectorRecord

// DRAFT (L331 Phase A). Written, never compiled (WAITS BLD-1, T-018r2 AC 6). No network import.
//
// Maps one bill to a civic record (L327 v0.1) as L330's ConnectorRecord. The rules are
// open_states_model.py's map_bill. Nothing is stripped or repaired.

const val API_HOST = "v3.openstates.org"
const val API_ROOT = "https://v3.openstates.org"

/** The record address (T-003r9:90 "/bills/ocd-bill/{uuid}"): built, never fetched, no key. */
const val RECORD_LINK_PREFIX = "https://v3.openstates.org/bills/"
const val KEY_HEADER = "X-API-KEY"
const val JURISDICTION_KIND = "state"

/** One bill's fields this connector reads, from the API or a bulk row. */
data class RawBill(val id: String?, val identifier: String?, val title: String?)

object OpenStatesMapper {
    // FIX1 F-1 (A-131): the L327 checker compiles the schema patterns with Python `re` on str
    // (checker :87-92), so these must match as Python does. [GK] until the first compile:
    // - `(?U)` makes Java's `\s` the Unicode White_Space set. Python's `\s` is that set plus
    //   U+001C to U+001F, so "not a space" is written `[^\s\x1C-\x1F]` (Python's `\S`).
    // - Python's `.` refuses only `\n`; Java's also refuses \r, U+0085, U+2028 and U+2029,
    //   so it is written `[^\n]`.
    // - `matches` needs the whole text, as the checker's final `\Z` does.
    private val noSpace = Regex("""(?U)^[^\s\x1C-\x1F]+$""")
    internal val textLine = Regex("""(?U)^[^\s\x1C-\x1F][^\n]*$""")
    private val utcSecond = Regex("""^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$""")

    /** OI-5: the `id` shape is taken from the record address; another shape stops the run. */
    private val billId = Regex("""(?U)^ocd-bill/[^\s\x1C-\x1F]+$""")

    /**
     * `municipality` is the state's name; `openstates_url` is never read, so it never reaches
     * `official_page_link` (T-018r1:31). An absent or empty title is left out.
     */
    fun map(entry: OpenStatesEntry, bill: RawBill, retrievedAt: String): ConnectorRecord {
        val sourceId = bill.id ?: throw OpenStatesException(FailureClass.MISSING_FIELD)
        val identifier = bill.identifier ?: throw OpenStatesException(FailureClass.MISSING_FIELD)
        if (!noSpace.matches(sourceId) || !noSpace.matches(identifier)) {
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
            title = title,
        )
    }
}
