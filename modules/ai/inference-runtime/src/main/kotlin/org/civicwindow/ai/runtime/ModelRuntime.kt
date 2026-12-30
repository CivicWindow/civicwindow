package org.civicwindow.ai.runtime

import java.nio.ByteBuffer

/**
 * The name a model has in the manifest: not blank, at most [MAX_LENGTH] characters, and only
 * `A-Z`, `a-z`, `0-9`, `.`, `_` and `-`. Anything else is refused with
 * [ModelRuntimeException.InvalidModelId].
 */
@JvmInline
value class ModelId(val value: String) {
    init {
        if (value.isBlank()) {
            throw ModelRuntimeException.InvalidModelId("The model name is blank.")
        }
        if (value.length > MAX_LENGTH) {
            throw ModelRuntimeException.InvalidModelId(
                "The model name is longer than $MAX_LENGTH characters."
            )
        }
        if (!ALLOWED.matches(value)) {
            throw ModelRuntimeException.InvalidModelId(
                "The model name holds a character that is not allowed."
            )
        }
    }

    companion object {
        const val MAX_LENGTH = 128
        private val ALLOWED = Regex("[A-Za-z0-9._-]+")
    }
}

/**
 * A model that [ModelRuntime.load] verified and loaded. It is also the key for
 * [ModelRuntime.run]: once another load or an unload releases the model, this object is stale.
 * It is deliberately not a data class, so that two loads never look like one.
 *
 * @property sha256 the hash of the file that was verified and loaded.
 * @property companionsSha256 one hash over the verified companion files: the SHA-256 of the
 *   UTF-8 lines `name:sha256`, sorted by name, each ending in a newline. With no companions it
 *   is the SHA-256 of the empty text.
 */
class LoadedModel internal constructor(
    val id: ModelId,
    val sha256: Sha256,
    val companionsSha256: Sha256,
    val version: String
)

/**
 * The interface for running a model on the device. One runtime object holds at most one model.
 * No type of any inference runtime appears here (ADR-0004). Calls block; the caller keeps them
 * off the main thread.
 *
 * Every failure **except a JVM `Error`** is a [ModelRuntimeException], and so is an
 * `InternalError` raised while a file is hashed. What a caller's own [withModel] block throws
 * passes through unchanged. One failure of [DefaultModelRuntime] is not named: a manifest
 * source that changes an entry's companion list after building it, so that a name is used
 * twice, makes a load throw `IllegalArgumentException`.
 */
interface ModelRuntime {
    /** The loaded model, or null when none is loaded. */
    val loadedModel: LoadedModel?

    /**
     * Verifies the model's file and its companion files against the manifest, releases the
     * loaded model, then loads. A file that fails verification leaves the previously loaded
     * model in place. A failed engine load leaves no model loaded.
     *
     * While the manifest gives an entry equal in every field to the loaded one, this returns
     * the same object without reading any file. A change of file, size, hash, version or
     * companions means a full verification, and a new object when the load succeeds. An entry
     * for another runtime is refused.
     */
    fun load(id: ModelId): LoadedModel

    /**
     * Loads [id] if it is not loaded, then runs [block] while holding the runtime's lock, so no
     * other caller can load or unload in between. **Every other caller waits for the whole
     * block.** Use it for a batch of runs.
     */
    fun <T> withModel(id: ModelId, block: (LoadedModel) -> T): T

    /**
     * The companion files of [id], by name, as read-only buffers. If [id] is loaded, these are
     * the files verified at that load, and nothing is read. Otherwise each is verified now
     * (size, then SHA-256, on one read-only mapping). It loads nothing into the engine, and it
     * waits for the runtime's lock like every other call.
     */
    fun companions(id: ModelId): Map<String, ByteBuffer>

    /**
     * Runs [inputs] on [model]. Throws [ModelRuntimeException.ModelNotLoaded] when [model] is
     * stale, so that a caller never runs on a model that has replaced the one it loaded.
     */
    fun run(model: LoadedModel, inputs: List<Tensor>): List<Tensor>

    /** Releases the loaded model. It does nothing when none is loaded. */
    fun unload()
}
