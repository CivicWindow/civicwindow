package org.civicwindow.data.legistar

import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/**
 * The one property read from a reply's object. It is required and has no default.
 *
 * It is a [JsonPrimitive] and not a Long, so that a quoted number can be told from a number.
 */
@Serializable
private data class MatterReply(
    @SerialName("MatterId") val matterId: JsonPrimitive
)

/**
 * Parses a reply with kotlinx.serialization.
 *
 * The body is read into a tree first, and each element is checked before it is decoded, so
 * that a missing MatterId keeps its own result. Nothing is thrown and nothing is logged.
 */
class JsonReplyParser : LegistarReplyParser {
    private val json =
        Json {
            ignoreUnknownKeys = true
            isLenient = false
            coerceInputValues = false
        }

    override fun parse(body: ByteArray): ParsedReply {
        val text = decodeUtf8(body)?.removePrefix(BYTE_ORDER_MARK)
        // The depth is checked before the parse, which could overflow the stack.
        if (text == null || isTooDeep(text)) return ParsedReply.NotJson
        val tree = readTree(text)
        return when {
            tree == null || !hasOnlyJsonLiterals(tree) -> ParsedReply.NotJson
            tree !is JsonArray -> ParsedReply.NotAList
            else -> ParsedReply.Page(tree.map(::itemOf))
        }
    }

    private fun decodeUtf8(body: ByteArray): String? =
        try {
            Charsets.UTF_8
                .newDecoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
                .decode(ByteBuffer.wrap(body))
                .toString()
        } catch (_: CharacterCodingException) {
            null
        }

    /** True when arrays and objects are nested deeper than [MAX_DEPTH]. */
    private fun isTooDeep(text: String): Boolean {
        var depth = 0
        var inString = false
        var escaped = false
        for (char in text) {
            when {
                escaped -> escaped = false
                inString && char == '\\' -> escaped = true
                char == '"' -> inString = !inString
                inString -> Unit
                char == '[' || char == '{' -> if (++depth > MAX_DEPTH) return true
                char == ']' || char == '}' -> depth--
            }
        }
        return false
    }

    private fun readTree(text: String): JsonElement? =
        try {
            json.parseToJsonElement(text)
        } catch (_: SerializationException) {
            null
        } catch (_: IllegalArgumentException) {
            null
        }

    /**
     * True when every unquoted value is true, false, null or a JSON number.
     *
     * The tree reader may accept other unquoted words (unverified), so this does not rely on it.
     */
    private fun hasOnlyJsonLiterals(element: JsonElement): Boolean =
        when (element) {
            is JsonArray -> element.all(::hasOnlyJsonLiterals)
            is JsonObject -> element.values.all(::hasOnlyJsonLiterals)
            JsonNull -> true
            is JsonPrimitive ->
                element.isString ||
                    element.content == "true" ||
                    element.content == "false" ||
                    NUMBER.matches(element.content)
        }

    private fun itemOf(element: JsonElement): ParsedItem {
        if (element !is JsonObject) return ParsedItem.NotAnObject
        if ("MatterId" !in element) return ParsedItem.NoMatterId
        val matterId = decode(element)?.matterId
        if (matterId == null || matterId.isString) return ParsedItem.OtherMatterId
        // A flag, null, a fraction and an exponent do not match; too large a number gives null.
        val value = matterId.content.takeIf(WHOLE_NUMBER::matches)?.toLongOrNull()
        return if (value == null) ParsedItem.OtherMatterId else ParsedItem.WholeMatterId(value)
    }

    private fun decode(element: JsonObject): MatterReply? =
        try {
            json.decodeFromJsonElement(MatterReply.serializer(), element)
        } catch (_: SerializationException) {
            null
        } catch (_: IllegalArgumentException) {
            null
        }

    private companion object {
        const val BYTE_ORDER_MARK = "﻿"
        const val MAX_DEPTH = 64
        val WHOLE_NUMBER = Regex("-?(0|[1-9][0-9]*)")
        val NUMBER = Regex("-?(0|[1-9][0-9]*)(\\.[0-9]+)?([eE][+-]?[0-9]+)?")
    }
}
