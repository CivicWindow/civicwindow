package org.civicwindow.ai.runtime

import java.io.File
import java.io.FileInputStream
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.channels.FileChannel
import java.util.concurrent.TimeUnit

/*
 * Test data. The two expected hashes are published SHA-256 values of "abc" and "hello", written
 * as constants so that the tests do not take the expected value from the code under test.
 */
internal const val SHA_ABC = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
internal const val SHA_HELLO = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"

/* The published SHA-256 of the empty input. */
internal const val SHA_EMPTY = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

/*
 * The SHA-256 of the two lines "parameters:<SHA_ABC>" and "tokenizer:<SHA_HELLO>", each ending
 * in a newline, computed with sha256sum from a file holding that text.
 */
internal const val SHA_TWO_COMPANIONS =
    "2ef18dff5381c4ddd11ffa6414bf3337477f9577f248808cd211d6b1d039f065"

internal val MODEL_A = ModelId("a")
internal val MODEL_B = ModelId("b")

/**
 * Changes a file in place without shortening it. A file that has been mapped cannot be
 * truncated on every system, so the tests never rewrite one with writeBytes.
 */
internal fun overwrite(file: File, bytes: ByteArray) {
    RandomAccessFile(file, "rw").use { it.write(bytes) }
}

/**
 * Waits until [thread] is blocked on a monitor or has ended, and returns which. A thread that
 * is held off by the runtime's lock ends up BLOCKED; one that is not, ends.
 */
internal fun settledState(thread: Thread): Thread.State {
    val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(4)
    while (
        thread.state != Thread.State.BLOCKED &&
        thread.state != Thread.State.TERMINATED &&
        System.nanoTime() < deadline
    ) {
        Thread.sleep(5)
    }
    return thread.state
}

/** Two small model files in [directory], their manifest, and a runtime on the substitute. */
internal class RuntimeFixture(
    val directory: File,
    openChannel: (File) -> FileChannel = { FileInputStream(it).channel },
) {
    val engine = SubstituteEngine()
    val entries = mutableMapOf<ModelId, ModelEntry>()

    /** The names of the files read, in order. */
    val reads = mutableListOf<String>()

    /** When set, the manifest source throws. */
    var manifestFails = false

    /** Called just before each file is hashed. It does nothing unless a test sets it. */
    var faultBeforeHash: (ByteBuffer) -> Unit = {}

    val runtime =
        DefaultModelRuntime(
            { id ->
                check(!manifestFails) { "substitute manifest failure" }
                entries[id]
            },
            directory,
            engine,
            { file ->
                reads.add(file.name)
                openChannel(file)
            },
            { buffer -> faultBeforeHash(buffer) },
        )

    init {
        add(MODEL_A, "a.bin", "abc".toByteArray(), SHA_ABC)
        add(MODEL_B, "b.bin", "hello".toByteArray(), SHA_HELLO)
    }

    fun add(id: ModelId, fileName: String, bytes: ByteArray, sha256: String) {
        File(directory, fileName).writeBytes(bytes)
        entries[id] =
            ModelEntry(
                id = id,
                fileName = fileName,
                sizeBytes = bytes.size.toLong(),
                sha256 = Sha256(sha256),
                runtime = SubstituteEngine.NAME,
                version = "1",
            )
    }

    /** Gives model A one companion file named "tokenizer" holding "hello". */
    fun addCompanion() {
        File(directory, "tokenizer.bin").writeBytes("hello".toByteArray())
        entries[MODEL_A] =
            entries.getValue(MODEL_A).copy(
                companions =
                    listOf(CompanionFile("tokenizer", "tokenizer.bin", 5, Sha256(SHA_HELLO))),
            )
    }

    /** Gives model A two companions, listed in reverse order of their names. */
    fun addTwoCompanions() {
        File(directory, "tokenizer.bin").writeBytes("hello".toByteArray())
        File(directory, "parameters.bin").writeBytes("abc".toByteArray())
        entries[MODEL_A] =
            entries.getValue(MODEL_A).copy(
                companions =
                    listOf(
                        CompanionFile("tokenizer", "tokenizer.bin", 5, Sha256(SHA_HELLO)),
                        CompanionFile("parameters", "parameters.bin", 3, Sha256(SHA_ABC)),
                    ),
            )
    }

    fun input(): List<Tensor> = listOf(IntTensor("input", listOf(1), intArrayOf(7)))

    fun firstOutput(model: LoadedModel): Int =
        (runtime.run(model, input()).single() as IntTensor).data.single()
}
