package org.civicwindow.evidence

import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertSame
import kotlin.test.assertTrue
import org.junit.Test

// What the record screen holds. Every text, id and link is made up.

private const val ID = "record-1"
private const val LINK = "https://example.org/matters/17"

// The spaces and the line break show that no value is trimmed.
private val FULL = EvidenceRecord(
    id = ID,
    municipality = "Sample City",
    retrievedAt = "2027-01-02T08:00:00Z",
    officialPageLink = LINK,
    bodyName = "Sample Library Board ",
    title = " Sample library plan",
    itemIdentifier = "17-A",
    meetingDate = "2027-01-12",
    text = "The board will hear the sample library plan.\nOn Tuesday. "
)

private val BARE = EvidenceRecord(ID, "Sample City", "2027-01-02T08:00:00Z")

class RecordDetailTest {
    @Test
    fun `gives every source value as given, with the official link of the record`() {
        val expected = SourceWords(
            municipality = "Sample City",
            bodyName = "Sample Library Board ",
            title = " Sample library plan",
            itemIdentifier = "17-A",
            meetingDate = "2027-01-12",
            retrievedAt = "2027-01-02T08:00:00Z",
            text = "The board will hear the sample library plan.\nOn Tuesday. ",
            officialLink = OfficialLink.OfRecord(LINK)
        )

        assertEquals(expected, detail().source)
        assertEquals(ModelInference(RecordTopics.NoResult, emptyList()), detail().inference)
    }

    @Test
    fun `leaves absent what the record lacks and names that it has no official link`() {
        val expected = SourceWords(
            municipality = "Sample City",
            bodyName = null,
            title = null,
            itemIdentifier = null,
            meetingDate = null,
            retrievedAt = "2027-01-02T08:00:00Z",
            text = null,
            officialLink = OfficialLink.NoOfficialLink
        )

        assertEquals(expected, detail(record = BARE).source)
    }

    @Test
    fun `names a classifier that did not run with its status`() {
        val labels = listOf(TopicLabel("housing", 0.9, false))

        for (status in ModelStatus.entries - ModelStatus.OK) {
            // The status decides, also when a list came with it.
            for (list in listOf(null, labels)) {
                val topics = topics(ClassifierOutput(ID, status, list))

                assertEquals(RecordTopics.NotRun(status), topics)
            }
        }
    }

    @Test
    fun `tells no result apart from a classifier that reports no topic`() {
        val none = ClassifierOutput(ID, ModelStatus.OK, emptyList())

        assertEquals(RecordTopics.NoResult, detail().inference.topics)
        assertEquals(RecordTopics.NoTopic, topics(none))
    }

    @Test
    fun `gives the topics with their marks as given, in their order`() {
        // Sorted by name, by confidence or by the mark, they would come out in another order.
        val labels = listOf(
            TopicLabel("housing", 0.6, false),
            TopicLabel("zoning", 0.3, true),
            TopicLabel("utilities", 0.9, true),
            TopicLabel("libraries", 0.1, false)
        )

        val topics = topics(ClassifierOutput(ID, ModelStatus.OK, labels))

        assertEquals(RecordTopics.Reported(labels), topics)
    }

    @Test
    fun `gives each match the mark of the matcher, with score and rank as given`() {
        val certain = listOf(
            RankedMatch("record-2", 0.9, 1, false),
            RankedMatch(ID, 0.01, 2, false)
        )
        val matchers = listOf(
            MatcherOutput("interest-1", ModelStatus.OK, certain),
            matcher("interest-2", RankedMatch(ID, 0.99, 1, true)),
            matcher("interest-3", RankedMatch(ID, 0.5, 7, null))
        )

        val expected = listOf(
            InterestMatch.Matched("interest-1", 0.01, 2, MatchMark.NOT_UNCERTAIN),
            InterestMatch.Matched("interest-2", 0.99, 1, MatchMark.UNCERTAIN),
            InterestMatch.Matched("interest-3", 0.5, 7, MatchMark.NOT_ASSESSED)
        )
        assertEquals(expected, detail(matchers = matchers).inference.interests)
    }

    @Test
    fun `keeps the order of the matchers and gives no entry for an unlisted record`() {
        // Neither by name nor by who ran is this the order of the entries.
        val matchers = listOf(
            MatcherOutput("interest-b", ModelStatus.INDEX_FAILED, null),
            matcher("interest-c", RankedMatch("record-2", 0.9, 1, false)),
            matcher("interest-a", RankedMatch(ID, 0.4, 1, false)),
            MatcherOutput("interest-d", ModelStatus.MODEL_MISSING, null)
        )

        val expected = listOf(
            InterestMatch.NotRun("interest-b", ModelStatus.INDEX_FAILED),
            InterestMatch.Matched("interest-a", 0.4, 1, MatchMark.NOT_UNCERTAIN),
            InterestMatch.NotRun("interest-d", ModelStatus.MODEL_MISSING)
        )
        assertEquals(expected, detail(matchers = matchers).inference.interests)
    }

    @Test
    fun `names a matcher that did not run with its status`() {
        val listed = listOf(RankedMatch(ID, 0.9, 1, false))

        for (status in ModelStatus.entries - ModelStatus.OK) {
            // The status decides, also when a list with the record came with it.
            for (list in listOf(null, listed)) {
                val matchers = listOf(MatcherOutput("interest-1", status, list))

                val interests = detail(matchers = matchers).inference.interests

                assertEquals(listOf(InterestMatch.NotRun("interest-1", status)), interests)
            }
        }
    }

    @Test
    fun `passes on each result of the comparison unchanged`() {
        val excerpt = "sample library plan"
        val stored = StoredEvidence(FULL.text, LINK)
        val match = compareEvidence(ShownEvidence(excerpt, LINK), stored)
        val faulty = listOf(
            compareEvidence(ShownEvidence("another text", LINK), stored),
            compareEvidence(ShownEvidence(excerpt, "$LINK/"), stored),
            compareEvidence(ShownEvidence("another text", "$LINK/"), stored)
        )

        assertSame(match, detail(comparison = match).comparison)
        assertTrue(detail(comparison = match).comparison.accepted)
        for (result in faulty) {
            val passed = detail(comparison = result).comparison

            assertSame(result, passed)
            assertFalse(passed.accepted)
        }
    }

    @Test
    fun `refuses a classifier result for another record`() {
        for (status in listOf(ModelStatus.OK, ModelStatus.INPUT_INVALID)) {
            val other = ClassifierOutput("record-2", status, emptyList())

            assertFailsWith<IllegalArgumentException> { detail(classifier = other) }
        }
    }

    @Test
    fun `refuses a result with status ok that has no list`() {
        val classifier = ClassifierOutput(ID, ModelStatus.OK, null)
        val matchers = listOf(MatcherOutput("interest-1", ModelStatus.OK, null))

        assertFailsWith<IllegalArgumentException> { detail(classifier = classifier) }
        assertFailsWith<IllegalArgumentException> { detail(matchers = matchers) }
    }

    private fun detail(
        record: EvidenceRecord = FULL,
        classifier: ClassifierOutput? = null,
        matchers: List<MatcherOutput> = emptyList(),
        comparison: EvidenceResult = EvidenceResult.Match
    ): RecordDetail = recordDetail(record, classifier, matchers, comparison)

    private fun topics(classifier: ClassifierOutput): RecordTopics =
        detail(classifier = classifier).inference.topics

    private fun matcher(interestId: String, match: RankedMatch): MatcherOutput =
        MatcherOutput(interestId, ModelStatus.OK, listOf(match))
}
