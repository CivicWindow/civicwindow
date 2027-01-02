package org.civicwindow.data.normalization

// The one title-cleaning rule for every source (L373). It is AI's rule, relayed by the PM, agreed
// by Data. A change to it needs both teams' agreement, and it changes content hashes.

// The 29 listed code points, written out. All are in the Basic Multilingual Plane, so a check per
// UTF-16 unit is exact.
private val LISTED: Set<Char> = (
    ('\u0009'..'\u000D') + ('\u001C'..'\u0020') + listOf('\u0085', '\u00A0', '\u1680') +
        ('\u2000'..'\u200A') + listOf('\u2028', '\u2029', '\u202F', '\u205F', '\u3000')
    ).toSet()

/**
 * The first of [candidates] that isn't missing once cleaned, or null when every one is.
 *
 * AI's rule, relayed by the PM, agreed by Data; a change needs both teams' agreement. Cleaning
 * replaces each run of listed characters with one U+0020, then removes a U+0020 at the start and
 * at the end; nothing else changes. A candidate is missing when it is null, empty after cleaning,
 * or holds half of a character pair. Nothing is logged: a title can hold a person's name.
 */
fun cleanTitle(vararg candidates: String?): String? {
    for (candidate in candidates) {
        val cleaned = candidate?.let(::cleaned) ?: continue
        if (cleaned.isNotEmpty() && !holdsHalfPair(cleaned)) return cleaned
    }
    return null
}

/** A run of listed characters is written as one space, and only between two other characters. */
private fun cleaned(title: String): String {
    val out = StringBuilder(title.length)
    var gap = false
    for (c in title) {
        if (c in LISTED) {
            gap = true
        } else {
            if (gap && out.isNotEmpty()) out.append(' ')
            gap = false
            out.append(c)
        }
    }
    return out.toString()
}

/** True for a high surrogate with no low one after it, or a low one with no high one before it. */
private fun holdsHalfPair(text: String): Boolean = text.indices.any { i ->
    val c = text[i]
    (c.isHighSurrogate() && text.getOrNull(i + 1)?.isLowSurrogate() != true) ||
        (c.isLowSurrogate() && text.getOrNull(i - 1)?.isHighSurrogate() != true)
}
