// Enforcement: `testDebugUnitTest` runs these tests (ADR-0009), and ktlint checks the file in
// `ktlintCheck`.
package org.civicwindow.evidenceexport

import kotlin.test.assertContains
import kotlin.test.assertFailsWith
import org.junit.Test

class PackInputTest {
    @Test
    fun `a date that does not exist is written as given in both formats`() {
        val day = "2026-02-31"
        val time = "2027-02-30T25:00:00Z"
        val record = SamplePack.bare.record.copy(meetingDate = day, retrievedAt = time)
        val entries = listOf(PackEntry(record))
        val json = evidencePackJson(entries)
        val lines = evidencePackMarkdown(entries).lines()

        assertContains(json, "\"meeting_date\": \"$day\"")
        assertContains(json, "\"retrieved_at\": \"$time\"")
        assertContains(lines, "- ${DraftWording.MEETING_DATE}: $day")
        assertContains(lines, "- ${DraftWording.RETRIEVED_AT}: $time")
    }

    @Test
    fun `a number that is not finite is refused`() {
        val model = SamplePack.matcher
        for (number in listOf(Double.NaN, Double.POSITIVE_INFINITY, Double.NEGATIVE_INFINITY)) {
            assertFailsWith<IllegalArgumentException> { PackLabel("housing", number, 0.5, false) }
            assertFailsWith<IllegalArgumentException> { PackLabel("housing", 0.5, number, false) }
            assertFailsWith<IllegalArgumentException> { PackMatch.Done(model, number, 1) }
            assertFailsWith<IllegalArgumentException> { PackMatch.Done(model, 0.5, 1, number) }
        }
    }
}
