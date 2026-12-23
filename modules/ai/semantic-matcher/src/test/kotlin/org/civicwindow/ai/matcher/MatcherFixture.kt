package org.civicwindow.ai.matcher

import java.io.File
import java.nio.ByteBuffer
import java.security.MessageDigest
import kotlin.math.sqrt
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
import org.civicwindow.contracts.ml.MatcherResult
import org.civicwindow.contracts.ml.ModelPair
import org.civicwindow.contracts.ml.RecordRef
import org.civicwindow.contracts.ml.StoredVector
import org.civicwindow.contracts.ml.VectorIndex

/** The digest of no companion files: the SHA-256 of the empty text. */
internal const val NO_COMPANIONS =
    "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

/**
 * SUBSTITUTE matcher model (the real one is not available yet): each run gives [nextOutput],
 * whatever the text. It proves nothing about relevance and cannot qualify a release.
 */
internal class SubstituteEngine(
    private val nextOutput: () -> FloatArray,
    private val beforeRun: () -> Unit,
) : InferenceEngine {
    override val runtimeName = "substitute"

    override fun load(model: ByteBuffer): EngineModel =
        object : EngineModel {
            override fun run(inputs: List<Tensor>): List<Tensor> {
                beforeRun()
                val output = nextOutput()
                return listOf(FloatTensor("embedding", listOf(1, output.size), output))
            }

            override fun close() = Unit
        }
}

/** SUBSTITUTE index in memory. */
internal class SubstituteIndex : VectorIndex {
    val stored = mutableListOf<StoredVector>()

    // Deliberately ignores the pair, so that the matcher's own check is what is tested.
    override fun vectors(pair: ModelPair, records: List<RecordRef>): List<StoredVector> =
        stored.filter { it.record in records }

    override fun put(vectors: List<StoredVector>) {
        stored += vectors
    }

    override fun deleteForRecord(record: RecordRef) {
        stored.removeAll { it.record == record }
    }

    override fun deleteAll() {
        stored.clear()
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

/** The real DefaultModelRuntime over a temporary file, with the substitute engine. */
internal class MatcherFixture(
    folder: File,
    tokenizer: TextTokenizer =
        TextTokenizer { listOf(LongTensor("ids", listOf(1, 1), longArrayOf(1))) },
    reader: MatcherAssetsReader = MatcherAssetsReader { MatcherAssets(tokenizer) },
    failingIndex: VectorIndex? = null,
    modelText: String = "substitute matcher",
    output: FloatArray = floatArrayOf(1f, 0f),
    batchSize: Int = DEFAULT_BATCH_SIZE,
    beforeRun: () -> Unit = {},
    unloadFailures: Int = 0,
    nextOutput: () -> FloatArray = { output },
) {
    val failures = mutableListOf<PortFailure>()

    private val modelBytes = modelText.toByteArray()
    val modelHash =
        MessageDigest.getInstance("SHA-256")
            .digest(modelBytes)
            .joinToString("") { it.toUByte().toString(16).padStart(2, '0') }
    val pair = ModelPair(modelHash, NO_COMPANIONS)
    val index = SubstituteIndex()

    val matcher: SemanticMatcher
    val runtime: CountingRuntime

    init {
        File(folder, "model.bin").writeBytes(modelBytes)
        val id = ModelId("example-matcher")
        val entry =
            ModelEntry(
                id = id,
                fileName = "model.bin",
                sizeBytes = modelBytes.size.toLong(),
                sha256 = Sha256(modelHash),
                runtime = "substitute",
                version = "0",
            )
        val engine = SubstituteEngine(nextOutput, beforeRun)
        runtime = CountingRuntime(DefaultModelRuntime({ entry }, folder, engine), unloadFailures)
        matcher =
            DefaultSemanticMatcher(
                runtime,
                id,
                reader,
                failingIndex ?: index,
                batchSize,
            ) { failures += it }
    }

    /** Stores a vector whose cosine with [1, 0] is [score]. */
    fun store(record: RecordRef, score: Double, madeBy: ModelPair = pair) {
        val other = sqrt(1.0 - score * score)
        index.stored +=
            StoredVector(record, madeBy, floatArrayOf(score.toFloat(), other.toFloat()))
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

/**
 * The compact JSON of an ok result without a threshold, in the ml_result field order.
 * Test only.
 */
internal fun okJson(result: MatcherResult): String {
    val model = checkNotNull(result.model)
    val matches =
        checkNotNull(result.matches).joinToString(",") {
            """{"record":{"id":"${it.record.id}"},""" +
                """"score":${it.score},"rank":${it.rank}}"""
        }
    val unranked = result.unrankedCount?.let { ""","unranked_count":$it""" } ?: ""
    return """{"contract_version":"v0.1","status":"${result.status.wireName}",""" +
        """"interest_id":"${result.interestId}",""" +
        """"model":{"name":"${model.name}","sha256":"${model.sha256}",""" +
        """"companions_sha256":"${model.companionsSha256}"},""" +
        """"matches":[$matches]$unranked}"""
}
