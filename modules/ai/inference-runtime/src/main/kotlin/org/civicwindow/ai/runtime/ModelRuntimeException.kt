package org.civicwindow.ai.runtime

/**
 * The named failures of [ModelRuntime]. The messages this module writes hold no input, output
 * or tensor content, because inputs can hold private interests. An engine must keep to this in
 * the reason it gives [BadInput]. What comes from an engine is not checked here: that reason,
 * one of these failures that the engine throws itself, and a kept cause. A kept cause is the
 * engine's own error, or an I/O error on a file.
 *
 * Where a failure concerns a file, `companion` is the name of the companion that failed, and
 * null for the model file itself.
 */
sealed class ModelRuntimeException(message: String, cause: Throwable? = null) :
    Exception(message, cause) {
    /** Thrown when a [ModelId] is made. It does not quote the refused name. */
    class InvalidModelId(reason: String) : ModelRuntimeException(reason)

    /** The manifest source threw. Only the type of what it threw is kept. */
    class ManifestUnavailable(val id: ModelId, val causeType: String) :
        ModelRuntimeException("The manifest could not be read for ${id.value}: $causeType.")

    class NoManifestEntry(val id: ModelId) :
        ModelRuntimeException("No manifest entry for model ${id.value}.")

    class InvalidModelPath(val id: ModelId, val companion: String? = null) :
        ModelRuntimeException(
            "${fileOf(id, companion)} is not a plain name in the model folder."
        )

    class ModelFileMissing(val id: ModelId, val companion: String? = null) :
        ModelRuntimeException("${fileOf(id, companion)} is missing.")

    class SizeMismatch(val id: ModelId, val companion: String? = null) :
        ModelRuntimeException("${fileOf(id, companion)} has the wrong size.")

    class HashMismatch(val id: ModelId, val companion: String? = null) :
        ModelRuntimeException("${fileOf(id, companion)} has the wrong SHA-256.")

    class IncompatibleModel(val id: ModelId, val runtime: String) :
        ModelRuntimeException("Model ${id.value} is for another runtime: $runtime.")

    /**
     * A file could not be read or hashed, or the engine failed to load. The [cause] is kept for
     * an I/O error and for an engine failure; for anything else only [causeType] is.
     */
    class LoadFailed(
        val id: ModelId,
        val causeType: String,
        cause: Throwable? = null,
        val companion: String? = null
    ) : ModelRuntimeException("${fileOf(id, companion)} did not load: $causeType.", cause)

    /**
     * The engine failed to close the model loaded before. [id] names that previous model.
     * Nothing is loaded now and the requested load did not happen, so a caller may retry its
     * load once.
     */
    class UnloadFailed(val id: ModelId, cause: Throwable) :
        ModelRuntimeException("Model ${id.value} was not released cleanly.", cause)

    class ModelNotLoaded(val id: ModelId) :
        ModelRuntimeException("Model ${id.value} is not the loaded model.")

    class BadInput(reason: String) : ModelRuntimeException(reason)

    /** It keeps the cause's type only: an engine's message could quote the input. */
    class RunFailed(val id: ModelId, val causeType: String) :
        ModelRuntimeException("Model ${id.value} failed to run: $causeType.")
}

private fun fileOf(id: ModelId, companion: String?): String = if (companion == null) {
    "The file of model ${id.value}"
} else {
    "Companion $companion of model ${id.value}"
}
