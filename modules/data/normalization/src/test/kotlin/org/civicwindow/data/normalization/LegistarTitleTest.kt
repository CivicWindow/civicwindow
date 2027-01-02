package org.civicwindow.data.normalization

import org.junit.Assert.assertEquals
import org.junit.Test

// The title rule for Legistar matters (L372). Every title is made up, and every unusual character
// is written as an escape.

private class TitleCase(
    val name: String?,
    val title: String?,
    val expected: String?,
    val why: String
)

private val CASES = listOf(
    TitleCase("Zoning", "Road repair", "Zoning", "the name comes first"),
    TitleCase("Zoning", null, "Zoning", "a name alone"),
    TitleCase(null, "Road repair", "Road repair", "a title alone"),
    TitleCase(null, null, null, "neither"),
    // White space and broken characters.
    TitleCase(null, "Road\u000Arepair", "Road repair", "no name, a line break"),
    TitleCase("\u0085", "Road repair", "Road repair", "a name of white space only"),
    TitleCase(" Zoning ", "Road repair", "Zoning", "spaces at the ends"),
    TitleCase("\u000A", " ", null, "both empty"),
    TitleCase("Budget \uD83C hearing", "Road repair", "Road repair", "half a pair in the name"),
    // A name that is only a file number.
    TitleCase("ZZ 000123", "Road repair", "Road repair", "letters and digits"),
    TitleCase("Zzzzzz. 00012", "Road repair", "Road repair", "six letters, a dot, five digits"),
    TitleCase("ZZ000123", "Road repair", "Road repair", "no space"),
    TitleCase("000123", "Road repair", "Road repair", "digits only"),
    TitleCase(".00012", "Road repair", "Road repair", "a dot without letters"),
    TitleCase("ZZ\u00A0000123", "Road repair", "Road repair", "a no-break space"),
    TitleCase("ZZ 000123", null, "ZZ 000123", "a number, no title"),
    TitleCase("ZZ 000123", " ", "ZZ 000123", "a number, an empty title"),
    TitleCase("ZZ 000123", "Road \uDF33 repair", "ZZ 000123", "a number, half a pair as title"),
    TitleCase("ZZ 000123", "ZZ 000124", "ZZ 000123", "a number, and one as title"),
    TitleCase("ZZ 000123", " Road\u000Arepair ", "Road repair", "a number, a title to clean"),
    TitleCase("ZZ 000123", "ZZ\u00A0000124", "ZZ 000123", "a number, and one to clean as title"),
    TitleCase(null, "ZZ 000123", "ZZ 000123", "no name, a number as title"),
    // A name that only looks like one.
    TitleCase("Budget 2027", "Road repair", "Budget 2027", "a year"),
    TitleCase("ZZ 0012", "Road repair", "ZZ 0012", "four digits"),
    TitleCase("ZZ 000123 Bridge", "Road repair", "ZZ 000123 Bridge", "a word after it"),
    TitleCase("ZZ-000123", "Road repair", "ZZ-000123", "a hyphen"),
    TitleCase("Zzzzzzz 00012", "Road repair", "Zzzzzzz 00012", "seven letters")
)

class LegistarTitleTest {
    @Test
    fun theNameIsTheTitleUnlessItIsMissingOrOnlyAFileNumber() {
        for (case in CASES) {
            assertEquals(case.why, case.expected, legistarTitle(case.name, case.title))
        }
    }
}
