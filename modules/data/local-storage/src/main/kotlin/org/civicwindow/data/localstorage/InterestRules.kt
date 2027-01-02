package org.civicwindow.data.localstorage

// The rules for an interest's kind and text (contracts/interest_profile_contract.md, section 2).
// They need no database and are checked before an interest is stored or changed.

private const val MAX_TEXT_LENGTH = 2048
private val KINDS = setOf("topic", "organization", "project", "address", "radius")

/** The name of each rule that refuses an interest. */
enum class InterestRule {
    UNKNOWN_KIND,
    TEXT_EMPTY,
    TEXT_TOO_LONG,
    TEXT_UNPAIRED_SURROGATE,
    TEXT_OTHER_WHITESPACE,
    TEXT_SPACE_AT_AN_END,
    TEXT_TWO_SPACES_TOGETHER
}

/** An interest was refused. Nothing was written. Holds no part of the kind or the text. */
class InterestRefusedException(val rule: InterestRule) : IllegalArgumentException(rule.name)

/** Refuses an interest that breaks a rule. The first rule that fails is named. */
fun validateInterest(interest: Interest) {
    val text = interest.text
    refuseIf(interest.kind !in KINDS, InterestRule.UNKNOWN_KIND)
    refuseIf(text.isEmpty(), InterestRule.TEXT_EMPTY)
    // Counted in Unicode code points, as the contract counts.
    refuseIf(text.codePointCount(0, text.length) > MAX_TEXT_LENGTH, InterestRule.TEXT_TOO_LONG)
    refuseIf(text.indices.any { isUnpaired(text, it) }, InterestRule.TEXT_UNPAIRED_SURROGATE)
    refuseIf(text.any { it != ' ' && isSpace(it) }, InterestRule.TEXT_OTHER_WHITESPACE)
    refuseIf(text.startsWith(' ') || text.endsWith(' '), InterestRule.TEXT_SPACE_AT_AN_END)
    refuseIf("  " in text, InterestRule.TEXT_TWO_SPACES_TOGETHER)
}

private fun refuseIf(condition: Boolean, rule: InterestRule) {
    if (condition) {
        throw InterestRefusedException(rule)
    }
}

/** Whether the character at [index] is half of a surrogate pair whose other half is missing. */
private fun isUnpaired(text: String, index: Int): Boolean = when {
    text[index].isHighSurrogate() -> text.getOrNull(index + 1)?.isLowSurrogate() != true
    text[index].isLowSurrogate() -> text.getOrNull(index - 1)?.isHighSurrogate() != true
    else -> false
}

private fun isSpace(c: Char) = c.isWhitespace() || Character.isSpaceChar(c)
