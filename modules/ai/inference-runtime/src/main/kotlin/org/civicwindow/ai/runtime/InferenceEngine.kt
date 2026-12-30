package org.civicwindow.ai.runtime

import java.nio.ByteBuffer

/**
 * The port one chosen runtime fills. The real adapter waits for the runtime choice; only a
 * labelled test substitute fills it now.
 */
interface InferenceEngine {
    /** Compared with [ModelEntry.runtime]. */
    val runtimeName: String

    /**
     * Loads a model that has already been verified. [model] is a read-only view of the same
     * file mapping that was hashed, so an engine reads these bytes and opens no file. It stays
     * valid until the returned model is closed. An engine that throws releases whatever it had
     * allocated first.
     */
    fun load(model: ByteBuffer): EngineModel
}

/** One loaded model inside an engine. [close] releases its memory, native memory included. */
interface EngineModel : AutoCloseable {
    /**
     * Throws [ModelRuntimeException.BadInput] for inputs the model does not take. **The reason
     * it gives never quotes the input.**
     */
    fun run(inputs: List<Tensor>): List<Tensor>
}
