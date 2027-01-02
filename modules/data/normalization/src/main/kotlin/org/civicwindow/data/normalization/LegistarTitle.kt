package org.civicwindow.data.normalization

// The title of a Legistar matter (L372). The Data and AI/ML teams agreed on the rule. A change to
// it needs both teams' agreement, and it changes content hashes.

/** Up to six letters A to Z, perhaps a dot, perhaps a space, then five or more digits. */
private val FILE_NUMBER = Regex("[A-Za-z]{0,6}\\.? ?[0-9]{5,}")

/**
 * The title of a matter, from its MatterName and MatterTitle as the source sent them, or null
 * when both are missing. [cleanTitle] cleans each one first and says what is missing.
 *
 * It is the name. If the name is missing, it is the matter's title. If the name is only a file
 * number, it is the matter's title too, unless that is missing or itself only a file number. Then
 * the name stays. Nothing is logged: a title can hold a person's name.
 */
fun legistarTitle(matterName: String?, matterTitle: String?): String? {
    val name = cleanTitle(matterName) ?: return cleanTitle(matterTitle)
    val title = cleanTitle(matterTitle)
    val saysMore = title != null && !FILE_NUMBER.matches(title)
    return if (saysMore && FILE_NUMBER.matches(name)) title else name
}
