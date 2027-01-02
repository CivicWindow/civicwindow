package org.civicwindow.interests

/** The kind of an interest; [wireName] is the contract's word for it. */
enum class InterestKind(val wireName: String) {
    TOPIC("topic"),
    ORGANIZATION("organization"),
    PROJECT("project"),
    ADDRESS("address"),
    RADIUS("radius")
}

/**
 * One stored interest of the user: the [id] the storage gave it, its [kind] and the [text] as the
 * user entered it (`contracts/interest_profile_contract.md`, section 2).
 */
data class Interest(val id: String, val kind: InterestKind, val text: String) {
    /** Leaves the text out, so that no log line or error message holds it (contract, section 4). */
    override fun toString(): String = "Interest(id=$id, kind=$kind)"
}

/** Why an interest is refused. No value holds any part of the text. */
enum class InterestRefusal {
    UNKNOWN_KIND,
    EMPTY_TEXT,
    TEXT_TOO_LONG,
    SPACE_AT_AN_END,
    TWO_SPACES,
    OTHER_WHITESPACE,
    UNPAIRED_SURROGATE
}

/** What a call that changes the interest list gives back. */
sealed interface InterestResult {
    /** The call was carried out; [id] is the id of the interest. */
    data class Done(val id: String) : InterestResult

    /** The kind or the text breaks a rule, so nothing changed. */
    data class Refused(val reason: InterestRefusal) : InterestResult

    /** No interest has the id, so nothing changed. */
    data object NotFound : InterestResult
}

// Section 2 of the contract: 1 to 2048 characters, counted as Unicode code points.
private const val MAX_CODE_POINTS = 2048

/**
 * Gives the first rule of section 2 of the interest profile contract that [kind] or [text]
 * breaks, in the order of [InterestRefusal], or null when they break none.
 */
fun interestRefusal(kind: String, text: String): InterestRefusal? = when {
    InterestKind.entries.none { it.wireName == kind } -> InterestRefusal.UNKNOWN_KIND
    text.isEmpty() -> InterestRefusal.EMPTY_TEXT
    text.codePointCount(0, text.length) > MAX_CODE_POINTS -> InterestRefusal.TEXT_TOO_LONG
    text.startsWith(' ') || text.endsWith(' ') -> InterestRefusal.SPACE_AT_AN_END
    "  " in text -> InterestRefusal.TWO_SPACES
    text.any { it != ' ' && isSpace(it) } -> InterestRefusal.OTHER_WHITESPACE
    hasUnpairedSurrogate(text) -> InterestRefusal.UNPAIRED_SURROGATE
    else -> null
}

// The same test of whitespace as the contract's own test, so a no-break space counts.
private fun isSpace(c: Char): Boolean = c.isWhitespace() || Character.isSpaceChar(c)

// A surrogate without its partner is read as a code point of its own, in the surrogates' range.
private fun hasUnpairedSurrogate(text: String): Boolean {
    var index = 0
    while (index < text.length) {
        val codePoint = text.codePointAt(index)
        if (codePoint in Char.MIN_SURROGATE.code..Char.MAX_SURROGATE.code) return true
        index += Character.charCount(codePoint)
    }
    return false
}
