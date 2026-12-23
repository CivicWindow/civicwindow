package org.civicwindow.ai.runtime

import java.nio.ByteBuffer
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * SUBSTITUTE. This is not an inference runtime and runs no model. Tests with it show the
 * module's own logic only; they cannot qualify a release (governance/MODULE_STANDARD.md).
 *
 * It records every call, counts the models open at once, keeps the bytes it was given, and
 * answers a run with the first of those bytes, so a test can tell which model ran. In the
 * recorded events a model is named by its first byte as a character.
 */
class SubstituteEngine : InferenceEngine {
    override val runtimeName: String = NAME

    val events = CopyOnWriteArrayList<String>()
    var open = 0
        private set
    var mostOpen = 0
        private set
    var lastBytes = ByteArray(0)
        private set
    var lastBufferWasReadOnly = false
        private set

    var failNextLoad = false
    var failNextClose = false
    var failRunWith: String? = null
    var refuseInput = false

    /** When set, the load of the model with this name waits for [releaseLoad]. */
    var holdModel: Char? = null
    val loadEntered = CountDownLatch(1)
    val releaseLoad = CountDownLatch(1)

    /** When set, a run waits for [releaseRun]. */
    var holdRun = false
    val runEntered = CountDownLatch(1)
    val releaseRun = CountDownLatch(1)

    override fun load(model: ByteBuffer): EngineModel {
        val bytes = ByteArray(model.remaining())
        model.duplicate().get(bytes)
        lastBytes = bytes
        lastBufferWasReadOnly = model.isReadOnly
        val name = bytes.first().toInt().toChar()
        events.add("load:$name")
        if (name == holdModel) {
            loadEntered.countDown()
            check(releaseLoad.await(10, TimeUnit.SECONDS)) { "The load was never released." }
        }
        if (failNextLoad) {
            failNextLoad = false
            error("substitute load failure")
        }
        open += 1
        mostOpen = maxOf(mostOpen, open)
        return Model(name, bytes.first())
    }

    private inner class Model(private val name: Char, private val firstByte: Byte) :
        EngineModel {
        override fun run(inputs: List<Tensor>): List<Tensor> {
            events.add("run:$name")
            if (holdRun) {
                runEntered.countDown()
                check(releaseRun.await(10, TimeUnit.SECONDS)) { "The run was never released." }
            }
            if (refuseInput) {
                throw ModelRuntimeException.BadInput("substitute refuses the input")
            }
            failRunWith?.let { error(it) }
            return listOf(IntTensor("output", listOf(1), intArrayOf(firstByte.toInt())))
        }

        override fun close() {
            events.add("close:$name")
            open -= 1
            if (failNextClose) {
                failNextClose = false
                error("substitute close failure")
            }
        }
    }

    companion object {
        const val NAME = "substitute"
    }
}
