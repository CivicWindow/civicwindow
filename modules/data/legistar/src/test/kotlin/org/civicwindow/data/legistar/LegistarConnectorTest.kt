package org.civicwindow.data.legistar

import java.time.Instant
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Offline tests of [LegistarConnector] over fake ports.
 *
 * Every name and reply here is synthetic. A test named after a fixture feeds the already
 * parsed form of `connectors/fixtures/legistar_connector_<name>.json`; it does not read the
 * file. One test runs the connector over the real [JsonReplyParser]. The client and the host
 * are made up.
 */
class LegistarConnectorTest {
    private class Request(val url: String, val timeoutMillis: Long, val readLimit: Int)

    private val replies = ArrayDeque<TransportResult>()
    private val parsed = mutableMapOf<String, ParsedReply>()
    private val requests = mutableListOf<Request>()
    private val pauses = mutableListOf<Double>()

    // Half a second in: a time printed with its fraction would not match the whole seconds.
    private var now = Instant.parse("2030-01-01T00:00:00.500Z")

    // One shared time: a reply takes two seconds and a pause takes what it asks for.
    private val transport =
        LegistarTransport { url, timeoutMillis, readLimit ->
            requests.add(Request(url, timeoutMillis, readLimit))
            now = now.plusSeconds(2)
            replies.removeFirst()
        }
    private val parser = LegistarReplyParser { body -> parsed.getValue(String(body)) }
    private val clock = LegistarClock { now }
    private val pause =
        LegistarPause { seconds ->
            pauses.add(seconds)
            now = now.plusMillis((seconds * 1000).toLong())
        }

    private fun entry(health: HealthPolicy = HealthPolicy(pageSize = 3)) = RegistryEntry(
        client = "examplecity",
        apiRoot = "https://example.invalid/v1",
        municipality = "Synthetic Example City",
        authority = "SYNTHETIC authority text",
        accessMethod = "legistar-web-api-no-token",
        version = "v0.1",
        owner = "Data Integration/Platform",
        healthPolicy = health
    )

    private fun connector(entry: RegistryEntry = entry()) =
        LegistarConnector(entry, transport, parser, clock, pause)

    private fun collect(wanted: Int, entry: RegistryEntry = entry()) =
        connector(entry).collect(wanted)

    private fun answer(reply: ParsedReply) {
        val key = "reply-${parsed.size}"
        parsed[key] = reply
        replies.add(TransportResult.Reply(200, key.toByteArray()))
    }

    private fun page(vararg ids: Long) =
        answer(ParsedReply.Page(ids.map { ParsedItem.WholeMatterId(it) }))

    private fun status(code: Int, location: String? = null) {
        replies.add(TransportResult.Reply(code, location = location))
    }

    private fun failed(failure: TransportFailure) {
        replies.add(TransportResult.Failed(failure))
    }

    private fun assertResult(
        result: LegistarResult,
        ids: List<String>,
        attempts: Int,
        failure: String?
    ) {
        assertEquals(ids, result.records.map { it.sourceId })
        assertEquals(attempts, result.attempts)
        assertEquals(failure, result.failure?.code)
    }

    private val threeIds = listOf("9100001", "9100002", "9100003")

    private fun threeMatters() = page(9100001, 9100002, 9100003)

    // One test for each fixture.

    @Test
    fun fixturePageOfMatters() {
        threeMatters()

        assertResult(collect(3), threeIds, 1, null)
    }

    @Test
    fun fixtureLastShortPage() {
        threeMatters()
        page(9100004, 9100005)

        assertResult(collect(5), threeIds + listOf("9100004", "9100005"), 2, null)
    }

    @Test
    fun fixtureEmptyPage() {
        threeMatters()
        page()

        assertResult(collect(5), threeIds, 2, null)
    }

    @Test
    fun fixtureTimeout() {
        repeat(3) { failed(TransportFailure.TIMEOUT) }

        assertResult(collect(3), emptyList(), 3, "timeout")
    }

    @Test
    fun fixtureHttp401() {
        status(401)

        assertResult(collect(3), emptyList(), 1, "http_401")
    }

    @Test
    fun fixtureHttp403() {
        status(403)

        assertResult(collect(3), emptyList(), 1, "http_403")
    }

    @Test
    fun fixtureHttp429ThenPage() {
        status(429)
        threeMatters()

        assertResult(collect(3), threeIds, 2, null)
    }

    @Test
    fun fixtureHttp500() {
        repeat(3) { status(500) }

        assertResult(collect(3), emptyList(), 3, "http_500")
    }

    @Test
    fun fixtureMalformedReply() {
        answer(ParsedReply.NotJson)

        assertResult(collect(3), emptyList(), 1, "bad_data")
    }

    @Test
    fun fixtureDuplicateId() {
        page(9100001, 9100002, 9100002)

        assertResult(collect(3), listOf("9100001", "9100002"), 1, "duplicate_ids")
    }

    // One test for each row of the empty-answer table.

    /** Also the test of the fixture `legistar_connector_empty_first_page.json`. */
    @Test
    fun anEmptyFirstPageIsAnsweredWithNothing() {
        page()

        val result = collect(5)

        assertResult(result, emptyList(), 1, null)
        assertTrue(result.answeredWithNothing)
    }

    @Test
    fun recordsThenAnEmptyPageAreNotNothingAndNotAFailure() {
        threeMatters()
        page()

        val result = collect(5)

        assertResult(result, threeIds, 2, null)
        assertFalse(result.answeredWithNothing)
    }

    @Test
    fun aFailureKeepsTheRecordsMappedBeforeIt() {
        threeMatters()
        status(404)

        val result = collect(5)

        assertResult(result, threeIds, 2, "http_404")
        assertFalse(result.answeredWithNothing)
    }

    @Test
    fun aFailureWithNoRecordsIsNotNothing() {
        status(404)

        assertFalse(collect(5).answeredWithNothing)
    }

    // The error table and the retry rule.

    @Test
    fun eachClassHasTheNameAndRetryDecisionOfTheDesign() {
        val table =
            listOf(
                Triple(FailureClass.Timeout, "timeout", true),
                Triple(FailureClass.NetworkError, "network_error", true),
                Triple(FailureClass.IncompleteResponse, "incomplete_response", true),
                Triple(FailureClass.Http(429), "http_429", true),
                Triple(FailureClass.Http(500), "http_500", true),
                Triple(FailureClass.Http(503), "http_503", true),
                Triple(FailureClass.Http(401), "http_401", false),
                Triple(FailureClass.Http(403), "http_403", false),
                Triple(FailureClass.Http(404), "http_404", false),
                Triple(FailureClass.NotHttps, "not_https", false),
                Triple(FailureClass.ResponseTooLarge, "response_too_large", false),
                Triple(FailureClass.BadData, "bad_data", false),
                Triple(FailureClass.UnexpectedShape, "unexpected_shape", false),
                Triple(FailureClass.MissingField, "missing_field", false),
                Triple(FailureClass.DuplicateIds, "duplicate_ids", false),
                Triple(FailureClass.OrderViolation, "order_violation", false),
                Triple(FailureClass.EmptyList, "empty_list", false),
                Triple(FailureClass.BadEntry, "bad_entry", false)
            )
        for ((failure, code, retried) in table) {
            assertEquals(code, failure.code)
            assertEquals(code, retried, failure.isRetried)
        }
    }

    @Test
    fun aNetworkErrorAndACutReplyAreRetried() {
        failed(TransportFailure.NETWORK_ERROR)
        failed(TransportFailure.INCOMPLETE_RESPONSE)
        threeMatters()

        assertResult(collect(3), threeIds, 3, null)
    }

    @Test
    fun theRetryLimitIsCountedForEachPage() {
        status(500)
        threeMatters()
        status(500)
        status(500)
        page(9100004)

        assertResult(collect(4), threeIds + "9100004", 5, null)
    }

    @Test
    fun noRetryIsMadeWhenTheEntryAllowsNone() {
        status(500)

        val result = collect(3, entry(HealthPolicy(maxRetries = 0)))

        assertResult(result, emptyList(), 1, "http_500")
    }

    @Test
    fun anEntryThatAllowsTenRetriesIsUsable() {
        repeat(11) { status(500) }

        val result = collect(3, entry(HealthPolicy(maxRetries = 10, pageSize = 3)))

        assertResult(result, emptyList(), 11, "http_500")
        assertEquals(11, requests.size)
        assertEquals(List(10) { 1.0 }, pauses)
    }

    // The pause.

    @Test
    fun thereIsNoPauseBeforeTheFirstRequest() {
        threeMatters()

        collect(3)

        assertEquals(emptyList<Double>(), pauses)
    }

    @Test
    fun aPauseComesBeforeEveryLaterRequest() {
        repeat(3) { status(500) }

        collect(3)

        assertEquals(listOf(1.0, 1.0), pauses)
    }

    @Test
    fun thePauseOfTheEntryIsUsedBeforeARetry() {
        status(500)
        page(9100001)

        collect(1, entry(HealthPolicy(pauseSeconds = 2.0, pageSize = 3)))

        assertEquals(listOf(2.0), pauses)
    }

    @Test
    fun aSecondCollectionPausesBeforeItsFirstRequest() {
        threeMatters()
        threeMatters()
        val connector = connector()

        connector.collect(3)
        connector.collect(3)

        assertEquals(listOf(1.0), pauses)
    }

    // Paging, the transport's limits and the mapping.

    @Test
    fun aSecondPageAsksForTheRestAndSkipsTheRecordsHeld() {
        threeMatters()
        page(9100004, 9100005)

        collect(5)

        val address = "https://example.invalid/v1/examplecity/matters" +
            "?\$filter=MatterId%20gt%200&\$orderby=MatterId%20asc"
        assertEquals(
            listOf("$address&\$top=3&\$skip=0", "$address&\$top=2&\$skip=3"),
            requests.map { it.url }
        )
    }

    @Test
    fun theTransportIsGivenTheTimeoutAndOneByteMoreThanTheCap() {
        threeMatters()

        collect(3)

        assertEquals(30_000L, requests.single().timeoutMillis)
        assertEquals(20_000_001, requests.single().readLimit)
    }

    @Test
    fun aTinyTimeoutIsNeverRoundedToZero() {
        threeMatters()

        collect(3, entry(HealthPolicy(timeoutSeconds = 0.0001, pageSize = 3)))

        assertEquals(1L, requests.single().timeoutMillis)
    }

    @Test
    fun aRecordHoldsTheFourFieldsAndTheTimeAfterTheReply() {
        page(9100001)

        val result = collect(1)

        assertEquals(
            LegistarRecord(
                municipality = "Synthetic Example City",
                sourceId = "9100001",
                sourceLink = "https://example.invalid/v1/examplecity/matters/9100001",
                retrievedAt = "2030-01-01T00:00:02Z"
            ),
            result.records.single()
        )
        assertNull(result.failure)
    }

    @Test
    fun nothingWantedSendsNoRequest() {
        val result = collect(0)

        assertResult(result, emptyList(), 0, null)
        assertFalse(result.answeredWithNothing)
        assertTrue(requests.isEmpty())
    }

    // HTTPS, redirects and the size cap.

    @Test
    fun aRedirectThatLeavesHttpsIsRefused() {
        status(302, "http://example.invalid/elsewhere")

        assertResult(collect(3), emptyList(), 1, "not_https")
        assertEquals(1, requests.size)
    }

    @Test
    fun anHttpsRedirectIsFollowedAfterAPause() {
        status(302, "/v1/moved")
        threeMatters()

        assertResult(collect(3), threeIds, 1, null)
        assertEquals("https://example.invalid/v1/moved", requests[1].url)
        assertEquals(listOf(1.0), pauses)
    }

    @Test
    fun everyRedirectStatusIsFollowedToItsTarget() {
        for (code in listOf(301, 303, 307, 308)) {
            requests.clear()
            status(code, "/v1/moved")
            page(9100001)

            val result = collect(1)

            assertResult(result, listOf("9100001"), 1, null)
            assertEquals("status $code", 2, requests.size)
            assertEquals("status $code", "https://example.invalid/v1/moved", requests[1].url)
        }
    }

    @Test
    fun aRedirectToAnotherHttpsHostIsFollowed() {
        status(302, "https://other.invalid/v1/moved")
        page(9100001)

        val result = collect(1)

        assertResult(result, listOf("9100001"), 1, null)
        assertEquals("https://other.invalid/v1/moved", requests[1].url)
        val link = "${entry().apiRoot}/${entry().client}/matters/9100001"
        assertEquals(link, result.records.single().sourceLink)
    }

    @Test
    fun aRedirectWithAnUnusableTargetIsItsStatus() {
        status(302, "https://example.invalid/not a path")

        assertResult(collect(3), emptyList(), 1, "http_302")
        assertEquals(1, requests.size)
    }

    @Test
    fun aRedirectWithNoTargetIsItsStatus() {
        status(302)

        assertResult(collect(3), emptyList(), 1, "http_302")
    }

    @Test
    fun redirectsStopAtTheLimit() {
        repeat(11) { status(302, "/v1/again") }

        assertResult(collect(3), emptyList(), 1, "http_302")
        assertEquals(11, requests.size)
    }

    @Test
    fun aBodyOverTheCapIsRefusedAndNotRetried() {
        replies.add(TransportResult.Reply(200, ByteArray(4)))

        val result = collect(3, entry(HealthPolicy(maxBodyBytes = 3)))

        assertResult(result, emptyList(), 1, "response_too_large")
    }

    @Test
    fun aBodyOfExactlyTheCapIsAccepted() {
        val body = "exactly-the-cap"
        parsed[body] = ParsedReply.Page(listOf(ParsedItem.WholeMatterId(9100001)))
        replies.add(TransportResult.Reply(200, body.toByteArray()))

        val result =
            collect(1, entry(HealthPolicy(maxBodyBytes = body.toByteArray().size, pageSize = 3)))

        assertResult(result, listOf("9100001"), 1, null)
    }

    // The connector over the real parser.

    @Test
    fun theConnectorNamesEachParserResult() {
        val cases =
            listOf(
                "not json" to FailureClass.BadData,
                "{}" to FailureClass.UnexpectedShape,
                "[1]" to FailureClass.UnexpectedShape,
                "[{}]" to FailureClass.MissingField,
                """[{"MatterId":"5"}]""" to FailureClass.UnexpectedShape
            )
        for ((body, expected) in cases) {
            assertEquals(body, expected, collectOver(body).failure)
        }
        assertEquals(listOf("4"), collectOver("""[{"MatterId":4}]""").records.map { it.sourceId })
    }

    /** One collection of one record by the connector, over the real parser and a fixed reply. */
    private fun collectOver(body: String): LegistarResult {
        val fixed = LegistarTransport { _, _, _ -> TransportResult.Reply(200, body.toByteArray()) }
        val one = entry(HealthPolicy(pageSize = 1))
        return LegistarConnector(one, fixed, JsonReplyParser(), clock, pause).collect(1)
    }

    // Replies and entries that are not usable.

    @Test
    fun aReplyThatIsNotAListIsUnexpected() {
        answer(ParsedReply.NotAList)

        assertResult(collect(3), emptyList(), 1, "unexpected_shape")
    }

    @Test
    fun aPageLongerThanAskedIsRefusedWhole() {
        threeMatters()

        assertResult(collect(2), emptyList(), 1, "unexpected_shape")
    }

    @Test
    fun anItemThatIsNotAnObjectIsUnexpected() {
        answer(ParsedReply.Page(listOf(ParsedItem.NotAnObject)))

        assertResult(collect(3), emptyList(), 1, "unexpected_shape")
    }

    @Test
    fun anIdThatIsNotAWholeNumberIsUnexpected() {
        answer(ParsedReply.Page(listOf(ParsedItem.OtherMatterId)))

        assertResult(collect(3), emptyList(), 1, "unexpected_shape")
    }

    @Test
    fun anIdThatIsNotPositiveIsUnexpected() {
        page(0)

        assertResult(collect(3), emptyList(), 1, "unexpected_shape")
    }

    @Test
    fun aMatterWithNoIdIsAMissingField() {
        answer(ParsedReply.Page(listOf(ParsedItem.NoMatterId)))

        assertResult(collect(3), emptyList(), 1, "missing_field")
    }

    @Test
    fun idsOutOfOrderAreAViolation() {
        page(2, 1)

        assertResult(collect(3), listOf("2"), 1, "order_violation")
    }

    @Test
    fun anUnusableEntryIsRefusedBeforeAnyRequest() {
        val good = entry()
        val unusable =
            listOf(
                good.copy(client = "Example City"),
                good.copy(client = ""),
                good.copy(apiRoot = "http://example.invalid/v1"),
                good.copy(apiRoot = "https://example.invalid/v1/"),
                good.copy(municipality = " "),
                good.copy(authority = " "),
                good.copy(accessMethod = ""),
                good.copy(version = " "),
                good.copy(owner = ""),
                entry(HealthPolicy(pageSize = 0)),
                entry(HealthPolicy(pageSize = 1001)),
                entry(HealthPolicy(maxRetries = -1)),
                entry(HealthPolicy(maxRetries = 11)),
                entry(HealthPolicy(pauseSeconds = 0.5)),
                entry(HealthPolicy(pauseSeconds = Double.NaN)),
                entry(HealthPolicy(pauseSeconds = Double.POSITIVE_INFINITY)),
                entry(HealthPolicy(timeoutSeconds = 0.0)),
                entry(HealthPolicy(timeoutSeconds = Double.NaN)),
                entry(HealthPolicy(timeoutSeconds = Double.POSITIVE_INFINITY)),
                entry(HealthPolicy(maxBodyBytes = 0)),
                entry(HealthPolicy(maxBodyBytes = Int.MAX_VALUE))
            )
        for (candidate in unusable) {
            assertResult(collect(3, candidate), emptyList(), 0, "bad_entry")
        }
        assertTrue(requests.isEmpty())
    }
}
