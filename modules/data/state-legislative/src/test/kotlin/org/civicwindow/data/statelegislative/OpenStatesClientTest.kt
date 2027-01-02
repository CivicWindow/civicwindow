package org.civicwindow.data.statelegislative

import kotlinx.coroutines.test.runTest
import org.civicwindow.data.normalization.ConnectorRecord
import org.civicwindow.data.normalization.ConnectorResult
import org.civicwindow.data.normalization.contentHashOf
import org.civicwindow.data.normalization.planNormalization
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// JVM unit tests over a fake transport; the same cases as tests/test_open_states_model.py,
// except its L327-checker and Kotlin-text tests, which only Python can run. Every bill is
// made up; the key below is a
// placeholder, not key-shaped. runTest (kotlinx-coroutines-test, added by
// civicwindow.testing) is used; no test waits on time.

private const val PLACEHOLDER = "placeholder-for-tests-only"
private const val CLOCK_TIME = "2026-12-01T10:00:00Z"
private const val OBTAINED_AT = "2026-12-01T09:00:00Z"

/** A title of exactly the field limit. */
private val AT_LIMIT = "a".repeat(BulkReader.FIELD_LIMIT)

private val ENTRY = OpenStatesEntry("Synthetic State", "Synthetic State", "synthetic-session", 5)
private val COLUMNS = BulkColumns("synthetic_bill_id", "synthetic_identifier", "synthetic_title")

private fun bill(n: Int, identifier: String = "AB$n", title: String? = "A synthetic bill $n") =
    Triple("ocd-bill/synthetic-%04d".format(n), identifier, title)

// The 12th bill has no title, as in the Python fixture.
private val BILLS = (1..11).map { bill(it) } + bill(12, title = null)

/** A JSON string: backslash, quote and every control character escaped. */
private fun jsonText(value: String?): String {
    if (value == null) return "null"
    val out = StringBuilder("\"")
    for (c in value) {
        when {
            c == '\\' -> out.append("\\\\")
            c == '"' -> out.append("\\\"")
            c < ' ' -> out.append("\\u%04x".format(c.code))
            else -> out.append(c)
        }
    }
    return out.append('"').toString()
}

private class FakeTransport(
    private val bills: List<Triple<String, String, String?>>,
    private val first: Any? = null
) : HttpTransport {
    val calls = mutableListOf<HttpRequest>()

    override suspend fun send(request: HttpRequest): HttpReply {
        calls.add(request)
        if (first != null && calls.size == 1) {
            if (first is TransportException) throw first
            return first as HttpReply
        }
        val query = request.url.substringAfter("?").split("&").associate {
            it.substringBefore("=") to it.substringAfter("=")
        }
        val page = query.getValue("page").toInt()
        val size = query.getValue("per_page").toInt()
        val slice = bills.drop((page - 1) * size).take(size)
        val maxPage = maxOf(1, (bills.size + size - 1) / size)
        val results = slice.joinToString(",") { (id, identifier, title) ->
            "{\"id\":${jsonText(id)},\"identifier\":${jsonText(identifier)}," +
                "\"title\":${jsonText(title)}}"
        }
        val body = "{\"results\":[$results],\"pagination\":{\"per_page\":$size,\"page\":$page," +
            "\"max_page\":$maxPage,\"total_items\":${bills.size}}}"
        return HttpReply(200, body.toByteArray(Charsets.UTF_8))
    }
}

private fun bulkFile(): BulkFile {
    val rows = BILLS.joinToString("") { (id, identifier, title) ->
        "$id,$identifier,${title ?: ""},x\r\n"
    }
    val text = "synthetic_bill_id,synthetic_identifier,synthetic_title,synthetic_extra\r\n$rows"
    return BulkFile(text.toByteArray(Charsets.UTF_8), OBTAINED_AT)
}

private fun contentHash(record: ConnectorRecord) = contentHashOf(
    record.municipality!!,
    record.sourceId!!,
    record.sourceLink!!,
    record.itemIdentifier,
    record.title,
    record.text
)

class OpenStatesClientTest {
    private fun client(
        transport: HttpTransport,
        key: String? = PLACEHOLDER,
        columns: BulkColumns? = COLUMNS
    ) = OpenStatesClient(ENTRY, { key }, transport, { CLOCK_TIME }, columns)

    @Test
    fun noKeyIsANamedErrorAndSendsNothing() = runTest {
        for (missing in listOf(null, "")) {
            val transport = FakeTransport(BILLS)
            val result = client(transport, key = missing).collect(10, bulkFile())
            assertEquals(OpenStatesResult(emptyList(), "no_key", CollectPath.NONE), result)
            assertTrue(transport.calls.isEmpty())
        }
    }

    @Test
    fun blankKeyIsANamedErrorAndSendsNothing() = runTest {
        val transport = FakeTransport(BILLS)
        val result = client(transport, key = " \t").collect(10, bulkFile())
        assertEquals(OpenStatesResult(emptyList(), "no_key", CollectPath.NONE), result)
        assertTrue(transport.calls.isEmpty())
    }

    @Test
    fun keyTravelsInTheHeaderOnly() = runTest {
        val transport = FakeTransport(BILLS)
        client(transport).collect(12)
        assertTrue(transport.calls.isNotEmpty())
        for (request in transport.calls) {
            assertEquals(mapOf("X-API-KEY" to PLACEHOLDER), request.headers)
            assertFalse(request.url.contains(PLACEHOLDER))
            assertFalse(request.url.lowercase().contains("apikey"))
            assertTrue(request.url.startsWith("https://v3.openstates.org/bills?"))
            assertFalse(request.toString().contains(PLACEHOLDER))
        }
    }

    @Test
    fun errorTextNeverContainsTheKey() = runTest {
        val firsts = listOf<Any>(
            HttpReply(401, ByteArray(0)),
            HttpReply(403, ByteArray(0)),
            HttpReply(500, ByteArray(0)),
            HttpReply(302, ByteArray(0)),
            HttpReply(200, "not json".toByteArray()),
            TransportException()
        )
        for (first in firsts) {
            val result = client(FakeTransport(BILLS, first)).collect(10)
            val failure = result.failureClass!!
            assertFalse(failure.contains(PLACEHOLDER))
            assertFalse(result.toString().contains(PLACEHOLDER))
            assertFalse(OpenStatesException(failure).message!!.contains(PLACEHOLDER))
        }
    }

    @Test
    fun redirectIsRefusedAndNotFollowed() = runTest {
        val transport = FakeTransport(BILLS, HttpReply(302, ByteArray(0)))
        val result = client(transport).collect(10, bulkFile())
        assertEquals("redirect_refused", result.failureClass)
        assertEquals(CollectPath.API, result.path)
        assertEquals(1, transport.calls.size)
    }

    @Test
    fun limitedGoesToBulkWithoutRetry() = runTest {
        val transport = FakeTransport(BILLS, HttpReply(429, ByteArray(0)))
        val result = client(transport).collect(10, bulkFile())
        assertNull(result.failureClass)
        assertEquals(CollectPath.BULK, result.path)
        assertEquals(1, transport.calls.size)
        assertEquals(10, result.records.size)
        assertEquals(setOf(OBTAINED_AT), result.records.map { it.retrievedAt }.toSet())
    }

    @Test
    fun keyFaultsDoNotFallBack() = runTest {
        for (status in listOf(401, 403)) {
            val transport = FakeTransport(BILLS, HttpReply(status, ByteArray(0)))
            val result = client(transport).collect(10, bulkFile())
            assertEquals(OpenStatesResult(emptyList(), "http_$status", CollectPath.API), result)
            assertEquals(1, transport.calls.size)
        }
    }

    @Test
    fun limitedWithoutBulkGivesTheLimitedClassAndPathNone() = runTest {
        val transport = FakeTransport(BILLS, HttpReply(429, ByteArray(0)))
        val result = client(transport).collect(10)
        assertEquals(OpenStatesResult(emptyList(), "http_429", CollectPath.NONE), result)
    }

    @Test
    fun anEmptyColumnMapIsRefused() = runTest {
        val transport = FakeTransport(BILLS, HttpReply(429, ByteArray(0)))
        val result = client(transport, columns = BulkColumns.EMPTY).collect(10, bulkFile())
        assertEquals("bulk_unmapped", result.failureClass)
        assertTrue(result.records.isEmpty())
    }

    /** The client's own column map reads a file with the real headers. */
    @Test
    fun theDefaultColumnsReadTheRealHeaders() = runTest {
        val text = "id,identifier,title\r\n" +
            "ocd-bill/synthetic-0001,SYN1,A synthetic bill one\r\n" +
            "ocd-bill/synthetic-0002,SYN2,A synthetic bill two\r\n"
        val bulk = BulkFile(text.toByteArray(Charsets.UTF_8), OBTAINED_AT)
        val transport = FakeTransport(BILLS, HttpReply(429, ByteArray(0)))
        val made = OpenStatesClient(ENTRY, { PLACEHOLDER }, transport, { CLOCK_TIME })
        val result = made.collect(10, bulk)
        assertNull(result.failureClass)
        assertEquals(CollectPath.BULK, result.path)
        assertEquals(
            listOf("ocd-bill/synthetic-0001" to "SYN1", "ocd-bill/synthetic-0002" to "SYN2"),
            result.records.map { it.sourceId to it.itemIdentifier }
        )
        assertEquals(
            listOf("A synthetic bill one", "A synthetic bill two"),
            result.records.map { it.title }
        )
    }

    /** A file without the mapped names is refused, never read by position. */
    @Test
    fun theDefaultColumnsRefuseOtherHeaders() = runTest {
        val transport = FakeTransport(BILLS, HttpReply(429, ByteArray(0)))
        val made = OpenStatesClient(ENTRY, { PLACEHOLDER }, transport, { CLOCK_TIME })
        val result = made.collect(10, bulkFile())
        assertEquals(OpenStatesResult(emptyList(), "bulk_unmapped", CollectPath.BULK), result)
    }

    /** The settled entry is accepted, and its values reach the address. */
    @Test
    fun theSettledEntryIsAccepted() = runTest {
        val transport = FakeTransport(BILLS)
        val entry = OpenStatesEntry.WISCONSIN_2023_2024
        assertEquals("Wisconsin", entry.stateName)
        OpenStatesClient(entry, { PLACEHOLDER }, transport, { CLOCK_TIME }).collect(1)
        val url = transport.calls.single().url
        assertTrue(url.contains("jurisdiction=Wisconsin"))
        assertTrue(url.contains("session=2023"))
    }

    @Test
    fun fewerBillsThanWantedIsASuccess() = runTest {
        val transport = FakeTransport(BILLS)
        val result = client(transport).collect(50)
        assertEquals(12, result.records.size)
        assertNull(result.failureClass)
        assertEquals(3, transport.calls.size)
    }

    @Test
    fun emptyAnswerIsASuccessWithNoRecords() = runTest {
        val transport = FakeTransport(emptyList())
        val result = client(transport).collect(10)
        assertEquals(OpenStatesResult(emptyList(), null, CollectPath.API), result)
        assertEquals(1, transport.calls.size)
    }

    @Test
    fun apiAndBulkGiveTheSameTenIdentifiers() = runTest {
        val fromApi = client(FakeTransport(BILLS)).collect(10).records
        val limited = FakeTransport(BILLS, HttpReply(429, ByteArray(0)))
        val fromBulk = client(limited).collect(10, bulkFile()).records
        assertEquals(10, fromApi.size)
        assertEquals(
            fromApi.map { it.sourceId to it.itemIdentifier },
            fromBulk.map { it.sourceId to it.itemIdentifier }
        )
    }

    @Test
    fun aSingleInnerSpaceIsKeptByApiAndBulk() = runTest {
        val bills = listOf(bill(1, identifier = "AB 1"))
        val header = "synthetic_bill_id,synthetic_identifier,synthetic_title,synthetic_extra"
        val row = "ocd-bill/synthetic-0001,AB 1,A synthetic bill 1,x"
        val file = BulkFile("$header\r\n$row\r\n".toByteArray(Charsets.UTF_8), OBTAINED_AT)
        val fromApi = client(FakeTransport(bills)).collect(1).records.single()
        val limited = FakeTransport(bills, HttpReply(429, ByteArray(0)))
        val fromBulk = client(limited).collect(1, file).records.single()
        assertEquals("AB 1", fromApi.itemIdentifier)
        assertEquals("AB 1", fromBulk.itemIdentifier)
        assertEquals(contentHash(fromApi), contentHash(fromBulk))
    }

    @Test
    fun mappingFieldsAndLink() = runTest {
        val record = client(FakeTransport(BILLS)).collect(1).records.single()
        assertEquals("Synthetic State", record.municipality)
        assertEquals("ocd-bill/synthetic-0001", record.sourceId)
        assertEquals("https://v3.openstates.org/bills/ocd-bill/synthetic-0001", record.sourceLink)
        assertEquals(CLOCK_TIME, record.retrievedAt)
        assertEquals("state", record.jurisdictionKind)
        assertEquals("AB1", record.itemIdentifier)
        assertNull(record.officialPageLink)
    }

    @Test
    fun nothingIsRepaired() = runTest {
        val cases = listOf(
            Triple("ocd-bill/synthetic-0001", "AB  1", "t") to "identifier_whitespace",
            Triple("ocd-bill/synthetic-0001", " AB1", "t") to "identifier_whitespace",
            Triple("ocd-bill/synthetic-0001", "AB1 ", "t") to "identifier_whitespace",
            // [GK]: a no-break space and U+001F are whitespace to Python's `\S`.
            Triple("ocd-bill/synthetic-0001", "AB" + 0xA0.toChar() + "1", "t") to
                "identifier_whitespace",
            Triple("ocd-bill/synthetic-0001", "AB\u001F1", "t") to "identifier_whitespace",
            Triple("ocd-bill/synthetic 1", "AB1", "t") to "identifier_whitespace",
            Triple("synthetic-0001", "AB1", "t") to "unexpected_shape"
        )
        for ((bill, failure) in cases) {
            val result = client(FakeTransport(listOf(bill))).collect(1)
            assertEquals(failure, result.failureClass)
            assertTrue(result.records.isEmpty())
        }
    }

    /** L373: a title with odd spacing is cleaned, its record is kept and the run goes on. */
    @Test
    fun anOddTitleIsCleanedAndLaterBillsAreKept() = runTest {
        for ((title, cleaned) in listOf(" leading" to "leading", "two\nlines" to "two lines")) {
            val bills = listOf(bill(1, title = title), bill(2))
            val result = client(FakeTransport(bills)).collect(2)
            assertNull(result.failureClass)
            assertEquals(listOf(cleaned, "A synthetic bill 2"), result.records.map { it.title })
        }
    }

    /** L373: a title of only listed characters is left out, on the API path and the bulk one. */
    @Test
    fun aTitleLeftEmptyKeepsItsRecordOnBothPaths() = runTest {
        val bills = listOf(bill(1), bill(2, title = " \u0085\u00A0"), bill(3))
        val header = "synthetic_bill_id,synthetic_identifier,synthetic_title,synthetic_extra\r\n"
        val rows = bills.joinToString("") { (id, identifier, title) ->
            "$id,$identifier,$title,x\r\n"
        }
        val file = BulkFile((header + rows).toByteArray(Charsets.UTF_8), OBTAINED_AT)
        val fromApi = client(FakeTransport(bills)).collect(3)
        val limited = FakeTransport(bills, HttpReply(429, ByteArray(0)))
        val fromBulk = client(limited).collect(3, file)
        assertEquals(CollectPath.BULK, fromBulk.path)
        for (result in listOf(fromApi, fromBulk)) {
            assertNull(result.failureClass)
            assertEquals(
                listOf("A synthetic bill 1", null, "A synthetic bill 3"),
                result.records.map { it.title }
            )
        }
    }

    /** A title that isn't a string still stops the API path: the source's format changed. */
    @Test
    fun aNumberAsTitleStillStopsTheApiRun() = runTest {
        val body = "{\"results\":[{\"id\":\"ocd-bill/synthetic-0001\",\"identifier\":\"AB1\"," +
            "\"title\":5}],\"pagination\":{\"max_page\":1}}"
        val reply = HttpReply(200, body.toByteArray(Charsets.UTF_8))
        val result = client(FakeTransport(BILLS, reply)).collect(1)
        assertEquals(OpenStatesResult(emptyList(), "unexpected_shape", CollectPath.API), result)
    }

    /** L373: normalization accepts the cleaned records, and hashes the cleaned title. */
    @Test
    fun theContentHashComesFromTheCleanedTitle() = runTest {
        val bills = listOf(
            bill(1, title = "\u3000A synthetic\u00A0 bill 1 "),
            bill(2, title = " \u0085\u00A0")
        )
        val records = client(FakeTransport(bills)).collect(2).records
        val clean = client(FakeTransport(listOf(bill(1)))).collect(1).records.single()
        val plan = planNormalization(
            ConnectorResult("open_states", ENTRY.stateName, CLOCK_TIME, records)
        )
        assertTrue(plan.rejections.isEmpty())
        assertEquals(listOf("A synthetic bill 1", null), plan.records.map { it.title })
        assertEquals(contentHash(clean), plan.records.first().contentHash)
    }

    /** L373: `\r`, U+2028 and U+0085 in a title become one space; the record is kept. */
    @Test
    fun lineBreaksOtherThanNewlineBecomeOneSpaceInATitle() = runTest {
        val titles = listOf(
            "one\rtwo",
            "one" + 0x2028.toChar() + "two",
            "one" + 0x85.toChar() + "two"
        )
        for (title in titles) {
            val bill = Triple("ocd-bill/synthetic-0001", "AB1", title)
            val result = client(FakeTransport(listOf(bill))).collect(1)
            assertNull(result.failureClass)
            assertEquals("one two", result.records.single().title)
        }
    }

    /** Seven wanted with pages of five gives two requests and seven records. */
    @Test
    fun collectionStopsAtTheWantedCount() = runTest {
        val transport = FakeTransport(BILLS)
        val result = client(transport).collect(7)
        assertEquals(7, result.records.size)
        assertEquals(2, transport.calls.size)
    }

    /** A bill with no title gives a record with no title. */
    @Test
    fun absentTitleIsLeftOut() = runTest {
        val records = client(FakeTransport(BILLS)).collect(12).records
        assertNull(records[11].title)
    }

    /** The same id twice in one run is a named failure. */
    @Test
    fun duplicateIdsStopTheRun() = runTest {
        val result = client(FakeTransport(listOf(BILLS[0], BILLS[0]))).collect(2)
        assertEquals("duplicate_ids", result.failureClass)
    }

    /** Malformed bulk rows get the model's classes (design §5). */
    @Test
    fun malformedBulkRowsFollowTheModel() = runTest {
        val header = "synthetic_bill_id,synthetic_identifier,synthetic_title,synthetic_extra\r\n"
        val cases = listOf<Triple<String, String?, String?>>(
            Triple("\r\nocd-bill/synthetic-0001,AB1,t,x\r\n", null, "t"),
            Triple("ocd-bill/synthetic-0001,AB1,t,x,extra\r\n", null, "t"),
            Triple("ocd-bill/synthetic-0001,AB1\r\n", null, null),
            Triple("ocd-bill/synthetic-0001\r\n", "missing_field", null),
            // An open quote takes in the rest of the text and is saved.
            Triple("ocd-bill/synthetic-0001,AB1,\"open title", null, "open title"),
            Triple("ocd-bill/synthetic-0001,AB1,\"open title\r\n", null, "open title"),
            Triple(
                "ocd-bill/synthetic-0001,AB1,t,x\r\nocd-bill/synthetic-0002,AB2,\"open\r\n",
                null,
                "t"
            ),
            // The field limit, and a bad field after the wanted row still fails.
            Triple("ocd-bill/synthetic-0001,AB1,$AT_LIMIT,x\r\n", null, AT_LIMIT),
            Triple("ocd-bill/synthetic-0001,AB1,${AT_LIMIT}a,x\r\n", "bad_data", null),
            Triple(
                "ocd-bill/synthetic-0001,AB1,t,x\r\nocd-bill/synthetic-0002,AB2,${AT_LIMIT}a,x\r\n",
                "bad_data",
                null
            )
        )
        for ((rows, failure, title) in cases) {
            val bulk = BulkFile((header + rows).toByteArray(Charsets.UTF_8), OBTAINED_AT)
            val limited = FakeTransport(BILLS, HttpReply(429, ByteArray(0)))
            val result = client(limited).collect(1, bulk)
            assertEquals(failure, result.failureClass)
            assertEquals(CollectPath.BULK, result.path)
            if (failure == null) {
                assertEquals(title, result.records.single().title)
            } else {
                assertTrue(result.records.isEmpty())
            }
        }
    }

    /** A mapped name must appear exactly once; others may repeat. */
    @Test
    fun aRepeatedMappedHeaderNameIsRefused() = runTest {
        val cases = listOf(
            "synthetic_bill_id,synthetic_identifier,synthetic_title,synthetic_title\r\n" to
                "bulk_unmapped",
            "synthetic_bill_id,synthetic_identifier,synthetic_title,x,x\r\n" to null
        )
        for ((header, failure) in cases) {
            val text = header + "ocd-bill/synthetic-0001,AB1,t,t\r\n"
            val bulk = BulkFile(text.toByteArray(Charsets.UTF_8), OBTAINED_AT)
            val limited = FakeTransport(BILLS, HttpReply(429, ByteArray(0)))
            val result = client(limited).collect(1, bulk)
            assertEquals(failure, result.failureClass)
            assertEquals(CollectPath.BULK, result.path)
        }
    }

    /** The limit is the model's `BULK_FIELD_LIMIT`, Python's csv default. */
    @Test
    fun theFieldLimitIsPythonsDefault() {
        assertEquals(131072, BulkReader.FIELD_LIMIT)
    }

    @Test
    fun onlyHttpsToTheApiHostIsAllowed() {
        val refused = listOf(
            "http://v3.openstates.org/bills",
            "https://openstates.org/bills",
            "https://v3.openstates.org:8443/bills",
            "https://v3.openstates.org/bills?apikey=x"
        )
        for (url in refused) assertFalse(OpenStatesClient.isAllowedAddress(url))
    }
}
