package org.civicwindow.ai.classifier

import java.io.File
import java.nio.ByteBuffer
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
import org.civicwindow.contracts.ml.ClassifierResult
import org.civicwindow.contracts.ml.ResultStatus
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/**
 * The classifier keeps a model's assets while that model stays loaded and its manifest entry
 * is unchanged, and reads them again when the parameters file changes. It uses the real
 * runtime, which decides when a model is a new one, over a SUBSTITUTE engine. Thresholds here
 * are TEST values.
 */
class AssetsCacheTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val id = ModelId("example-classifier")
    private val modelBytes = "substitute classifier".toByteArray()
    private val firstText = "substitute parameters, first"
    private val secondText = "substitute parameters, second"

    // Two file names: the runtime maps the first file, and Windows cannot overwrite a mapped
    // file.
    private val first = entryWith("parameters-1.bin", firstText)
    private val second = entryWith("parameters-2.bin", secondText)

    /** What the manifest gives now. */
    private var entry = first
    private var reads = 0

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

    private fun assets(taxonomyVersion: String, threshold: Double) = ClassifierAssets(
        TextTokenizer { listOf(LongTensor("ids", listOf(1, 1), longArrayOf(1))) },
        ClassifierParameters(
            taxonomyVersion,
            listOf("topic_a"),
            threshold,
            1.0,
            Activation.SIGMOID
        )
    )

    /** Counts the read and chooses the assets by the bytes the runtime gave. */
    private fun read(companions: Map<String, ByteBuffer>): ClassifierAssets {
        reads++
        val bytes = companions.getValue("parameters").duplicate()
        return when (Charsets.UTF_8.decode(bytes).toString()) {
            firstText -> assets("example-1", 0.2)
            secondText -> assets("example-2", 0.8)
            else -> fail("The reader was given other bytes.")
        }
    }

    private fun classifier(): CivicClassifier {
        File(folder.root, "model.bin").writeBytes(modelBytes)
        File(folder.root, "parameters-1.bin").writeBytes(firstText.toByteArray())
        File(folder.root, "parameters-2.bin").writeBytes(secondText.toByteArray())
        val engine = SubstituteEngine(floatArrayOf(0f)) {}
        val runtime = DefaultModelRuntime({ entry }, folder.root, engine)
        return DefaultCivicClassifier(runtime, id, ClassifierAssetsReader { read(it) })
    }

    private fun classifyOne(classifier: CivicClassifier): ClassifierResult =
        classifier.classify(listOf(ClassifierInput(exampleRecord("1001"), "text"))).single()

    @Test
    fun `reads the assets once while the manifest entry is unchanged`() {
        val classifier = classifier()

        assertEquals(ResultStatus.OK, classifyOne(classifier).status)
        assertEquals(ResultStatus.OK, classifyOne(classifier).status)

        assertEquals(1, reads)
    }

    /** The raw score 0 is a confidence of 0.5, between the two thresholds. */
    @Test
    fun `reads the assets again and uses them when the parameters file changes`() {
        val classifier = classifier()

        val before = classifyOne(classifier)
        entry = second
        val after = classifyOne(classifier)

        assertEquals(ResultStatus.OK, before.status)
        assertEquals(ResultStatus.OK, after.status)
        assertEquals(2, reads)
        assertEquals("example-1", before.taxonomyVersion)
        assertEquals("example-2", after.taxonomyVersion)
        val labelBefore = assertNotNull(before.labels).single()
        val labelAfter = assertNotNull(after.labels).single()
        assertEquals(0.5, labelBefore.confidence)
        assertEquals(0.5, labelAfter.confidence)
        assertEquals(false, labelBefore.uncertain)
        assertEquals(true, labelAfter.uncertain)
        val modelBefore = assertNotNull(before.model)
        val modelAfter = assertNotNull(after.model)
        assertEquals(modelBefore.sha256, modelAfter.sha256)
        assertNotEquals(modelBefore.companionsSha256, modelAfter.companionsSha256)
    }
}
