package org.civicwindow.data.statelegislative

import java.net.URI
import java.net.URLEncoder
import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.intOrNull
import org.civicwindow.data.normalization.ConnectorRecord

// No network call: the transport is injected. java.net.URI and URLEncoder only parse and encode
// text; no socket or connection class is imported.
//
// KeyProvider -> ApiClient --(limited)--> BulkReader -> mapper -> L327 records -> L330 step
// The rules are open_states_model.py's Connector.collect.

/** The end of one collection. An empty list with no failure is a success with no records. */
data class OpenStatesResult(
    val records: List<ConnectorRecord>,
    val failureClass: String?,
    val path: CollectPath
)

class OpenStatesClient(
    private val entry: OpenStatesEntry,
    private val keyProvider: KeyProvider,
    private val transport: HttpTransport,
    private val clock: UtcClock,
    private val columns: BulkColumns? = BulkColumns.OPEN_STATES_CSV
) {
    init {
        val texts = listOf(entry.stateName, entry.jurisdiction, entry.session)
        if (texts.any { !OpenStatesMapper.textLine.matches(it) } || entry.pageSize < 1) {
            throw OpenStatesException(FailureClass.BAD_ENTRY)
        }
    }

    /**
     * No key: `no_key`, no request. HTTP 429: no retry; [bulk] supplies the records, or with no
     * bulk the result is `http_429` with path `none`. 401 and 403 never fall back. Any other
     * failure keeps the API records found before it.
     */
    suspend fun collect(wanted: Int, bulk: BulkFile? = null): OpenStatesResult {
        val key = keyProvider.key()
        if (key.isNullOrBlank()) {
            return OpenStatesResult(emptyList(), FailureClass.NO_KEY, CollectPath.NONE)
        }
        if (wanted < 1) return OpenStatesResult(emptyList(), null, CollectPath.API)
        val records = mutableListOf<ConnectorRecord>()
        try {
            readApi(key, wanted, records)
        } catch (error: OpenStatesException) {
            if (error.failureClass != FailureClass.http(FailureClass.LIMITED_STATUS)) {
                return OpenStatesResult(records.toList(), error.failureClass, CollectPath.API)
            }
            if (bulk == null) {
                return OpenStatesResult(emptyList(), error.failureClass, CollectPath.NONE)
            }
            return try {
                OpenStatesResult(
                    BulkReader.read(entry, bulk, wanted, columns),
                    null,
                    CollectPath.BULK
                )
            } catch (bulkError: OpenStatesException) {
                OpenStatesResult(emptyList(), bulkError.failureClass, CollectPath.BULK)
            }
        }
        return OpenStatesResult(records.toList(), null, CollectPath.API)
    }

    private suspend fun readApi(key: String, wanted: Int, records: MutableList<ConnectorRecord>) {
        val size = minOf(entry.pageSize, wanted)
        val seen = mutableSetOf<String>()
        var page = 1
        while (records.size < wanted) {
            val reply = parseJson(send(pageUrl(page, size), key))
            val retrievedAt = clock.now()
            val obj = reply as? JsonObject
                ?: throw OpenStatesException(FailureClass.UNEXPECTED_SHAPE)
            val results = obj["results"] as? JsonArray
            val pagination = obj["pagination"] as? JsonObject
            if (results == null || pagination == null || results.size > size) {
                throw OpenStatesException(FailureClass.UNEXPECTED_SHAPE)
            }
            for (item in results.take(wanted - records.size)) {
                val record = OpenStatesMapper.map(entry, rawBill(item), retrievedAt)
                if (!seen.add(record.sourceId!!)) {
                    throw OpenStatesException(FailureClass.DUPLICATE_IDS)
                }
                records.add(record)
            }
            val maxPage = (pagination["max_page"] as? JsonPrimitive)?.intOrNull
            if (results.isEmpty() || maxPage == null || page >= maxPage) break
            page += 1
        }
    }

    /** One GET with the key in the header only. A 3xx is refused, never followed. */
    private suspend fun send(url: String, key: String): ByteArray {
        if (!isAllowedAddress(url)) throw OpenStatesException(FailureClass.UNEXPECTED_SHAPE)
        val reply = try {
            transport.send(HttpRequest(url, mapOf(KEY_HEADER to key)))
        } catch (error: TransportException) {
            throw OpenStatesException(FailureClass.NETWORK_ERROR)
        }
        if (reply.status in 300..399) throw OpenStatesException(FailureClass.REDIRECT_REFUSED)
        if (reply.status != 200) throw OpenStatesException(FailureClass.http(reply.status))
        return reply.body
    }

    private fun pageUrl(page: Int, perPage: Int): String {
        val query = listOf(
            "jurisdiction" to entry.jurisdiction,
            "session" to entry.session,
            "page" to page.toString(),
            "per_page" to perPage.toString()
        ).joinToString("&") { (name, value) -> "$name=${encode(value)}" }
        return "$API_ROOT/bills?$query"
    }

    companion object {
        private val json = Json

        private fun encode(value: String): String =
            URLEncoder.encode(value, "UTF-8").replace("+", "%20")

        /** HTTPS to the API host only, no port, no user part, no `apikey` query. */
        fun isAllowedAddress(url: String): Boolean {
            val uri = try {
                URI(url)
            } catch (error: java.net.URISyntaxException) {
                return false
            }
            if (uri.scheme != "https" || uri.host != API_HOST) return false
            if (uri.port != -1 || uri.userInfo != null) return false
            val names = (uri.rawQuery ?: "").split("&").map { it.substringBefore("=").lowercase() }
            return "apikey" !in names
        }

        internal fun decodeUtf8(bytes: ByteArray): String {
            val decoder = Charsets.UTF_8.newDecoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
            val text = try {
                decoder.decode(ByteBuffer.wrap(bytes)).toString()
            } catch (error: CharacterCodingException) {
                throw OpenStatesException(FailureClass.BAD_DATA)
            }
            return text.removePrefix("\uFEFF")
        }

        private fun parseJson(body: ByteArray) = try {
            json.parseToJsonElement(decodeUtf8(body))
        } catch (error: SerializationException) {
            throw OpenStatesException(FailureClass.BAD_DATA)
        }

        private fun rawBill(item: Any): RawBill {
            val bill = item as? JsonObject
                ?: throw OpenStatesException(FailureClass.UNEXPECTED_SHAPE)
            return RawBill(text(bill, "id"), text(bill, "identifier"), text(bill, "title"))
        }

        private fun text(bill: JsonObject, name: String): String? {
            val value = bill[name] ?: return null
            if (value is JsonNull) return null
            val primitive = value as? JsonPrimitive
            if (primitive == null || !primitive.isString) {
                throw OpenStatesException(FailureClass.UNEXPECTED_SHAPE)
            }
            return primitive.content
        }
    }
}

/** Reads the first `wanted` rows of the bulk CSV, in file order (RFC 4180 quoting). */
object BulkReader {
    fun read(
        entry: OpenStatesEntry,
        bulk: BulkFile,
        wanted: Int,
        columns: BulkColumns?
    ): List<ConnectorRecord> {
        if (columns == null) throw OpenStatesException(FailureClass.BULK_UNMAPPED)
        val rows = parseCsv(OpenStatesClient.decodeUtf8(bulk.data))
        val header = rows.firstOrNull() ?: throw OpenStatesException(FailureClass.BULK_UNMAPPED)
        val wantedColumns = listOf(columns.id, columns.identifier, columns.title)
        // Each mapped name must appear exactly once; a missing or repeated one is
        // `bulk_unmapped`, as in the model, so no side picks a column by position.
        if (wantedColumns.any { name -> header.count { it == name } != 1 }) {
            throw OpenStatesException(FailureClass.BULK_UNMAPPED)
        }
        val idAt = header.indexOf(columns.id)
        val identifierAt = header.indexOf(columns.identifier)
        val titleAt = header.indexOf(columns.title)
        val records = mutableListOf<ConnectorRecord>()
        val seen = mutableSetOf<String>()
        // Malformed rows as the model's csv.DictReader reads them (design §5). An empty
        // line is skipped; a short row's missing cells are absent (no id or identifier:
        // `missing_field`; no title: left out); cells past the header are ignored.
        for (row in rows.drop(1)) {
            if (records.size >= wanted) break
            if (row.isEmpty()) continue
            val bill = RawBill(
                row.getOrNull(idAt),
                row.getOrNull(identifierAt),
                row.getOrNull(titleAt)
            )
            val record = OpenStatesMapper.map(entry, bill, bulk.obtainedAt)
            if (!seen.add(record.sourceId!!)) throw OpenStatesException(FailureClass.DUPLICATE_IDS)
            records.add(record)
        }
        return records
    }

    /**
     * Python's `csv.field_size_limit()` default: a field of more code points is `bad_data` in the
     * model, so it is here too.
     */
    internal const val FIELD_LIMIT = 131072

    /**
     * Splits CSV text into rows of fields, read as Python's non-strict csv reader reads it.
     * - An empty line gives an empty row, which [read] skips, as Python gives `[]`.
     * - A quote left open takes in the rest of the text, line breaks included, and is saved as
     *   the last field at the end, as Python's non-strict reader does.
     * - A field of more than [FIELD_LIMIT] code points is `bad_data`. It is the only
     *   failure, and the whole text is parsed first, as the model now reads every row first.
     */
    internal fun parseCsv(text: String): List<List<String>> {
        val rows = mutableListOf<List<String>>()
        var row = mutableListOf<String>()
        val field = StringBuilder()
        var fieldPoints = 0
        var quoted = false
        var lineStarted = false

        // Python counts code points; a low surrogate is the second half of one already counted.
        fun add(c: Char) {
            if (!Character.isLowSurrogate(c)) {
                if (fieldPoints >= FIELD_LIMIT) throw OpenStatesException(FailureClass.BAD_DATA)
                fieldPoints++
            }
            field.append(c)
        }

        fun endField() {
            row.add(field.toString())
            field.clear()
            fieldPoints = 0
        }

        var i = 0
        while (i < text.length) {
            val c = text[i]
            when {
                quoted && c == '"' && i + 1 < text.length && text[i + 1] == '"' -> {
                    add('"')
                    i++
                }

                quoted && c == '"' -> quoted = false

                quoted -> add(c)

                c == '"' && field.isEmpty() -> {
                    quoted = true
                    lineStarted = true
                }

                c == ',' -> {
                    endField()
                    lineStarted = true
                }

                c == '\r' && i + 1 < text.length && text[i + 1] == '\n' -> {}

                c == '\n' || c == '\r' -> {
                    if (lineStarted) {
                        endField()
                        rows.add(row)
                    } else {
                        rows.add(emptyList())
                    }
                    row = mutableListOf()
                    lineStarted = false
                }

                else -> {
                    add(c)
                    lineStarted = true
                }
            }
            i++
        }
        // An open quote here is not a failure: `lineStarted` is set, so its field is saved.
        if (lineStarted) {
            row.add(field.toString())
            rows.add(row)
        }
        return rows
    }
}
