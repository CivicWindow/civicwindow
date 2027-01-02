package org.civicwindow.data.localstorage

import java.io.File
import java.security.MessageDigest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

private const val REGISTRY = "../../../connectors/registry"

class ZipLookupFileTest {
    @Test
    fun `packs the bytes that git stores`() {
        // A Windows checkout has other line ends than git. On Linux this changes nothing.
        val stored = File("$REGISTRY/zip_lookup.json").readText().replace("\r\n", "\n")
        assertEquals(sha256(stored.encodeToByteArray()), sha256(checkNotNull(packedZipLookup())))
    }

    @Test
    fun `reads the eleven places and the texts`() {
        val file = readZipLookup()
        assertEquals(
            listOf("Austin", "Charlotte", "Houston", "Madison", "Seattle"),
            file.places.filter { it.kind == PlaceKind.CITY }.map { it.name }
        )
        assertEquals(
            listOf("Florida", "Georgia", "North Carolina", "Texas", "Washington", "Wisconsin"),
            file.places.filter { it.kind == PlaceKind.STATE }.map { it.name }
        )
        val note = File("$REGISTRY/zip_lookup_format.md").readLines()
        assertEquals(note.single { it.startsWith("> A ZCTA ") }.removePrefix("> "), file.limits)
        assertEquals(2, file.credits.size)
    }

    @Test
    fun `gives each city and its state for one of its ZIP codes`() {
        val lookup = readZipLookup().lookup
        val expected = mapOf(
            "78701" to listOf("Austin" to "TX", "Texas" to "TX"),
            "28202" to listOf("Charlotte" to "NC", "North Carolina" to "NC"),
            "77002" to listOf("Houston" to "TX", "Texas" to "TX"),
            "53703" to listOf("Madison" to "WI", "Wisconsin" to "WI"),
            "98101" to listOf("Seattle" to "WA", "Washington" to "WA")
        )
        for ((zipCode, places) in expected) {
            val found = lookup.match(zipCode) as ZipResult.Places
            assertEquals(zipCode, places, found.matches.map { it.name to it.state })
        }
    }

    @Test
    fun `reads the same whatever the status of the record is`() {
        for (status in listOf("Proposed", "Accepted", "anything")) {
            assertEquals(listOf("City A"), parseZipLookup(sample(status)).places.map { it.name })
        }
    }

    @Test
    fun `a file that is missing, empty or not JSON is unavailable`() {
        unavailable("missing", null)
        unavailable("empty", "")
        unavailable("not JSON", "{\"format\": ")
        unavailable("not an object", "[]")
    }

    @Test
    fun `a file that is not strict JSON in UTF-8 is unavailable`() {
        unavailable("an unquoted word", sample().replace("\"made-up.md\"", "made-up.md"))
        unavailable("a share without its zero", sample().replace("0.5", ".5"))
        unavailable("a raw tab in a text", sample().replace("Notice.", "Notice.\t"))
        unavailable("text after the object", sample() + "x")
        val bytes = sample().encodeToByteArray()
        assertEquals(sample(), utf8TextOf(bytes))
        bytes[bytes.indexOf('N'.code.toByte())] = 0xFF.toByte()
        unavailable("a byte that is not UTF-8", utf8TextOf(bytes))
    }

    @Test
    fun `another format or version is unavailable`() {
        unavailable("format", sample().replace("civicwindow-zip-lookup", "another"))
        unavailable("version", sample().replace("v0.1", "v0.2"))
    }

    @Test
    fun `a file that does not hold together is unavailable`() {
        unavailable("no place", sample().replace(PLACE, ""))
        unavailable("no ZIP code", sample().replace(ZIP, ""))
        unavailable("an unknown kind", sample().replace("\"city\"", "\"county\""))
        unavailable("an unknown place", sample().replace("\"j\": \"city-a\"", "\"j\": \"x\""))
        unavailable("a share as text", sample().replace("0.5", "\"0.5\""))
        unavailable("no sentence on the limits", sample().replace("\"Limits.\"", "\"\""))
        unavailable("no credit line", sample().replace(CREDIT, ""))
    }

    private fun unavailable(what: String, text: String?) {
        val error = assertThrows(what, IllegalArgumentException::class.java) {
            parseZipLookup(text)
        }
        assertEquals(what, "lookup_unavailable", error.message)
    }

    private fun sha256(bytes: ByteArray): String =
        MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }

    private fun sample(status: String = "Proposed") = """
        {
          "format": "civicwindow-zip-lookup",
          "version": "v0.1",
          "supported_set": {"record": "made-up.md", "blob": "0", "status": "$status"},
          "source": {"limits": "Limits.", "notice": "Notice.", "files": [$CREDIT]},
          "jurisdictions": [$PLACE],
          "zips": {$ZIP}
        }
    """.trimIndent()

    private companion object {
        const val PLACE = """{"key": "city-a", "name": "City A", "kind": "city", "state": "SA"}"""
        const val ZIP = """"00001": [{"j": "city-a", "share": 0.5}]"""
        const val CREDIT = """{"credit": "Credit."}"""
    }
}
