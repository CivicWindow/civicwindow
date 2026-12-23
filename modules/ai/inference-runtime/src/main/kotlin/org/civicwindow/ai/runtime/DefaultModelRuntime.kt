package org.civicwindow.ai.runtime

import java.io.File
import java.io.FileInputStream
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.MappedByteBuffer
import java.nio.channels.FileChannel

/**
 * The state machine: either empty, or exactly one model loaded. One lock serializes every call.
 * Every model that is loaded was hashed first, with its companion files, and nothing turns the
 * check off.
 *
 * The bytes hashed are the bytes loaded: each file is mapped read-only once, that mapping is
 * hashed, and the engine or the caller is given that mapping. The mappings are held until the
 * model is released. A mapping shows later writes to its file, so [modelDirectory] must also be
 * storage that only the app writes.
 *
 * [openChannel] and [faultBeforeHash] exist for tests: the first can make reading fail and count
 * reads, and whatever it returns is hashed. The second is called just before each file's hash.
 * It gets its own view of the buffer and returns nothing, so it cannot replace or move what is
 * hashed.
 */
class DefaultModelRuntime internal constructor(
    private val manifest: ManifestSource,
    private val modelDirectory: File,
    private val engine: InferenceEngine,
    private val openChannel: (File) -> FileChannel,
    private val faultBeforeHash: (ByteBuffer) -> Unit = {},
) : ModelRuntime {
    constructor(
        manifest: ManifestSource,
        modelDirectory: File,
        engine: InferenceEngine,
    ) : this(manifest, modelDirectory, engine, { FileInputStream(it).channel })

    private class Verified(val channel: FileChannel, val bytes: MappedByteBuffer)

    private class Current(
        val info: LoadedModel,
        val entry: ModelEntry,
        val engineModel: EngineModel,
        val verified: Verified,
        val companions: Map<String, MappedByteBuffer>,
    )

    private val lock = Any()
    private var current: Current? = null

    override val loadedModel: LoadedModel?
        get() = synchronized(lock) { current?.info }

    override fun load(id: ModelId): LoadedModel = synchronized(lock) {
        // A copy, so that a source that changes its own list cannot change the held entry.
        val read = entryFor(id)
        val entry = read.copy(companions = read.companions.toList())
        if (entry.runtime != engine.runtimeName) {
            throw ModelRuntimeException.IncompatibleModel(id, entry.runtime)
        }
        val held = current
        if (held != null && held.entry == entry) {
            // The engine runs on the mapping that was hashed: nothing is read again.
            return@synchronized held.info
        }
        val verified = verify(id, entry.fileName, entry.sizeBytes, entry.sha256)
        var kept = false
        try {
            val companions = verifyCompanions(entry)
            // Release first: two models are never loaded at once.
            release()
            val engineModel =
                try {
                    engine.load(verified.bytes.asReadOnlyBuffer())
                } catch (error: ModelRuntimeException) {
                    throw error
                } catch (error: Exception) {
                    throw ModelRuntimeException.LoadFailed(id, typeOf(error), error)
                }
            val info = LoadedModel(id, entry.sha256, digestOf(entry.companions), entry.version)
            current = Current(info, entry, engineModel, verified, companions)
            kept = true
            info
        } finally {
            if (!kept) {
                closeQuietly(verified.channel)
            }
        }
    }

    override fun <T> withModel(id: ModelId, block: (LoadedModel) -> T): T =
        synchronized(lock) { block(load(id)) }

    override fun companions(id: ModelId): Map<String, ByteBuffer> = synchronized(lock) {
        val held = current
        val mapped =
            if (held != null && held.info.id == id) {
                held.companions
            } else {
                verifyCompanions(entryFor(id))
            }
        mapped.mapValues { it.value.asReadOnlyBuffer() }
    }

    override fun run(model: LoadedModel, inputs: List<Tensor>): List<Tensor> =
        synchronized(lock) {
            val held = current
            if (held == null || held.info !== model) {
                throw ModelRuntimeException.ModelNotLoaded(model.id)
            }
            if (inputs.isEmpty()) {
                throw ModelRuntimeException.BadInput("No input tensor was given.")
            }
            try {
                held.engineModel.run(inputs)
            } catch (error: ModelRuntimeException) {
                throw error
            } catch (error: Exception) {
                throw ModelRuntimeException.RunFailed(model.id, typeOf(error))
            }
        }

    override fun unload() {
        synchronized(lock) { release() }
    }

    private fun entryFor(id: ModelId): ModelEntry {
        val entry =
            try {
                manifest.entry(id)
            } catch (error: Exception) {
                throw ModelRuntimeException.ManifestUnavailable(id, typeOf(error))
            }
        if (entry == null || entry.id != id) {
            throw ModelRuntimeException.NoManifestEntry(id)
        }
        return entry
    }

    /** The state is empty afterwards, also when closing fails. */
    private fun release() {
        val held = current ?: return
        current = null
        try {
            held.engineModel.close()
        } catch (error: Exception) {
            throw ModelRuntimeException.UnloadFailed(held.info.id, error)
        } finally {
            closeQuietly(held.verified.channel)
        }
    }

    /** Verifies every companion of [entry]. A mapping stays valid after its channel closes. */
    private fun verifyCompanions(entry: ModelEntry): Map<String, MappedByteBuffer> =
        entry.companions.associate { companion ->
            val verified =
                verify(
                    entry.id,
                    companion.fileName,
                    companion.sizeBytes,
                    companion.sha256,
                    companion.name,
                )
            closeQuietly(verified.channel)
            companion.name to verified.bytes
        }

    /** One line `name:sha256` for each companion, sorted by name, hashed as UTF-8. */
    private fun digestOf(companions: List<CompanionFile>): Sha256 {
        val text =
            companions
                .sortedBy { it.name }
                .joinToString("") { "${it.name}:${it.sha256.hex}\n" }
        return Sha256.of(ByteBuffer.wrap(text.toByteArray(Charsets.UTF_8)))
    }

    /**
     * Name, presence, size, then hash. Nothing parses the bytes before all four pass. The
     * caller owns the returned channel.
     */
    private fun verify(
        id: ModelId,
        fileName: String,
        sizeBytes: Long,
        sha256: Sha256,
        companion: String? = null,
    ): Verified {
        var channel: FileChannel? = null
        var passed = false
        try {
            val opened = openChannel(plainFile(id, fileName, sizeBytes, companion))
            channel = opened
            if (opened.size() != sizeBytes) {
                throw ModelRuntimeException.SizeMismatch(id, companion)
            }
            if (sizeBytes > Int.MAX_VALUE) {
                throw ModelRuntimeException.LoadFailed(
                    id,
                    "FileTooLargeToMap",
                    companion = companion,
                )
            }
            val bytes = opened.map(FileChannel.MapMode.READ_ONLY, 0, sizeBytes)
            if (hashOf(id, bytes, companion) != sha256) {
                throw ModelRuntimeException.HashMismatch(id, companion)
            }
            passed = true
            return Verified(opened, bytes)
        } catch (error: ModelRuntimeException) {
            throw error
        } catch (error: IOException) {
            throw ModelRuntimeException.LoadFailed(id, typeOf(error), error, companion)
        } catch (error: Exception) {
            throw ModelRuntimeException.LoadFailed(id, typeOf(error), companion = companion)
        } finally {
            if (!passed) {
                channel?.let { closeQuietly(it) }
            }
        }
    }

    /**
     * Hashes a mapping. Reading a mapped file that has shrunk is reported by the JVM as an
     * [InternalError]; only that Error, and only here, becomes a named failure.
     */
    private fun hashOf(id: ModelId, bytes: MappedByteBuffer, companion: String?): Sha256 =
        try {
            faultBeforeHash(bytes.duplicate())
            Sha256.of(bytes)
        } catch (error: InternalError) {
            throw ModelRuntimeException.LoadFailed(id, typeOf(error), companion = companion)
        }

    private fun plainFile(
        id: ModelId,
        fileName: String,
        sizeBytes: Long,
        companion: String?,
    ): File {
        if (fileName.any { it == '/' || it == '\\' } || fileName == "." || fileName == "..") {
            throw ModelRuntimeException.InvalidModelPath(id, companion)
        }
        val folder = modelDirectory.canonicalFile
        val file = File(folder, fileName).canonicalFile
        // A link inside the folder can still lead out of it.
        if (file.parentFile != folder) {
            throw ModelRuntimeException.InvalidModelPath(id, companion)
        }
        if (!file.isFile) {
            throw ModelRuntimeException.ModelFileMissing(id, companion)
        }
        if (file.length() != sizeBytes) {
            throw ModelRuntimeException.SizeMismatch(id, companion)
        }
        return file
    }

    private fun typeOf(error: Throwable): String = error.javaClass.simpleName

    private fun closeQuietly(channel: FileChannel) {
        try {
            channel.close()
        } catch (ignored: IOException) {
            // The channel was only read; there is nothing to lose and nothing to report.
        }
    }
}
