package org.civicwindow.ai.runtime

import java.io.File
import java.nio.ByteBuffer
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNull
import kotlin.test.assertSame
import kotlin.test.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** Companion files, and wrapped failures. Uses the SUBSTITUTE engine. */
class ModelRuntimeCompanionTest {
    @get:Rule
    val folder = TemporaryFolder()

    private fun bytesOf(buffer: ByteBuffer): ByteArray =
        ByteArray(buffer.remaining()).also { buffer.duplicate().get(it) }

    /** Catches: companions returned without a hash check. */
    @Test
    fun aCompanionWithOneChangedByteIsRefused() {
        val fixture = RuntimeFixture(folder.root)
        fixture.addCompanion()
        overwrite(File(folder.root, "tokenizer.bin"), "jello".toByteArray())

        assertFailsWith<ModelRuntimeException.HashMismatch> {
            fixture.runtime.companions(MODEL_A)
        }
    }

    /** Catches: a refuse-all check, a writable buffer, or loading into the engine. */
    @Test
    fun theRightCompanionIsReturnedReadOnlyAndNothingIsLoaded() {
        val fixture = RuntimeFixture(folder.root)
        fixture.addCompanion()

        val buffer = fixture.runtime.companions(MODEL_A).getValue("tokenizer")

        assertContentEquals("hello".toByteArray(), bytesOf(buffer))
        assertTrue(buffer.isReadOnly)
        assertTrue(fixture.engine.events.isEmpty())
    }

    /** Catches: verifying or mapping the companions again for the loaded model. */
    @Test
    fun companionsOfTheLoadedModelReadNothing() {
        val fixture = RuntimeFixture(folder.root)
        fixture.addCompanion()
        fixture.runtime.load(MODEL_A)
        fixture.reads.clear()

        val buffer = fixture.runtime.companions(MODEL_A).getValue("tokenizer")
        buffer.position(buffer.limit())
        val again = fixture.runtime.companions(MODEL_A).getValue("tokenizer")

        assertTrue(fixture.reads.isEmpty())
        assertContentEquals("hello".toByteArray(), bytesOf(again))
        assertTrue(again.isReadOnly)
    }

    /** Catches: giving the loaded model's companions for any id. */
    @Test
    fun companionsOfAnotherModelAreVerifiedWhileOneIsLoaded() {
        val fixture = RuntimeFixture(folder.root)
        fixture.addCompanion()
        val loaded = fixture.runtime.load(MODEL_B)
        fixture.reads.clear()

        val companions = fixture.runtime.companions(MODEL_A)

        assertEquals(setOf("tokenizer"), companions.keys)
        assertEquals(listOf("tokenizer.bin"), fixture.reads)
        assertSame(loaded, fixture.runtime.loadedModel)
    }

    /** Catches: a digest in list order, or another form of its text. */
    @Test
    fun theDigestSortsByNameNotByListOrder() {
        val fixture = RuntimeFixture(folder.root)
        fixture.addTwoCompanions()

        val model = fixture.runtime.load(MODEL_A)

        assertEquals(Sha256(SHA_TWO_COMPANIONS), model.companionsSha256)
    }

    /** Catches: hashing a lone newline or a placeholder when there are no companions. */
    @Test
    fun noCompanionsGiveTheEmptyDigest() {
        val fixture = RuntimeFixture(folder.root)

        val model = fixture.runtime.load(MODEL_A)

        assertEquals(Sha256(SHA_EMPTY), model.companionsSha256)
    }

    /** Catches: companions not verified at load, or verified after the old model is gone. */
    @Test
    fun aChangedCompanionByteFailsTheLoadAndKeepsTheOldModel() {
        val fixture = RuntimeFixture(folder.root)
        val loaded = fixture.runtime.load(MODEL_B)
        fixture.addCompanion()
        overwrite(File(folder.root, "tokenizer.bin"), "jello".toByteArray())

        val error =
            assertFailsWith<ModelRuntimeException.HashMismatch> { fixture.runtime.load(MODEL_A) }

        assertEquals("tokenizer", error.companion)
        assertSame(loaded, fixture.runtime.loadedModel)
        assertEquals(listOf("load:h"), fixture.engine.events)
    }

    /** Catches: an error that does not say which file failed. */
    @Test
    fun aFileErrorNamesTheCompanionThatFailed() {
        val fixture = RuntimeFixture(folder.root)
        fixture.addCompanion()
        File(folder.root, "tokenizer.bin").delete()

        val missing =
            assertFailsWith<ModelRuntimeException.ModelFileMissing> {
                fixture.runtime.load(MODEL_A)
            }
        File(folder.root, "tokenizer.bin").writeBytes("hell".toByteArray())
        val short =
            assertFailsWith<ModelRuntimeException.SizeMismatch> {
                fixture.runtime.load(MODEL_A)
            }
        overwrite(File(folder.root, "a.bin"), "abd".toByteArray())
        val model =
            assertFailsWith<ModelRuntimeException.HashMismatch> {
                fixture.runtime.load(MODEL_A)
            }

        assertEquals("tokenizer", missing.companion)
        assertEquals("tokenizer", short.companion)
        assertNull(model.companion)
    }

    /** Catches: letting a manifest source's own exception through. */
    @Test
    fun aThrowingManifestSourceIsNamed() {
        val fixture = RuntimeFixture(folder.root)
        fixture.manifestFails = true

        val error =
            assertFailsWith<ModelRuntimeException.ManifestUnavailable> {
                fixture.runtime.load(MODEL_A)
            }

        assertEquals("IllegalStateException", error.causeType)
    }

    /** Catches: catching only IOException while reading. */
    @Test
    fun anotherExceptionWhileReadingIsNamedAndKeepsItsTypeOnly() {
        val fixture = RuntimeFixture(folder.root) { throw SecurityException("private path") }

        val error =
            assertFailsWith<ModelRuntimeException.LoadFailed> { fixture.runtime.load(MODEL_A) }

        assertEquals("SecurityException", error.causeType)
        assertEquals(null, error.cause)
    }
}
