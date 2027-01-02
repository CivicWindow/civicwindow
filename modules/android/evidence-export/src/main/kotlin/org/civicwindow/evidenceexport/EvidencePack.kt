// Enforcement: ktlint and Android Lint check this file in `check` and in the
// `android-static-analysis` job of CI (ADR-0006), which runs for `dev` and `main`; detekt is
// added later.
package org.civicwindow.evidenceexport

import java.math.BigDecimal
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonObjectBuilder
import kotlinx.serialization.json.addJsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import kotlinx.serialization.json.putJsonObject

/** The format name every JSON pack carries. */
const val PACK_FORMAT = "civicwindow-evidence-pack"

/** The version of the pack's format. */
const val PACK_VERSION = "0.1"

private val prettyJson = Json { prettyPrint = true }
private val lineBreak = Regex("\r\n|\r|\n")
private val backticks = Regex("`+")
private const val MARKDOWN_SPECIAL = "\\`*_[]<>&#|~"

/**
 * Writes the entries as a JSON pack.
 *
 * A value that is null is left out. Model output stands apart from what the source says.
 *
 * @param entries the records of the pack, in the order they are written.
 * @return the pack as pretty-printed JSON.
 */
fun evidencePackJson(entries: List<PackEntry>): String {
    val pack = buildJsonObject {
        put("format", PACK_FORMAT)
        put("version", PACK_VERSION)
        putJsonArray("records") {
            for (entry in entries) {
                addJsonObject {
                    put("source", sourceJson(entry))
                    putJsonObject("model_output") {
                        put("classification", classificationJson(entry.classification))
                        put("match", matchJson(entry.match))
                    }
                }
            }
        }
    }
    return prettyJson.encodeToString(JsonElement.serializer(), pack)
}

/**
 * Writes the entries as a Markdown pack, in the words of the draft wording.
 *
 * A value stays on one line with its special characters escaped. A number is written as a plain
 * decimal, without an E. An excerpt keeps its lines in a fenced block.
 *
 * @param entries the records of the pack, in the order they are written.
 * @return the pack as Markdown.
 */
fun evidencePackMarkdown(entries: List<PackEntry>): String {
    val lines = mutableListOf("# ${DraftWording.PAGE_HEADING}")
    entries.forEachIndexed { index, entry ->
        lines += listOf("", "## ${DraftWording.RECORD_HEADING} ${index + 1}", "")
        lines += recordLines(entry.record)
        entry.excerpt?.let { lines += excerptLines(it) }
        lines += listOf("", "### ${DraftWording.MODEL_OUTPUT_HEADING}", "")
        lines += classificationLines(entry.classification)
        lines += matchLines(entry.match)
    }
    return lines.joinToString(separator = "\n", postfix = "\n")
}

private fun JsonObjectBuilder.putPresent(key: String, value: String?) {
    if (value != null) {
        put(key, value)
    }
}

private fun sourceJson(entry: PackEntry): JsonObject = buildJsonObject {
    val record = entry.record
    put("municipality", record.municipality)
    put("source_id", record.sourceId)
    put("source_link", record.sourceLink)
    put("retrieved_at", record.retrievedAt)
    putPresent("official_page_link", record.officialPageLink)
    putPresent("content_hash", record.contentHash)
    putPresent("jurisdiction_kind", record.jurisdictionKind)
    putPresent("body_name", record.bodyName)
    putPresent("meeting_date", record.meetingDate)
    putPresent("item_identifier", record.itemIdentifier)
    putPresent("title", record.title)
    putPresent("excerpt", entry.excerpt)
}

private fun modelJson(model: PackModel): JsonObject = buildJsonObject {
    put("name", model.name)
    put("sha256", model.sha256)
    put("companions_sha256", model.companionsSha256)
}

private fun classificationJson(result: PackClassification?): JsonObject = buildJsonObject {
    when (result) {
        null -> put("status", "no_result")

        is PackClassification.Failed -> put("status", result.status.wireName)

        is PackClassification.Done -> {
            put("status", "ok")
            put("model", modelJson(result.model))
            put("taxonomy_version", result.taxonomyVersion)
            putJsonArray("labels") {
                for (label in result.labels) {
                    addJsonObject {
                        put("label_id", label.labelId)
                        put("confidence", label.confidence)
                        put("threshold", label.threshold)
                        put("uncertain", label.uncertain)
                    }
                }
            }
        }
    }
}

private fun matchJson(result: PackMatch?): JsonObject = buildJsonObject {
    when (result) {
        null -> put("status", "no_result")

        is PackMatch.Failed -> put("status", result.status.wireName)

        is PackMatch.Done -> {
            put("status", "ok")
            put("model", modelJson(result.model))
            put("score", result.score)
            put("rank", result.rank)
            put("uncertainty_assessed", result.uncertain != null)
            result.threshold?.let { put("threshold", it) }
            result.uncertain?.let { put("uncertain", it) }
        }
    }
}

private fun escaped(value: String): String = buildString {
    for (char in value.replace(lineBreak, " ")) {
        if (char in MARKDOWN_SPECIAL) {
            append('\\')
        }
        append(char)
    }
}

private fun writtenLink(link: String): String {
    val plain = link.startsWith("https://") && link.none(::endsALink)
    return if (plain) "<$link>" else escaped(link)
}

private fun endsALink(char: Char): Boolean =
    char == '<' || char == '>' || char.isISOControl() || Character.isSpaceChar(char)

private fun valueLine(label: String, value: String?): String? =
    value?.let { "- $label: ${escaped(it)}" }

private fun linkLine(label: String, link: String?): String? =
    link?.let { "- $label: ${writtenLink(it)}" }

private fun recordLines(record: PackRecord): List<String> = listOfNotNull(
    valueLine(DraftWording.TITLE, record.title),
    valueLine(DraftWording.JURISDICTION, record.municipality),
    valueLine(DraftWording.JURISDICTION_KIND, record.jurisdictionKind),
    valueLine(DraftWording.BODY, record.bodyName),
    valueLine(DraftWording.MEETING_DATE, record.meetingDate),
    valueLine(DraftWording.ITEM_IDENTIFIER, record.itemIdentifier),
    valueLine(DraftWording.SOURCE_IDENTIFIER, record.sourceId),
    linkLine(DraftWording.SOURCE_LINK, record.sourceLink),
    linkLine(DraftWording.OFFICIAL_PAGE, record.officialPageLink),
    valueLine(DraftWording.RETRIEVED_AT, record.retrievedAt),
    valueLine(DraftWording.CONTENT_HASH, record.contentHash)
)

private fun excerptLines(excerpt: String): List<String> {
    val text = excerpt.replace(lineBreak, "\n")
    val longest = backticks.findAll(text).maxOfOrNull { it.value.length } ?: 0
    val fence = "`".repeat(maxOf(3, longest + 1))
    return listOf("", "### ${DraftWording.EXCERPT_HEADING}", "", fence, text, fence)
}

private fun failed(status: FailureStatus): String =
    "${DraftWording.NO_RESULT_STATUS} ${escaped(status.wireName)}"

private fun decimal(number: Double): String {
    // Kotlin writes a number below 0.001 with an E, and a reader may take 4.0E-4 for a 4.
    val written = number.toString()
    if ('E' !in written) {
        return written
    }
    return BigDecimal(written).stripTrailingZeros().toPlainString()
}

private fun labelText(label: PackLabel): String {
    val mark = if (label.uncertain) ", ${DraftWording.UNCERTAIN}" else ""
    return "${escaped(label.labelId)} (${DraftWording.SCORE} ${decimal(label.confidence)}, " +
        "${DraftWording.THRESHOLD} ${decimal(label.threshold)}$mark)"
}

private fun classificationLines(result: PackClassification?): List<String> {
    val head = "- ${DraftWording.TOPIC_LABELS}:"
    return when (result) {
        null -> listOf("$head ${DraftWording.NO_MODEL_RESULT}")

        is PackClassification.Failed -> listOf("$head ${failed(result.status)}")

        is PackClassification.Done -> {
            val topics = result.labels.joinToString("; ", transform = ::labelText)
            listOf(
                "$head ${topics.ifEmpty { DraftWording.NO_TOPIC }}",
                "  - ${DraftWording.MODEL}: ${escaped(result.model.name)}",
                "  - ${DraftWording.TAXONOMY_VERSION}: ${escaped(result.taxonomyVersion)}"
            )
        }
    }
}

private fun matchLines(result: PackMatch?): List<String> {
    val head = "- ${DraftWording.MATCH}:"
    return when (result) {
        null -> listOf("$head ${DraftWording.NO_MODEL_RESULT}")

        is PackMatch.Failed -> listOf("$head ${failed(result.status)}")

        is PackMatch.Done -> {
            val mark = when (result.uncertain) {
                true -> DraftWording.UNCERTAIN
                false -> null
                null -> DraftWording.NOT_ASSESSED
            }
            val parts = listOfNotNull(
                "${DraftWording.RANK} ${result.rank}",
                "${DraftWording.SCORE} ${decimal(result.score)}",
                result.threshold?.let { "${DraftWording.THRESHOLD} ${decimal(it)}" },
                mark
            )
            listOf(
                "$head ${parts.joinToString(", ")}",
                "  - ${DraftWording.MODEL}: ${escaped(result.model.name)}"
            )
        }
    }
}
