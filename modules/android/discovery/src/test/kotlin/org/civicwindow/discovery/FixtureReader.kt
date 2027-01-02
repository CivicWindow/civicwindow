// Enforcement: ktlint checks this file in `ktlintCheck`, and `testDebugUnitTest` runs the tests
// that use it (ADR-0009).
package org.civicwindow.discovery

import java.io.File
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.double
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

private const val FIXTURES = "../../../tests/fixtures/discovery/"

/** Reads the shared discovery fixtures into the input values of the module. */
internal object FixtureReader {
    /** Returns the records of `records.json`, in the order of the file. */
    fun records(): List<DiscoveryRecord> =
        objects("records.json").map { entry ->
            val record = entry.getValue("record").jsonObject
            DiscoveryRecord(
                id = entry.text("id"),
                sourceState = entry.optional("source_state")?.let(SourceState::valueOf),
                municipality = record.text("municipality"),
                retrievedAt = record.text("retrieved_at"),
                jurisdictionKind = record.optional("jurisdiction_kind"),
                bodyName = record.optional("body_name"),
                itemIdentifier = record.optional("item_identifier"),
                title = record.optional("title"),
                meetingDate = record.optional("meeting_date"),
                text = record.optional("text")
            )
        }

    /** Returns the results of `classifier_results.json`, in the order of the file. */
    fun classifierResults(): List<ClassifierOutput> =
        objects("classifier_results.json").map { result ->
            ClassifierOutput(
                recordId = result.recordId(),
                status = result.status(),
                labels = result["labels"]?.jsonArray?.map { label(it.jsonObject) }
            )
        }

    /** Returns the matcher result of the file [name]. */
    fun matcherResult(name: String = "matcher_result.json"): MatcherOutput {
        val result = read(name).jsonObject
        return MatcherOutput(
            interestId = result.text("interest_id"),
            status = result.status(),
            matches = result["matches"]?.jsonArray?.map { match(it.jsonObject) }
        )
    }

    /** Returns the interest of `interest.json`. */
    fun interest(): Interest {
        val interest = read("interest.json").jsonObject
        return Interest(id = interest.text("id"), text = interest.text("text"))
    }

    private fun read(name: String): JsonElement {
        val file = File(FIXTURES, name)
        check(file.isFile) { "fixture file is absent: $name" }
        return Json.parseToJsonElement(file.readText())
    }

    private fun objects(name: String): List<JsonObject> = read(name).jsonArray.map { it.jsonObject }

    private fun label(label: JsonObject): TopicLabel =
        TopicLabel(
            labelId = label.text("label_id"),
            confidence = label.getValue("confidence").jsonPrimitive.double,
            uncertain = label.getValue("uncertain").jsonPrimitive.boolean
        )

    private fun match(match: JsonObject): RankedMatch =
        RankedMatch(
            recordId = match.recordId(),
            score = match.getValue("score").jsonPrimitive.double,
            rank = match.getValue("rank").jsonPrimitive.int,
            uncertain = match["uncertain"]?.jsonPrimitive?.boolean
        )

    private fun JsonObject.text(name: String): String = getValue(name).jsonPrimitive.content

    private fun JsonObject.optional(name: String): String? = get(name)?.jsonPrimitive?.content

    private fun JsonObject.status(): ModelStatus = ModelStatus.valueOf(text("status").uppercase())

    private fun JsonObject.recordId(): String = getValue("record").jsonObject.text("id")
}
