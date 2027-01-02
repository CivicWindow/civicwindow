// Enforcement: `testDebugUnitTest` runs these tests (ADR-0009), and ktlint checks the file in
// `ktlintCheck`.
package org.civicwindow.evidenceexport

import kotlin.test.assertContains
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import org.junit.Test

private const val RECORD = "## ${DraftWording.RECORD_HEADING}"
private const val TOPICS = "- ${DraftWording.TOPIC_LABELS}:"
private const val MATCH = "- ${DraftWording.MATCH}:"
private const val RANK = DraftWording.RANK
private const val SCORE = DraftWording.SCORE
private const val THRESHOLD = DraftWording.THRESHOLD

class EvidencePackMarkdownTest {
    @Test
    fun `each field stands under its label, and an absent field has none`() {
        val page = evidencePackMarkdown(SamplePack.entries)
        val full = record(page, 1)
        val bare = record(page, 2)

        assertContains(page.lines(), "# ${DraftWording.PAGE_HEADING}")
        assertContains(full, "- ${DraftWording.TITLE}: Sample item 1")
        assertContains(full, "- ${DraftWording.JURISDICTION}: Sample City 1")
        assertContains(full, "- ${DraftWording.JURISDICTION_KIND}: city")
        assertContains(full, "- ${DraftWording.BODY}: Sample Planning Board")
        assertContains(full, "- ${DraftWording.MEETING_DATE}: 2027-01-05")
        assertContains(full, "- ${DraftWording.ITEM_IDENTIFIER}: 7.01")
        assertContains(full, "- ${DraftWording.SOURCE_IDENTIFIER}: EX-0001")
        val link = "<https://example.invalid/records/1>"
        assertContains(full, "- ${DraftWording.SOURCE_LINK}: $link")
        val officialPage = "<https://example.invalid/pages/1>"
        assertContains(full, "- ${DraftWording.OFFICIAL_PAGE}: $officialPage")
        assertContains(full, "- ${DraftWording.RETRIEVED_AT}: 2027-01-01T00:00:01Z")
        assertContains(full, "- ${DraftWording.CONTENT_HASH}: sample-content-hash-1")
        assertContains(record(page, 3), "- ${DraftWording.TITLE}: Sample item 3")
        assertContains(bare, "- ${DraftWording.JURISDICTION}: Sample City 2")
        val absent =
            listOf(
                DraftWording.TITLE,
                DraftWording.JURISDICTION_KIND,
                DraftWording.BODY,
                DraftWording.MEETING_DATE,
                DraftWording.ITEM_IDENTIFIER,
                DraftWording.OFFICIAL_PAGE,
                DraftWording.CONTENT_HASH
            )
        for (label in absent) {
            assertFalse(bare.any { it.startsWith("- $label:") }, label)
        }
        assertFalse(bare.contains("### ${DraftWording.EXCERPT_HEADING}"))
    }

    @Test
    fun `model output stands under its heading, each model with its own result`() {
        val page = evidencePackMarkdown(SamplePack.entries)
        val heading = "### ${DraftWording.MODEL_OUTPUT_HEADING}"

        val output = record(page, 1).dropWhile { it != heading }.filter { it.isNotEmpty() }

        val expected =
            listOf(
                heading,
                "$TOPICS housing ($SCORE 0.91, $THRESHOLD 0.5); " +
                    "utilities ($SCORE 0.12, $THRESHOLD 0.5, ${DraftWording.UNCERTAIN})",
                "  - ${DraftWording.MODEL}: example-classifier",
                "  - ${DraftWording.TAXONOMY_VERSION}: v1",
                "$MATCH ${DraftWording.RANK} 1, $SCORE 0.97, $THRESHOLD 0.5",
                "  - ${DraftWording.MODEL}: example-matcher"
            )
        assertEquals(expected, output)
        assertContains(
            record(page, 3),
            "$MATCH ${DraftWording.RANK} 2, $SCORE 0.43, ${DraftWording.NOT_ASSESSED}"
        )
    }

    @Test
    fun `a mark follows what the model said, not the numbers`() {
        val given =
            listOf(PackLabel("housing", 0.91, 0.5, true), PackLabel("zoning", 0.2, 0.3, false))
        val done = PackClassification.Done(SamplePack.classifier, "v1", given)
        val sure = PackMatch.Done(SamplePack.matcher, 0.2, 1, 0.5, false)
        val unsure = PackMatch.Done(SamplePack.matcher, 0.9, 3, 0.5, true)
        val unmarked = PackMatch.Done(SamplePack.matcher, 0.43, 2, threshold = 0.5)

        val first = lines(SamplePack.bare.copy(classification = done, match = sure))
        val second = lines(SamplePack.bare.copy(match = unsure))
        val third = lines(SamplePack.bare.copy(match = unmarked))

        val mark = DraftWording.UNCERTAIN
        val housing = "housing ($SCORE 0.91, $THRESHOLD 0.5, $mark)"
        assertContains(first, "$TOPICS $housing; zoning ($SCORE 0.2, $THRESHOLD 0.3)")
        assertContains(first, "$MATCH $RANK 1, $SCORE 0.2, $THRESHOLD 0.5")
        assertContains(second, "$MATCH $RANK 3, $SCORE 0.9, $THRESHOLD 0.5, $mark")
        val none = DraftWording.NOT_ASSESSED
        assertContains(third, "$MATCH $RANK 2, $SCORE 0.43, $THRESHOLD 0.5, $none")
    }

    @Test
    fun `a small number is written as a plain decimal, never with an E`() {
        val given =
            listOf(
                PackLabel("housing", 0.0004, 0.000001, false),
                PackLabel("zoning", 1.0, 0.5, false)
            )
        val done = PackClassification.Done(SamplePack.classifier, "v1", given)
        val match = PackMatch.Done(SamplePack.matcher, -0.00012, 1, 0.0004, true)

        val lines = lines(SamplePack.bare.copy(classification = done, match = match))

        val housing = "housing ($SCORE 0.0004, $THRESHOLD 0.000001)"
        assertContains(lines, "$TOPICS $housing; zoning ($SCORE 1.0, $THRESHOLD 0.5)")
        val mark = DraftWording.UNCERTAIN
        assertContains(lines, "$MATCH $RANK 1, $SCORE -0.00012, $THRESHOLD 0.0004, $mark")
    }

    @Test
    fun `records and labels keep their given order`() {
        // Sorted by name, by score or by the mark, the labels would come out in another order.
        val given =
            listOf(
                PackLabel("housing", 0.6, 0.5, false),
                PackLabel("zoning", 0.3, 0.5, true),
                PackLabel("utilities", 0.9, 0.5, false)
            )
        val done = PackClassification.Done(SamplePack.classifier, "v1", given)
        val full = SamplePack.full.copy(classification = done)

        val page = evidencePackMarkdown(listOf(SamplePack.failed, full, SamplePack.bare))

        val identifier = "- ${DraftWording.SOURCE_IDENTIFIER}:"
        assertContains(record(page, 1), "$identifier EX-0003")
        assertContains(record(page, 2), "$identifier EX-0001")
        assertContains(record(page, 3), "$identifier EX-0002")
        assertContains(
            record(page, 2),
            "$TOPICS housing ($SCORE 0.6, $THRESHOLD 0.5); " +
                "zoning ($SCORE 0.3, $THRESHOLD 0.5, ${DraftWording.UNCERTAIN}); " +
                "utilities ($SCORE 0.9, $THRESHOLD 0.5)"
        )
    }

    @Test
    fun `no result and no topic each have their line`() {
        val page = evidencePackMarkdown(SamplePack.entries)
        val none = PackClassification.Done(SamplePack.classifier, "v1", emptyList())

        val other = lines(SamplePack.bare.copy(classification = none))

        assertContains(record(page, 2), "$TOPICS ${DraftWording.NO_MODEL_RESULT}")
        assertContains(record(page, 2), "$MATCH ${DraftWording.NO_MODEL_RESULT}")
        assertContains(other, "$TOPICS ${DraftWording.NO_TOPIC}")
    }

    @Test
    fun `a failed result has its line, with the status the contract names`() {
        for (status in FailureStatus.entries) {
            val entry =
                SamplePack.bare.copy(
                    classification = PackClassification.Failed(status),
                    match = PackMatch.Failed(status)
                )

            val lines = lines(entry)

            val name = status.wireName.replace("_", """\_""")
            assertContains(lines, "$TOPICS ${DraftWording.NO_RESULT_STATUS} $name")
            assertContains(lines, "$MATCH ${DraftWording.NO_RESULT_STATUS} $name")
        }
    }

    @Test
    fun `a value stays on its line, with each special character escaped`() {
        val title = "a\\b`c*d_e[f]g<h>i&j#k|l~m\r\n# x\r[a](b)\n<b>"
        val lines = page(SamplePack.bare.record.copy(title = title))

        assertContains(
            lines,
            "- ${DraftWording.TITLE}: " +
                """a\\b\`c\*d\_e\[f\]g\<h\>i\&j\#k\|l\~m \# x \[a\](b) \<b\>"""
        )
        assertFalse(lines.any { it.startsWith("# x") || it.startsWith("[a]") })
    }

    @Test
    fun `every value is escaped, not only a title`() {
        val odd = "a*b"
        val record =
            PackRecord(
                municipality = odd,
                sourceId = odd,
                sourceLink = "https://example.invalid/records/2",
                retrievedAt = odd,
                contentHash = odd,
                jurisdictionKind = odd,
                bodyName = odd,
                meetingDate = odd,
                itemIdentifier = odd,
                title = odd
            )
        val model = PackModel(odd, "sample-sha", "sample-companions")
        val labels = listOf(PackLabel(odd, 0.9, 0.5, false))

        val lines =
            lines(
                PackEntry(
                    record = record,
                    classification = PackClassification.Done(model, odd, labels),
                    match = PackMatch.Done(model, 0.9, 1)
                )
            )

        assertFalse(lines.any { it.contains(odd) })
        assertEquals(13, lines.sumOf { it.split("""a\*b""").size - 1 })
    }

    @Test
    fun `an excerpt keeps its lines inside a longer fence`() {
        val excerpt = "SYNTHETIC line one\r\n```\rSYNTHETIC line *two*\n# three"
        val page = evidencePackMarkdown(listOf(SamplePack.bare.copy(excerpt = excerpt)))

        val block = "````\nSYNTHETIC line one\n```\nSYNTHETIC line *two*\n# three\n````\n"
        assertContains(page, block)
    }

    @Test
    fun `the fence is longer than any run of backticks in the excerpt`() {
        val plain = evidencePackMarkdown(listOf(SamplePack.full))
        val five = evidencePackMarkdown(listOf(SamplePack.bare.copy(excerpt = "x ````` y")))

        val kept = "SYNTHETIC excerpt of item 1.\nSYNTHETIC second line of item 1."
        assertContains(plain, "### ${DraftWording.EXCERPT_HEADING}\n\n```\n$kept\n```\n")
        assertFalse(plain.contains("````"))
        assertContains(five, "\n``````\nx ````` y\n``````\n")
    }

    @Test
    fun `a plain https link is a link, and any other one is a value`() {
        val label = "- ${DraftWording.SOURCE_LINK}:"
        val record = SamplePack.bare.record

        assertContains(page(record), "$label <https://example.invalid/records/2>")
        val spaced = "https://example.invalid/a b"
        assertContains(page(record.copy(sourceLink = spaced)), "$label $spaced")
        val closing = "https://example.invalid/a>b"
        assertContains(
            page(record.copy(sourceLink = closing)),
            """$label https://example.invalid/a\>b"""
        )
        val plain = "http://example.invalid/a"
        assertContains(page(record.copy(sourceLink = plain)), "$label $plain")
    }

    @Test
    fun `an official page that is no plain link is written as a value`() {
        val label = "- ${DraftWording.OFFICIAL_PAGE}:"
        for (end in listOf("a b", "a\u00a0b", "a\tb", "a<b", "a\u0007b")) {
            val link = "https://example.invalid/$end"
            val lines = page(SamplePack.bare.record.copy(officialPageLink = link))

            val line = lines.single { it.startsWith(label) }

            assertFalse(line.startsWith("$label <"), line)
        }
        val angle = SamplePack.bare.record.copy(officialPageLink = "https://example.invalid/a<b")
        assertContains(page(angle), """$label https://example.invalid/a\<b""")
    }

    private fun lines(entry: PackEntry): List<String> = evidencePackMarkdown(listOf(entry)).lines()

    private fun page(record: PackRecord): List<String> = lines(PackEntry(record))

    private fun record(page: String, number: Int): List<String> =
        page.substringAfter("$RECORD $number\n").substringBefore("\n$RECORD ").lines()
}
