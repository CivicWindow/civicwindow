// Enforcement: `testDebugUnitTest` runs these tests (ADR-0009), and ktlint checks the file in
// `ktlintCheck`.
package org.civicwindow.evidenceexport

import kotlin.test.assertEquals
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Test

private val EXPECTED =
    """
    {
      "format": "civicwindow-evidence-pack",
      "version": "0.1",
      "records": [
        {
          "source": {
            "municipality": "Sample City 1",
            "source_id": "EX-0001",
            "source_link": "https://example.invalid/records/1",
            "retrieved_at": "2027-01-01T00:00:01Z",
            "official_page_link": "https://example.invalid/pages/1",
            "content_hash": "sample-content-hash-1",
            "jurisdiction_kind": "city",
            "body_name": "Sample Planning Board",
            "meeting_date": "2027-01-05",
            "item_identifier": "7.01",
            "title": "Sample item 1",
            "excerpt": "SYNTHETIC excerpt of item 1.\nSYNTHETIC second line of item 1."
          },
          "model_output": {
            "classification": {
              "status": "ok",
              "model": {
                "name": "example-classifier",
                "sha256": "sample-sha-c",
                "companions_sha256": "sample-companions-c"
              },
              "taxonomy_version": "v1",
              "labels": [
                {"label_id": "housing", "confidence": 0.91, "threshold": 0.5, "uncertain": false},
                {"label_id": "utilities", "confidence": 0.12, "threshold": 0.5, "uncertain": true}
              ]
            },
            "match": {
              "status": "ok",
              "model": {
                "name": "example-matcher",
                "sha256": "sample-sha-m",
                "companions_sha256": "sample-companions-m"
              },
              "score": 0.97,
              "rank": 1,
              "uncertainty_assessed": true,
              "threshold": 0.5,
              "uncertain": false
            }
          }
        },
        {
          "source": {
            "municipality": "Sample City 2",
            "source_id": "EX-0002",
            "source_link": "https://example.invalid/records/2",
            "retrieved_at": "2027-01-01T00:00:02Z"
          },
          "model_output": {
            "classification": {"status": "no_result"},
            "match": {"status": "no_result"}
          }
        },
        {
          "source": {
            "municipality": "Sample City 3",
            "source_id": "EX-0003",
            "source_link": "https://example.invalid/records/3",
            "retrieved_at": "2027-01-01T00:00:03Z",
            "title": "Sample item 3"
          },
          "model_output": {
            "classification": {"status": "model_missing"},
            "match": {
              "status": "ok",
              "model": {
                "name": "example-matcher",
                "sha256": "sample-sha-m",
                "companions_sha256": "sample-companions-m"
              },
              "score": 0.43,
              "rank": 2,
              "uncertainty_assessed": false
            }
          }
        }
      ]
    }
    """

class EvidencePackJsonTest {
    @Test
    fun `the pack holds its format, version and each field of the three records`() {
        assertEquals(Json.parseToJsonElement(EXPECTED), read(SamplePack.entries))
    }

    @Test
    fun `an absent field has no key, and a missing result says no_result`() {
        val bare = records(SamplePack.entries)[1]
        val output = bare.getValue("model_output").jsonObject
        val noResult = JsonObject(mapOf("status" to JsonPrimitive("no_result")))

        val required = setOf("municipality", "source_id", "source_link", "retrieved_at")
        assertEquals(required, bare.getValue("source").jsonObject.keys)
        assertEquals(noResult, output.getValue("classification"))
        assertEquals(noResult, output.getValue("match"))
    }

    @Test
    fun `a match says whether its uncertainty was assessed`() {
        // A threshold alone is no assessment: the mark decides.
        val unmarked = PackMatch.Done(SamplePack.matcher, 0.43, 2, threshold = 0.5)
        val records = records(SamplePack.entries + SamplePack.bare.copy(match = unmarked))

        assertEquals(JsonPrimitive(true), match(records[0]).getValue("uncertainty_assessed"))
        assertEquals(JsonPrimitive(false), match(records[2]).getValue("uncertainty_assessed"))
        assertEquals(JsonPrimitive(false), match(records[3]).getValue("uncertainty_assessed"))
    }

    @Test
    fun `a classification without a label gives an empty list`() {
        val none = PackClassification.Done(SamplePack.classifier, "v1", emptyList())
        val record = records(listOf(SamplePack.bare.copy(classification = none))).single()

        val output = record.getValue("model_output").jsonObject
        val labels = output.getValue("classification").jsonObject.getValue("labels")
        assertEquals(JsonArray(emptyList()), labels)
    }

    @Test
    fun `records and labels keep their given order`() {
        // Sorted by name, by score or by the mark, the labels would come out in another order.
        val given =
            listOf(
                PackLabel("housing", 0.6, 0.5, false),
                PackLabel("zoning", 0.3, 0.5, true),
                PackLabel("utilities", 0.9, 0.5, false)
            )
        val done = PackClassification.Done(SamplePack.classifier, "v1", given)
        val full = SamplePack.full.copy(classification = done)

        val records = records(listOf(SamplePack.failed, full, SamplePack.bare))

        val ids = records.map { text(it.getValue("source").jsonObject, "source_id") }
        assertEquals(listOf("EX-0003", "EX-0001", "EX-0002"), ids)
        val written = labels(records[1]).map { text(it, "label_id") }
        assertEquals(listOf("housing", "zoning", "utilities"), written)
    }

    @Test
    fun `uncertain is written as given, whatever the numbers say`() {
        val given =
            listOf(PackLabel("housing", 0.91, 0.5, true), PackLabel("zoning", 0.2, 0.3, false))
        val entry =
            SamplePack.bare.copy(
                classification = PackClassification.Done(SamplePack.classifier, "v1", given),
                match = PackMatch.Done(SamplePack.matcher, 0.2, 1, 0.5, false)
            )

        val record = records(listOf(entry)).single()

        val marks = labels(record).map { it.getValue("uncertain") }
        assertEquals(listOf(JsonPrimitive(true), JsonPrimitive(false)), marks)
        val thresholds = labels(record).map { text(it, "threshold") }
        assertEquals(listOf("0.5", "0.3"), thresholds)
        assertEquals(JsonPrimitive(false), match(record).getValue("uncertain"))
    }

    @Test
    fun `a value is written as given, with no character or line break changed`() {
        val value = "a*b_c <d>\r\n# e"
        val record = SamplePack.bare.record.copy(title = value)

        val written = records(listOf(PackEntry(record, excerpt = value))).single()

        val source = written.getValue("source").jsonObject
        assertEquals(value, text(source, "title"))
        assertEquals(value, text(source, "excerpt"))
    }

    @Test
    fun `each failure status is written as the contract names it`() {
        val names =
            listOf(
                "model_missing",
                "model_incompatible",
                "model_hash_mismatch",
                "model_load_failed",
                "input_invalid",
                "inference_failed",
                "index_failed"
            )
        val entries =
            FailureStatus.entries.map {
                SamplePack.bare.copy(
                    classification = PackClassification.Failed(it),
                    match = PackMatch.Failed(it)
                )
            }

        val outputs = records(entries).map { it.getValue("model_output").jsonObject }

        for (part in listOf("classification", "match")) {
            val statuses = outputs.map { text(it.getValue(part).jsonObject, "status") }
            assertEquals(names, statuses, part)
        }
    }

    private fun text(json: JsonObject, key: String): String =
        json.getValue(key).jsonPrimitive.content

    private fun labels(record: JsonObject): List<JsonObject> {
        val output = record.getValue("model_output").jsonObject
        val labels = output.getValue("classification").jsonObject.getValue("labels")
        return labels.jsonArray.map { it.jsonObject }
    }

    private fun read(entries: List<PackEntry>): JsonObject =
        Json.parseToJsonElement(evidencePackJson(entries)).jsonObject

    private fun records(entries: List<PackEntry>): List<JsonObject> =
        read(entries).getValue("records").jsonArray.map { it.jsonObject }

    private fun match(record: JsonObject): JsonObject =
        record.getValue("model_output").jsonObject.getValue("match").jsonObject
}
