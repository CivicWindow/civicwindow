package org.civicwindow.data.normalization

import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.runBlocking
import org.civicwindow.data.localstorage.FetchEvent
import org.civicwindow.data.localstorage.Interest
import org.civicwindow.data.localstorage.Jurisdiction
import org.civicwindow.data.localstorage.LocalStorage
import org.civicwindow.data.localstorage.RecordFilter
import org.civicwindow.data.localstorage.RetrievalLog
import org.civicwindow.data.localstorage.RetrievalOutcome
import org.civicwindow.data.localstorage.SourceStatus
import org.civicwindow.data.localstorage.StoredRecord
import org.civicwindow.data.localstorage.computeSourceStatus
import org.civicwindow.data.localstorage.validateOutcomeOnly
import org.civicwindow.data.localstorage.validateRetrieval
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// DRAFT (L330 Phase A). Written, never compiled, never run. JVM unit tests of the normalization
// step against an in-memory stand-in. The stand-in copies the insert-if-absent rule, so these tests
// say nothing about the Room query or transaction. Every record is made up.

private class FakeStorage :
    LocalStorage,
    RetrievalLog {
    val events = mutableListOf<FetchEvent>()
    val records = mutableListOf<StoredRecord>()
    var failOnSourceId: String? = null
    var failOutcomes = false

    override suspend fun storeRetrieval(event: FetchEvent, records: List<StoredRecord>): Long {
        validateRetrieval(event, records)
        check(records.none { it.sourceId == failOnSourceId }) { "insert failed" }
        events.add(event)
        val eventId = events.size.toLong()
        for (record in records) {
            // As in LocalStorageDao.storeRecordRowsIfAbsent: no content hash, never held.
            val held = record.contentHash != null && this.records.any {
                it.municipality == record.municipality &&
                    it.sourceId == record.sourceId &&
                    it.contentHash == record.contentHash
            }
            if (!held) {
                this.records.add(record.copy(fetchEventId = eventId))
            }
        }
        return eventId
    }

    override suspend fun recordOutcome(event: FetchEvent): Long {
        validateOutcomeOnly(event)
        check(!failOutcomes) { "outcome failed" }
        events.add(event)
        return events.size.toLong()
    }

    override suspend fun listRecords(): List<StoredRecord> = records.toList()

    override suspend fun filterRecords(filter: RecordFilter): List<StoredRecord> = records.filter {
        filter.jurisdictionName == null || it.municipality == filter.jurisdictionName
    }

    override suspend fun listOutcomes(sourceKey: String): List<FetchEvent> =
        events.filter { it.sourceKey == sourceKey }

    override suspend fun sourceStatus(
        sourceKey: String,
        now: String,
        staleAfterSeconds: Long
    ): SourceStatus =
        computeSourceStatus(sourceKey, listOutcomes(sourceKey), now, staleAfterSeconds)

    override suspend fun listSourceStatuses(now: String, staleAfterSeconds: Long) =
        error("not used")

    override fun newestEvent(): Flow<Long?> = error("not used")

    override suspend fun lastSuccess(sourceKey: String): String? =
        sourceStatus(sourceKey, "2000-01-01T00:00:00Z", 0).lastSuccessAt

    override suspend fun sourceKeyOfEvent(fetchEventId: Long?): String? =
        fetchEventId?.let { events.getOrNull(it.toInt() - 1)?.sourceKey }

    override suspend fun storeRecord(record: StoredRecord) = error("not used")

    override suspend fun storeJurisdiction(jurisdiction: Jurisdiction) = error("not used")

    override suspend fun listJurisdictions(): List<Jurisdiction> = error("not used")

    override suspend fun choosePlace(place: Jurisdiction) = error("not used")

    override suspend fun listChosenPlaces(): List<Jurisdiction> = error("not used")

    override suspend fun storeInterest(interest: Interest) = error("not used")

    override suspend fun listInterests() = error("not used")

    override suspend fun changeInterest(id: String, interest: Interest) = error("not used")

    override suspend fun removeInterest(id: String) = error("not used")

    override suspend fun deleteAll() = error("not used")
}

class NormalizerTest {
    private val storage = FakeStorage()
    private val normalizer = Normalizer(storage, storage)

    private fun record(sourceId: String = "556", title: String? = "A title") = ConnectorRecord(
        municipality = "Example City",
        sourceId = sourceId,
        sourceLink = "https://example.invalid/api/matters/$sourceId",
        retrievedAt = "2026-12-01T10:00:00Z",
        title = title
    )

    private fun result(
        records: List<ConnectorRecord>,
        failureClass: String? = null,
        hour: Int = 10
    ) = ConnectorResult(
        sourceKey = "examplesource",
        jurisdictionName = "Example City",
        finishedAt = "2026-12-01T%02d:00:00Z".format(hour),
        records = records,
        failureClass = failureClass
    )

    @Test
    fun linkAndSuppliedHashAreKeptUnchanged() = runBlocking {
        val supplied = "a".repeat(64)
        normalizer.normalize(result(listOf(record().copy(contentHash = supplied))))
        val stored = storage.listRecords().single()
        assertEquals("https://example.invalid/api/matters/556", stored.sourceLink)
        assertEquals(supplied, stored.contentHash)
    }

    @Test
    fun hashPreimageKeepsOrderAndLengths() {
        val preimage = hashPreimage(
            "Example City",
            "556",
            "https://example.invalid/api/matters/556",
            null,
            "Café señal",
            "5 € per ride"
        )
        val expected = "municipality=12:Example City\nsource_id=3:556\n" +
            "source_link=39:https://example.invalid/api/matters/556\n" +
            "title=12:Café señal\ntext=14:5 € per ride\n"
        assertArrayEquals(expected.toByteArray(Charsets.UTF_8), preimage)
    }

    @Test
    fun hashMatchesTheVectorAndAbsentDiffersFromEmpty() {
        val link = "https://example.invalid/api/matters/556"
        val absent = contentHashOf("Example City", "556", link, null, null, null)
        assertEquals("d9a880066dfd01c18278ca42afa24e93f61f277a279290ac5075466df1344f0f", absent)
        val empty = contentHashOf("Example City", "556", link, null, "", null)
        assertEquals("db17af6f74718a4cef411156e4ef565e1f20beb4582ea068fc959d1526237cc6", empty)
        // Vector v5 of normalization_hash_vectors.json.
        val spaced = contentHashOf("Example City", "556", link, "AB 1", null, null)
        assertEquals("1d8b0ae2aa3a6ea72e14c9c17612c881c7de1b6320dcc1283e2c5252f229d872", spaced)
        assertNotEquals(spaced, contentHashOf("Example City", "556", link, "AB1", null, null))
    }

    @Test
    fun excludedFieldsDoNotChangeTheHash() {
        val plain = planNormalization(result(listOf(record()))).records.single()
        val other = record().copy(
            retrievedAt = "2026-12-02T10:00:00Z",
            bodyName = "A body",
            meetingDate = "2026-12-02"
        )
        val withExcluded = planNormalization(result(listOf(other))).records.single()
        assertEquals(plain.contentHash, withExcluded.contentHash)
    }

    @Test
    fun identicalInputsGiveOneRecordAndKeepTheFirstEvent() = runBlocking {
        val first = normalizer.normalize(result(listOf(record())))
        val second = normalizer.normalize(
            result(listOf(record().copy(retrievedAt = "2026-12-02T10:00:00Z")), hour = 11)
        )
        assertEquals(1, first.plan.event.recordCount)
        assertEquals(1, second.plan.event.recordCount)
        val listed = storage.listRecords().single()
        assertEquals(first.eventId, listed.fetchEventId)
        assertEquals("2026-12-01T10:00:00Z", listed.retrievedAt)
        assertEquals(listOf(listed), storage.filterRecords(RecordFilter("Example City")))
        assertEquals("examplesource", storage.sourceKeyOfEvent(listed.fetchEventId))
    }

    @Test
    fun identicalRecordsInOneResultAreCountedButStoredOnce() = runBlocking {
        val done = normalizer.normalize(result(listOf(record(), record())))
        assertEquals(2, done.plan.event.recordCount)
        assertEquals(1, storage.listRecords().size)
    }

    @Test
    fun recordsWithoutAHashAreNeverHeldAsIdentical() = runBlocking {
        // planNormalization always fills the hash, so this goes to the store directly.
        val planned = planNormalization(result(listOf(record(), record())))
        val noHash = planned.records.map { it.copy(contentHash = null) }
        storage.storeRetrieval(planned.event, noHash)
        assertEquals(2, storage.listRecords().size)
    }

    @Test
    fun sameIdWithChangedTextGivesTwoRecords() = runBlocking {
        normalizer.normalize(result(listOf(record())))
        normalizer.normalize(result(listOf(record(title = "Another title")), hour = 11))
        val hashes = storage.listRecords().map { it.contentHash }
        assertEquals(2, hashes.size)
        assertNotEquals(hashes[0], hashes[1])
    }

    @Test
    fun eachMissingOrMalformedRequiredFieldIsNamed() {
        val cases = listOf(
            record().copy(municipality = null) to "missing_municipality",
            record().copy(municipality = " x") to "bad_municipality",
            record().copy(sourceId = null) to "missing_source_id",
            record().copy(sourceId = "5 6") to "bad_source_id",
            record().copy(sourceLink = null) to "missing_source_link",
            record().copy(sourceLink = "http://example.invalid/a") to "bad_source_link",
            record().copy(retrievedAt = null) to "missing_retrieved_at",
            record().copy(retrievedAt = "2026-12-01") to "bad_retrieved_at",
            record().copy(municipality = "Other City") to WRONG_JURISDICTION
        )
        for ((refused, reason) in cases) {
            assertEquals(reason, rejectionReason(refused, "Example City"))
        }
    }

    @Test
    fun itemIdentifierAllowsOnlySingleInnerSpaces() {
        for (identifier in listOf("AB 1", "7.a", "AB")) {
            val accepted = record().copy(itemIdentifier = identifier)
            assertNull(identifier, rejectionReason(accepted, "Example City"))
        }
        // The 28 code points that Python's `\s` takes as whitespace, other than U+0020,
        // written as escapes and never as raw characters.
        val spaces = listOf(
            "\u0009", "\u000A", "\u000B", "\u000C", "\u000D",
            "\u001C", "\u001D", "\u001E", "\u001F",
            "\u0085", "\u00A0", "\u1680",
            "\u2000", "\u2001", "\u2002", "\u2003", "\u2004", "\u2005",
            "\u2006", "\u2007", "\u2008", "\u2009", "\u200A",
            "\u2028", "\u2029", "\u202F", "\u205F", "\u3000"
        )
        assertEquals(28, spaces.size)
        val refused = listOf("AB  1", " AB1", "AB1 ", "AB 1\n") + spaces.map { "AB" + it + "1" }
        for (identifier in refused) {
            val changed = record().copy(itemIdentifier = identifier)
            val reason = rejectionReason(changed, "Example City")
            assertEquals(identifier.map { it.code }.toString(), "bad_item_identifier", reason)
        }
    }

    @Test
    fun itemIdentifierLongSingleSpacedIsAccepted() {
        // 20,001 characters in 10,001 parts. A pattern that recurses once per part could
        // overflow the stack here; nothing in Normalizer.kt limits the length first.
        val long = "A" + " A".repeat(10_000)
        val accepted = record().copy(itemIdentifier = long)
        assertNull(rejectionReason(accepted, "Example City"))
    }

    @Test
    fun missingKindIsFilledAndAPresentKindIsKept() {
        val input = result(listOf(record("1"), record("2").copy(jurisdictionKind = "county")))
        val kinds = planNormalization(input.copy(jurisdictionKind = "municipal"))
            .records.map { it.jurisdictionKind }
        assertEquals(listOf("municipal", "county"), kinds)
    }

    @Test
    fun rowOneKeepsNothing() = runBlocking {
        val classes = listOf(
            "bad_data",
            "unexpected_shape",
            "missing_field",
            "duplicate_ids",
            "order_violation",
            "not_https",
            "bad_entry",
            "something_new"
        )
        for (failure in classes) {
            val done = normalizer.normalize(result(listOf(record()), failure))
            assertEquals(RetrievalOutcome.FAILED, done.plan.event.outcome)
            assertEquals(failure, done.plan.event.failureClass)
            assertEquals(0, done.plan.event.recordCount)
            assertEquals(0, done.plan.event.rejectedCount)
        }
        assertTrue(storage.listRecords().isEmpty())
    }

    @Test
    fun rowTwoKeepsTheAcceptedRecords() = runBlocking {
        val classes = listOf(
            "timeout",
            "network_error",
            "incomplete_response",
            "response_too_large",
            "http_503"
        )
        for (failure in classes) {
            val done = normalizer.normalize(result(listOf(record(), record("5 6")), failure))
            assertEquals(failure, done.plan.event.failureClass)
            assertEquals(1, done.plan.event.recordCount)
            assertEquals(1, done.plan.event.rejectedCount)
        }
        assertEquals(1, storage.listRecords().size)
    }

    @Test
    fun transportFailureWithEveryRecordRefusedKeepsTheTransportClass() {
        val plan = planNormalization(result(listOf(record("5 6")), "timeout"))
        assertEquals(RetrievalOutcome.FAILED, plan.event.outcome)
        assertEquals("timeout", plan.event.failureClass)
        assertEquals(0, plan.event.recordCount)
        assertEquals(1, plan.event.rejectedCount)
    }

    @Test
    fun rowsThreeFourAndFive() {
        val empty = planNormalization(result(emptyList())).event
        assertEquals(RetrievalOutcome.EMPTY_SUCCESS, empty.outcome)
        assertNull(empty.failureClass)
        val refused = planNormalization(result(listOf(record("5 6")))).event
        assertEquals(RetrievalOutcome.FAILED, refused.outcome)
        assertEquals(ALL_REJECTED, refused.failureClass)
        assertEquals(0, refused.recordCount)
        val partial = planNormalization(result(listOf(record(), record("5 6"))))
        assertEquals(RetrievalOutcome.SUCCESS, partial.event.outcome)
        assertEquals(1, partial.event.recordCount)
        assertEquals(1, partial.event.rejectedCount)
        assertEquals(listOf(Rejection(1, null, "bad_source_id")), partial.rejections)
    }

    @Test
    fun failedInsertLeavesNoRecordsAndRecordsStorageError() = runBlocking {
        storage.failOnSourceId = "2"
        val done = normalizer.normalize(result(listOf(record("1"), record("2"))))
        assertTrue(done is NormalizationResult.StorageFailed)
        assertTrue(storage.listRecords().isEmpty())
        val event = storage.events.single()
        assertEquals(STORAGE_ERROR, event.failureClass)
        assertEquals(0, event.recordCount)
    }

    @Test
    fun whenBothWritesFailTheFirstErrorReachesTheCaller() = runBlocking {
        storage.failOnSourceId = "556"
        storage.failOutcomes = true
        val thrown = runCatching { normalizer.normalize(result(listOf(record()))) }
        assertEquals("insert failed", thrown.exceptionOrNull()?.message)
        assertTrue(storage.events.isEmpty())
    }

    @Test
    fun fieldsWithoutAColumnAreReported() {
        val full = record().copy(
            officialPageLink = "https://example.invalid/page",
            bodyName = "A body",
            meetingDate = "2026-12-01"
        )
        assertEquals(
            setOf("official_page_link", "body_name", "meeting_date"),
            planNormalization(result(listOf(full))).fieldsNotStored
        )
    }
}
