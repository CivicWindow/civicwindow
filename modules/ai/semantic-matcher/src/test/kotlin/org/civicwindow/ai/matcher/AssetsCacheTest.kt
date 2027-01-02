package org.civicwindow.ai.matcher

import java.io.File
import java.nio.ByteBuffer
import java.security.MessageDigest
import kotlin.test.assertEquals
import kotlin.test.assertNotEquals
import kotlin.test.assertNotNull
import kotlin.test.fail
import org.civicwindow.ai.runtime.CompanionFile
import org.civicwindow.ai.runtime.DefaultModelRuntime
import org.civicwindow.ai.runtime.LongTensor
import org.civicwindow.ai.runtime.ModelEntry
import org.civicwindow.ai.runtime.ModelId
import org.civicwindow.ai.runtime.Sha256
import org.civicwindow.contracts.ml.MatcherResult
import org.civicwindow.contracts.ml.ModelPair
import org.civicwindow.contracts.ml.ResultStatus
import org.civicwindow.contracts.ml.StoredVector
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/**
 * The matcher keeps a model's assets while that model stays loaded and its manifest entry is
 * unchanged, and reads them again when the parameters file changes. It uses the real runtime,
 * which decides when a model is a new one, over a SUBSTITUTE engine and index. Thresholds
 * here are TEST values.
 */
class AssetsCacheTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val id = ModelId("example-matcher")
    private val record = exampleRecord("2001")
    private val modelBytes = "substitute matcher".toByteArray()
    private val firstText = "substitute parameters, first"
    private val secondText = "substitute parameters, second"

    // Two file names: the runtime maps the first file, and Windows cannot overwrite a mapped
    // file.
    private val first = entryWith("parameters-1.bin", firstText)
    private val second = entryWith("parameters-2.bin", secondText)

    /** What the manifest gives now. */
    private var entry = first
    private var reads = 0

    private fun sha256Hex(bytes: ByteArray): String = MessageDigest.getInstance("SHA-256")
        .digest(bytes)
        .joinToString("") { it.toUByte().toString(16).padStart(2, '0') }

    /** The same model file with one companion, always named `parameters`. */
    private fun entryWith(fileName: String, text: String): ModelEntry {
        val bytes = text.toByteArray()
        return ModelEntry(
            id = id,
            fileName = "model.bin",
            sizeBytes = modelBytes.size.toLong(),
            sha256 = Sha256(sha256Hex(modelBytes)),
            runtime = "substitute",
            version = "0",
            companions =
                listOf(
                    CompanionFile(
                        "parameters",
                        fileName,
                        bytes.size.toLong(),
                        Sha256(sha256Hex(bytes))
                    )
                )
        )
    }

    /** The pair of the model with this parameters file, its digest as the contract defines it. */
    private fun pairWith(text: String): ModelPair {
        val line = "parameters:${sha256Hex(text.toByteArray())}\n"
        return ModelPair(sha256Hex(modelBytes), sha256Hex(line.toByteArray()))
    }

    private fun assets(threshold: Double) = MatcherAssets(
        TextTokenizer { listOf(LongTensor("ids", listOf(1, 1), longArrayOf(1))) },
        threshold
    )

    /** Counts the read and chooses the assets by the bytes the runtime gave. */
    private fun read(companions: Map<String, ByteBuffer>): MatcherAssets {
        reads++
        val bytes = companions.getValue("parameters").duplicate()
        return when (Charsets.UTF_8.decode(bytes).toString()) {
            firstText -> assets(0.2)
            secondText -> assets(0.8)
            else -> fail("The reader was given other bytes.")
        }
    }

    /** The index holds the record's vector once for each pair: only the loaded one is ranked. */
    private fun matcher(): SemanticMatcher {
        File(folder.root, "model.bin").writeBytes(modelBytes)
        File(folder.root, "parameters-1.bin").writeBytes(firstText.toByteArray())
        File(folder.root, "parameters-2.bin").writeBytes(secondText.toByteArray())
        val index = SubstituteIndex()
        for (text in listOf(firstText, secondText)) {
            index.stored += StoredVector(record, pairWith(text), floatArrayOf(0.6f, 0.8f))
        }
        val engine = SubstituteEngine({ floatArrayOf(1f, 0f) }, {})
        val runtime = DefaultModelRuntime({ entry }, folder.root, engine)
        return DefaultSemanticMatcher(runtime, id, MatcherAssetsReader { read(it) }, index)
    }

    private fun rankOne(matcher: SemanticMatcher): MatcherResult =
        matcher.rank(InterestInput("interest-example-1", "text"), listOf(record))

    @Test
    fun `reads the assets once while the manifest entry is unchanged`() {
        val matcher = matcher()

        assertEquals(ResultStatus.OK, rankOne(matcher).status)
        assertEquals(ResultStatus.OK, rankOne(matcher).status)

        assertEquals(1, reads)
    }

    /** The score 0.6 is between the two thresholds. */
    @Test
    fun `reads the assets again and uses them when the parameters file changes`() {
        val matcher = matcher()

        val before = rankOne(matcher)
        entry = second
        val after = rankOne(matcher)

        assertEquals(ResultStatus.OK, before.status)
        assertEquals(ResultStatus.OK, after.status)
        assertEquals(2, reads)
        val matchBefore = assertNotNull(before.matches).single()
        val matchAfter = assertNotNull(after.matches).single()
        assertEquals(0.6, matchBefore.score)
        assertEquals(0.6, matchAfter.score)
        assertEquals(false, matchBefore.uncertain)
        assertEquals(true, matchAfter.uncertain)
        val modelBefore = assertNotNull(before.model)
        val modelAfter = assertNotNull(after.model)
        assertEquals(modelBefore.sha256, modelAfter.sha256)
        assertNotEquals(modelBefore.companionsSha256, modelAfter.companionsSha256)
    }
}
