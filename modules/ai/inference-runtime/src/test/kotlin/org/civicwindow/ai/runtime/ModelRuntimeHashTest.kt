package org.civicwindow.ai.runtime

import java.io.File
import java.io.FileInputStream
import java.io.IOException
import java.security.MessageDigest
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNull
import kotlin.test.assertSame
import kotlin.test.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** Ticket case 3, on real files and the real hashing. Uses the SUBSTITUTE engine. */
class ModelRuntimeHashTest {
    @get:Rule
    val folder = TemporaryFolder()

    @Test
    fun oneChangedByteIsRefusedAndTheEngineIsNeverCalled() {
        val fixture = RuntimeFixture(folder.root)
        overwrite(File(folder.root, "a.bin"), "abd".toByteArray())

        val error =
            assertFailsWith<ModelRuntimeException.HashMismatch> { fixture.runtime.load(MODEL_A) }

        assertEquals(MODEL_A, error.id)
        assertTrue(fixture.engine.events.isEmpty())
        assertNull(fixture.runtime.loadedModel)
    }

    @Test
    fun theRightHashIsAccepted() {
        val fixture = RuntimeFixture(folder.root)

        fixture.runtime.load(MODEL_A)

        assertEquals(listOf("load:a"), fixture.engine.events)
    }

    @Test
    fun aLargeFileIsHashedToItsEnd() {
        val fixture = RuntimeFixture(folder.root)
        val bytes = ByteArray(200_000) { (it % 251).toByte() }
        val expected =
            MessageDigest.getInstance("SHA-256")
                .digest(bytes)
                .joinToString("") { it.toUByte().toString(16).padStart(2, '0') }
        val id = ModelId("large")
        fixture.add(id, "large.bin", bytes, expected)

        fixture.runtime.load(id)
        fixture.runtime.unload()
        bytes[bytes.lastIndex] = (bytes[bytes.lastIndex] + 1).toByte()
        overwrite(File(folder.root, "large.bin"), bytes)

        assertFailsWith<ModelRuntimeException.HashMismatch> { fixture.runtime.load(id) }
    }

    @Test
    fun aBadFileLeavesTheLoadedModelInPlace() {
        val fixture = RuntimeFixture(folder.root)
        val loaded = fixture.runtime.load(MODEL_A)
        overwrite(File(folder.root, "b.bin"), "jello".toByteArray())

        assertFailsWith<ModelRuntimeException.HashMismatch> { fixture.runtime.load(MODEL_B) }

        assertSame(loaded, fixture.runtime.loadedModel)
        assertEquals(listOf("load:a"), fixture.engine.events)
    }

    @Test
    fun theHashIsCheckedAgainOnALaterLoad() {
        val fixture = RuntimeFixture(folder.root)
        fixture.runtime.load(MODEL_A)
        fixture.runtime.unload()
        overwrite(File(folder.root, "a.bin"), "abd".toByteArray())

        assertFailsWith<ModelRuntimeException.HashMismatch> { fixture.runtime.load(MODEL_A) }
    }

    /** Catches: an I/O error left unwrapped, or the old model released before verification. */
    @Test
    fun anIoErrorFromTheChannelIsNamedAndChangesNothing() {
        val fixture =
            RuntimeFixture(folder.root) { file ->
                if (file.name == "b.bin") throw IOException("substitute")
                FileInputStream(file).channel
            }
        val loaded = fixture.runtime.load(MODEL_A)

        val error =
            assertFailsWith<ModelRuntimeException.LoadFailed> { fixture.runtime.load(MODEL_B) }

        assertTrue(error.cause is IOException)
        assertSame(loaded, fixture.runtime.loadedModel)
        assertEquals(listOf("load:a"), fixture.engine.events)
    }

    /** Catches: an InternalError while hashing left unwrapped, or a release before it. */
    @Test
    fun aFaultWhileHashingIsNamedAndChangesNothing() {
        val fixture = RuntimeFixture(folder.root)
        val loaded = fixture.runtime.load(MODEL_A)
        fixture.faultBeforeHash = { throw InternalError("substitute") }

        val error =
            assertFailsWith<ModelRuntimeException.LoadFailed> { fixture.runtime.load(MODEL_B) }

        assertEquals("InternalError", error.causeType)
        assertNull(error.cause)
        assertSame(loaded, fixture.runtime.loadedModel)
        assertEquals(listOf("load:a"), fixture.engine.events)
    }

    /** Catches: catching Error or Throwable around the hash. */
    @Test
    fun anErrorOtherThanInternalErrorPropagates() {
        val fixture = RuntimeFixture(folder.root)
        val loaded = fixture.runtime.load(MODEL_A)
        fixture.faultBeforeHash = { throw OutOfMemoryError("substitute") }

        assertFailsWith<OutOfMemoryError> { fixture.runtime.load(MODEL_B) }

        assertSame(loaded, fixture.runtime.loadedModel)
        assertEquals(listOf("load:a"), fixture.engine.events)
    }

    /** Catches: a hook that stands in for the hash, so that nothing is compared. */
    @Test
    fun aHookThatDoesNothingStillRefusesWrongBytes() {
        val fixture = RuntimeFixture(folder.root)
        var calls = 0
        fixture.faultBeforeHash = { calls += 1 }
        overwrite(File(folder.root, "a.bin"), "abd".toByteArray())

        assertFailsWith<ModelRuntimeException.HashMismatch> { fixture.runtime.load(MODEL_A) }

        assertEquals(1, calls)
        assertTrue(fixture.engine.events.isEmpty())
    }

    /** Catches: giving the hook the buffer that is then hashed. */
    @Test
    fun aHookCannotMoveWhatIsHashed() {
        val fixture = RuntimeFixture(folder.root)
        fixture.faultBeforeHash = { it.limit(0) }

        fixture.runtime.load(MODEL_A)

        assertContentEquals("abc".toByteArray(), fixture.engine.lastBytes)
    }
}
