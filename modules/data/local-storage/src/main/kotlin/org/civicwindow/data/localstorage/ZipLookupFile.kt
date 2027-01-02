package org.civicwindow.data.localstorage

import java.nio.charset.CharacterCodingException
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.doubleOrNull

// The folder keeps the name apart from the resources of other libraries in the app.
private const val PACKED_FILE = "/civicwindow/zip_lookup.json"
private const val LOOKUP_FORMAT = "civicwindow-zip-lookup"
private const val LOOKUP_VERSION = "v0.1"

// What JSON allows without quotes, and what it allows inside them.
private val UNQUOTED = Regex(
    "true|false|null|-?(0|[1-9][0-9]*)(\\.[0-9]+)?([eE][+-]?[0-9]+)?"
)
private val QUOTED = Regex("[^\\x00-\\x1F]*")

/**
 * What the ZIP lookup file holds. [places] is the list of the supported places, in the order of
 * the file. The screen shows [limits], [notice] and [credits] once, word for word.
 */
class ZipLookupFile internal constructor(
    val lookup: ZipLookup,
    val places: List<ZipPlace>,
    val limits: String,
    val notice: String,
    val credits: List<String>
)

/**
 * Reads the lookup file that is packed with this module, `connectors/registry/zip_lookup.json`.
 *
 * Each call reads the whole file, so call it once, and not on the main thread. The status of the
 * decision record that the file names is not read.
 *
 * @throws IllegalArgumentException with the text `lookup_unavailable` if the file is missing,
 * empty, not JSON, of another format or version, or does not hold together. That never means that
 * no place is supported.
 */
fun readZipLookup(): ZipLookupFile = parseZipLookup(packedZipLookup()?.let(::utf8TextOf))

/** The bytes of the packed file, or null when it is missing. */
internal fun packedZipLookup(): ByteArray? =
    ZipLookup::class.java.getResourceAsStream(PACKED_FILE)?.use { it.readBytes() }

/** The bytes as text, or null when a byte isn't UTF-8. */
internal fun utf8TextOf(bytes: ByteArray): String? = try {
    bytes.decodeToString(throwOnInvalidSequence = true)
} catch (_: CharacterCodingException) {
    null
}

internal fun parseZipLookup(text: String?): ZipLookupFile {
    val root = usable(treeOf(usable(text)) as? JsonObject)
    requireUsable(root.text("format") == LOOKUP_FORMAT && root.text("version") == LOOKUP_VERSION)
    val places = root.list("jurisdictions").map(::placeOf)
    val zips = root.node("zips").mapValues { (_, items) ->
        usable(items as? JsonArray).map(::shareOf)
    }
    val source = root.node("source")
    val credits = source.list("files").map { usable(it as? JsonObject).text("credit") }
    requireUsable(credits.isNotEmpty())
    return ZipLookupFile(
        lookup = ZipLookup(places, zips),
        places = places,
        limits = source.text("limits"),
        notice = source.text("notice"),
        credits = credits
    )
}

private fun treeOf(text: String): JsonElement? = try {
    Json.parseToJsonElement(text).takeIf(::isStrict)
} catch (_: SerializationException) {
    null
}

/**
 * True when each value is one that JSON allows. The library also reads unquoted words, numbers
 * such as `.5`, and a raw tab or line break inside quotes. No text of this file needs a tab or a
 * line break, so an escaped one is refused as well.
 */
private fun isStrict(element: JsonElement): Boolean = when (element) {
    is JsonArray -> element.all(::isStrict)
    is JsonObject -> element.all { (key, value) -> QUOTED.matches(key) && isStrict(value) }
    is JsonPrimitive -> (if (element.isString) QUOTED else UNQUOTED).matches(element.content)
}

private fun placeOf(item: JsonElement): ZipPlace {
    val entry = usable(item as? JsonObject)
    val kind = entry.text("kind")
    return ZipPlace(
        key = entry.text("key"),
        name = entry.text("name"),
        kind = usable(PlaceKind.entries.find { it.text == kind }),
        state = entry.text("state")
    )
}

private fun shareOf(item: JsonElement): ZipShare {
    val entry = usable(item as? JsonObject)
    val share = usable(entry["share"] as? JsonPrimitive)
    requireUsable(!share.isString)
    return ZipShare(entry.text("j"), usable(share.doubleOrNull))
}

private fun <T : Any> usable(value: T?): T = requireNotNull(value) { LOOKUP_UNAVAILABLE }

private fun JsonObject.text(key: String): String {
    val value = usable(this[key] as? JsonPrimitive)
    requireUsable(value.isString && value.content.isNotBlank())
    return value.content
}

private fun JsonObject.list(key: String): JsonArray = usable(this[key] as? JsonArray)

private fun JsonObject.node(key: String): JsonObject = usable(this[key] as? JsonObject)
