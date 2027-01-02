package org.civicwindow.evidence

/**
 * What a screen shows of a record.
 *
 * @property excerpt the words shown as standing in the source text of the record.
 * @property link the link shown as the official one, or null when none is shown.
 */
data class ShownEvidence(val excerpt: String, val link: String?)

/**
 * What the record on the device holds.
 *
 * @property text the stored source text, or null when the record has none.
 * @property link the official page link the record holds (`official_page_link`), or null when it
 * has none. The `source_link` of a record is not one (`contracts/civic_record_contract.md`, "The
 * link rule"). Nothing here follows a link.
 */
data class StoredEvidence(val text: String?, val link: String?)

/** What can be wrong with shown evidence. Which mark a screen gives a fault is not decided here. */
enum class EvidenceFault {
    MISMATCHED_EXCERPT,
    BROKEN_LINK
}

/** What the comparison of shown evidence with the stored record gives. */
sealed interface EvidenceResult {
    /** True for [Match] only: evidence with any fault is not accepted. */
    val accepted: Boolean
        get() = this is Match

    /**
     * The excerpt stands in the stored text, and the shown link is the stored one, or there is no
     * link on either side.
     */
    data object Match : EvidenceResult

    /**
     * The evidence has at least one fault.
     *
     * @property faults every fault that was found, never empty.
     */
    data class Faults(val faults: Set<EvidenceFault>) : EvidenceResult {
        init {
            require(faults.isNotEmpty()) { "a result without a fault is a match" }
        }
    }
}

private const val HTTPS = "https://"

/**
 * Compares [shown] with [stored]. The excerpt has to stand in the stored text character for
 * character. A link that the record holds has to be shown as it is and be an HTTPS link; where
 * the record holds none, none may be shown. No network call is made.
 */
fun compareEvidence(shown: ShownEvidence, stored: StoredEvidence): EvidenceResult {
    val faults = buildSet {
        if (!standsIn(shown.excerpt, stored.text)) add(EvidenceFault.MISMATCHED_EXCERPT)
        if (!linkHolds(shown.link, stored.link)) add(EvidenceFault.BROKEN_LINK)
    }
    return if (faults.isEmpty()) EvidenceResult.Match else EvidenceResult.Faults(faults)
}

// No trimming, case folding or normalization. An empty or blank excerpt stands nowhere. One that
// begins with a low surrogate or ends with a high one cuts a character of two units in half.
private fun standsIn(excerpt: String, text: String?): Boolean {
    if (text == null || excerpt.all(::isSpace)) return false
    if (excerpt.first().isLowSurrogate() || excerpt.last().isHighSurrogate()) return false
    return excerpt in text
}

// No link on either side is no fault. Otherwise the shown link has to be the stored one, and an
// HTTPS link.
private fun linkHolds(shown: String?, stored: String?): Boolean =
    shown == stored && (shown == null || isHttpsLink(shown))

// The link pattern of the record contract, ^https://\S+$, written out: \S means less on the test
// machine than on a phone.
private fun isHttpsLink(link: String): Boolean =
    link.startsWith(HTTPS) && link.length > HTTPS.length && link.none(::isSpace)

private fun isSpace(c: Char): Boolean = c.isWhitespace() || Character.isSpaceChar(c)
