package org.civicwindow.ai.classifier

import java.io.File
import java.nio.ByteBuffer
import java.security.MessageDigest
import org.civicwindow.ai.runtime.CompanionFile
import org.civicwindow.ai.runtime.DefaultModelRuntime
import org.civicwindow.ai.runtime.EngineModel
import org.civicwindow.ai.runtime.FloatTensor
import org.civicwindow.ai.runtime.InferenceEngine
import org.civicwindow.ai.runtime.LoadedModel
import org.civicwindow.ai.runtime.LongTensor
import org.civicwindow.ai.runtime.ModelEntry
import org.civicwindow.ai.runtime.ModelId
import org.civicwindow.ai.runtime.ModelRuntime
import org.civicwindow.ai.runtime.ModelRuntimeException
import org.civicwindow.ai.runtime.Sha256
import org.civicwindow.ai.runtime.Tensor
import org.civicwindow.contracts.ml.ClassifierResult
import org.civicwindow.contracts.ml.RecordRef

internal fun sha256Hex(bytes: ByteArray): String =
    MessageDigest.getInstance("SHA-256")
        .digest(bytes)
        .joinToString("") { it.toUByte().toString(16).padStart(2, '0') }

/**
 * SUBSTITUTE engine: it returns the given raw scores for any input, after [beforeRun]. It
 * proves nothing about a real model and cannot qualify a release.
 */
internal class SubstituteEngine(
    private val scores: FloatArray,
    private val beforeRun: () -> Unit,
) : InferenceEngine {
    override val runtimeName = "substitute"

    override fun load(model: ByteBuffer): EngineModel =
        object : EngineModel {
            override fun run(inputs: List<Tensor>): List<Tensor> {
                beforeRun()
                return listOf(FloatTensor("scores", listOf(1, scores.size), scores))
            }

            override fun close() = Unit
        }
}

/**
 * The real runtime, counting each `withModel`. Its first [unloadFailures] calls throw
 * UnloadFailed, as a runtime whose previous model failed to close does.
 */
internal class CountingRuntime(
    private val real: ModelRuntime,
    private val unloadFailures: Int,
) : ModelRuntime by real {
    var withModelCalls = 0

    override fun <T> withModel(id: ModelId, block: (LoadedModel) -> T): T {
        withModelCalls++
        if (withModelCalls <= unloadFailures) {
            throw ModelRuntimeException.UnloadFailed(id, Exception())
        }
        return real.withModel(id, block)
    }
}

/** The real DefaultModelRuntime over temporary files, with the substitute engine. */
internal class ClassifierFixture(
    folder: File,
    parameters: ClassifierParameters,
    scores: FloatArray,
    tokenizer: TextTokenizer =
        TextTokenizer { listOf(LongTensor("ids", listOf(1, 1), longArrayOf(1))) },
    reader: ClassifierAssetsReader =
        ClassifierAssetsReader { ClassifierAssets(tokenizer, parameters) },
    modelText: String = "substitute classifier",
    manifestCompanionHash: String? = null,
    batchSize: Int = DEFAULT_BATCH_SIZE,
    beforeRun: () -> Unit = {},
    unloadFailures: Int = 0,
) {
    val failures = mutableListOf<PortFailure>()

    private val modelBytes = modelText.toByteArray()
    private val companionBytes = "substitute parameters".toByteArray()
    val modelHash = sha256Hex(modelBytes)

    /** The digest over the companions as the contract defines it, computed here. */
    val companionsHash =
        sha256Hex("parameters:${sha256Hex(companionBytes)}\n".toByteArray())

    val classifier: CivicClassifier
    val runtime: CountingRuntime

    init {
        File(folder, "model.bin").writeBytes(modelBytes)
        File(folder, "parameters.bin").writeBytes(companionBytes)
        val id = ModelId("example-classifier")
        val entry =
            ModelEntry(
                id = id,
                fileName = "model.bin",
                sizeBytes = modelBytes.size.toLong(),
                sha256 = Sha256(modelHash),
                runtime = "substitute",
                version = "0",
                companions =
                    listOf(
                        CompanionFile(
                            "parameters",
                            "parameters.bin",
                            companionBytes.size.toLong(),
                            Sha256(manifestCompanionHash ?: sha256Hex(companionBytes)),
                        ),
                    ),
            )
        val engine = SubstituteEngine(scores, beforeRun)
        runtime = CountingRuntime(DefaultModelRuntime({ entry }, folder, engine), unloadFailures)
        classifier =
            DefaultCivicClassifier(runtime, id, reader, batchSize) { failures += it }
    }
}

/** The record of the ml_result examples: id `record-<number>`, as in their `record` objects. */
internal fun exampleRecord(number: String) = RecordRef("record-$number")

/** The folder of the committed ml_result examples, passed in by the build. */
internal fun contractExample(name: String): String {
    val folder =
        checkNotNull(System.getProperty("civicwindow.mlExamples")) {
            "The system property civicwindow.mlExamples is absent: run through Gradle."
        }
    return File(folder, "$name.json").readText()
}

/** The compact JSON of an ok result, with the field order of the ml_result examples. Test only. */
internal fun okJson(result: ClassifierResult): String {
    val model = checkNotNull(result.model)
    val labels =
        checkNotNull(result.labels).joinToString(",") {
            """{"label_id":"${it.labelId}","confidence":${it.confidence},""" +
                """"threshold":${it.threshold},"uncertain":${it.uncertain}}"""
        }
    return """{"contract_version":"v0.1","status":"${result.status.wireName}",""" +
        """"record":{"id":"${result.record.id}"},""" +
        """"model":{"name":"${model.name}","sha256":"${model.sha256}",""" +
        """"companions_sha256":"${model.companionsSha256}"},""" +
        """"taxonomy_version":"${result.taxonomyVersion}","labels":[$labels]}"""
}
