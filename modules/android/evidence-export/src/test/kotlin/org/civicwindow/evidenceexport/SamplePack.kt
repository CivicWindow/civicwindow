// Enforcement: ktlint checks this file in `ktlintCheck`, and `testDebugUnitTest` runs the tests
// that use it (ADR-0009).
package org.civicwindow.evidenceexport

/** Three made-up entries: every field; the required fields only; a failed classification. */
internal object SamplePack {
    val classifier = PackModel("example-classifier", "sample-sha-c", "sample-companions-c")
    val matcher = PackModel("example-matcher", "sample-sha-m", "sample-companions-m")

    val full = PackEntry(
        record = PackRecord(
            municipality = "Sample City 1",
            sourceId = "EX-0001",
            sourceLink = "https://example.invalid/records/1",
            retrievedAt = "2027-01-01T00:00:01Z",
            officialPageLink = "https://example.invalid/pages/1",
            contentHash = "sample-content-hash-1",
            jurisdictionKind = "city",
            bodyName = "Sample Planning Board",
            meetingDate = "2027-01-05",
            itemIdentifier = "7.01",
            title = "Sample item 1"
        ),
        excerpt = "SYNTHETIC excerpt of item 1.\nSYNTHETIC second line of item 1.",
        classification = PackClassification.Done(
            model = classifier,
            taxonomyVersion = "v1",
            labels = listOf(
                PackLabel("housing", 0.91, 0.5, false),
                PackLabel("utilities", 0.12, 0.5, true)
            )
        ),
        match = PackMatch.Done(
            model = matcher,
            score = 0.97,
            rank = 1,
            threshold = 0.5,
            uncertain = false
        )
    )

    val bare = PackEntry(
        record = PackRecord(
            municipality = "Sample City 2",
            sourceId = "EX-0002",
            sourceLink = "https://example.invalid/records/2",
            retrievedAt = "2027-01-01T00:00:02Z"
        )
    )

    val failed = PackEntry(
        record = PackRecord(
            municipality = "Sample City 3",
            sourceId = "EX-0003",
            sourceLink = "https://example.invalid/records/3",
            retrievedAt = "2027-01-01T00:00:03Z",
            title = "Sample item 3"
        ),
        classification = PackClassification.Failed(FailureStatus.MODEL_MISSING),
        match = PackMatch.Done(model = matcher, score = 0.43, rank = 2)
    )

    val entries = listOf(full, bare, failed)
}
