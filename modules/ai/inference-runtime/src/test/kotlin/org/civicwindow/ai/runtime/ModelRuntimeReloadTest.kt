package org.civicwindow.ai.runtime

import java.io.File
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNotSame
import kotlin.test.assertSame
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** Loading one model again, and stale objects. Uses the SUBSTITUTE engine. */
class ModelRuntimeReloadTest {
    @get:Rule
    val folder = TemporaryFolder()

    /** Catches: run() comparing the model's id or hash instead of the object. */
    @Test
    fun anOldObjectIsRefusedAfterTheSameModelIsLoadedAnew() {
        val fixture = RuntimeFixture(folder.root)
        val old = fixture.runtime.load(MODEL_A)
        fixture.runtime.unload()
        val new = fixture.runtime.load(MODEL_A)

        assertNotSame(old, new)
        assertFailsWith<ModelRuntimeException.ModelNotLoaded> {
            fixture.runtime.run(old, fixture.input())
        }
        assertEquals('a'.code, fixture.firstOutput(new))
    }

    /** Catches: comparing the entry by instance, so that an equal one is read again. */
    @Test
    fun anEqualEntryReadsNothing() {
        val fixture = RuntimeFixture(folder.root)
        val first = fixture.runtime.load(MODEL_A)
        fixture.entries[MODEL_A] = fixture.entries.getValue(MODEL_A).copy()

        assertSame(first, fixture.runtime.load(MODEL_A))
        assertEquals(listOf("a.bin"), fixture.reads)
    }

    /** Catches: comparing the id, hash and size only. */
    @Test
    fun aVersionOnlyChangeForcesAFullVerify() {
        val fixture = RuntimeFixture(folder.root)
        val old = fixture.runtime.load(MODEL_A)
        fixture.entries[MODEL_A] = fixture.entries.getValue(MODEL_A).copy(version = "2")

        val new = fixture.runtime.load(MODEL_A)

        assertNotSame(old, new)
        assertEquals("2", new.version)
        assertEquals(listOf("a.bin", "a.bin"), fixture.reads)
    }

    /** Catches: comparing the id, hash and size only. */
    @Test
    fun aFileNameOnlyChangeForcesAFullVerify() {
        val fixture = RuntimeFixture(folder.root)
        val old = fixture.runtime.load(MODEL_A)
        File(folder.root, "a2.bin").writeBytes("abc".toByteArray())
        fixture.entries[MODEL_A] = fixture.entries.getValue(MODEL_A).copy(fileName = "a2.bin")

        val new = fixture.runtime.load(MODEL_A)

        assertNotSame(old, new)
        assertEquals(listOf("a.bin", "a2.bin"), fixture.reads)
    }

    /** Catches: comparing the id, hash and size only. */
    @Test
    fun aCompanionOnlyChangeForcesAFullVerify() {
        val fixture = RuntimeFixture(folder.root)
        val old = fixture.runtime.load(MODEL_A)
        fixture.addCompanion()

        val new = fixture.runtime.load(MODEL_A)

        assertNotSame(old, new)
        assertEquals(listOf("a.bin", "a.bin", "tokenizer.bin"), fixture.reads)
    }

    /** Catches: holding the source's own list, so that a change in place goes unseen. */
    @Test
    fun aListChangedInPlaceIsStillSeen() {
        val fixture = RuntimeFixture(folder.root)
        File(folder.root, "tokenizer.bin").writeBytes("hello".toByteArray())
        val list = mutableListOf<CompanionFile>()
        fixture.entries[MODEL_A] = fixture.entries.getValue(MODEL_A).copy(companions = list)
        val old = fixture.runtime.load(MODEL_A)
        list.add(CompanionFile("tokenizer", "tokenizer.bin", 5, Sha256(SHA_HELLO)))

        assertNotSame(old, fixture.runtime.load(MODEL_A))
    }

    /** Catches: refusing the bucket ids, or a companion file that two entries share. */
    @Test
    fun twoBucketEntriesMayShareACompanionFile() {
        val fixture = RuntimeFixture(folder.root)
        File(folder.root, "shared.bin").writeBytes("hello".toByteArray())
        val shared = listOf(CompanionFile("tokenizer", "shared.bin", 5, Sha256(SHA_HELLO)))
        val small = ModelId("m.p128")
        val large = ModelId("m.p256")
        fixture.add(small, "m.p128.bin", "abc".toByteArray(), SHA_ABC)
        fixture.add(large, "m.p256.bin", "hello".toByteArray(), SHA_HELLO)
        fixture.entries[small] = fixture.entries.getValue(small).copy(companions = shared)
        fixture.entries[large] = fixture.entries.getValue(large).copy(companions = shared)

        val first = fixture.runtime.load(small)
        val second = fixture.runtime.load(large)

        assertEquals(first.companionsSha256, second.companionsSha256)
    }

    /** Catches: reading and hashing again when the entry is unchanged. */
    @Test
    fun theSameModelIsReturnedWithoutASecondRead() {
        val fixture = RuntimeFixture(folder.root)

        val first = fixture.runtime.load(MODEL_A)
        val again = fixture.runtime.load(MODEL_A)

        assertSame(first, again)
        assertEquals(listOf("a.bin"), fixture.reads)
        assertEquals(listOf("load:a"), fixture.engine.events)
    }

    /** Catches: returning the held model because the id alone is the same. */
    @Test
    fun aChangedManifestHashIsVerifiedAndWrongBytesAreRefused() {
        val fixture = RuntimeFixture(folder.root)
        val loaded = fixture.runtime.load(MODEL_A)
        fixture.entries[MODEL_A] =
            fixture.entries.getValue(MODEL_A).copy(sha256 = Sha256(SHA_HELLO))

        assertFailsWith<ModelRuntimeException.HashMismatch> { fixture.runtime.load(MODEL_A) }

        assertEquals(listOf("a.bin", "a.bin"), fixture.reads)
        assertSame(loaded, fixture.runtime.loadedModel)
    }

    /** Catches: leaving the size out of what makes it the same model. */
    @Test
    fun aChangedManifestSizeIsVerifiedAndRefused() {
        val fixture = RuntimeFixture(folder.root)
        fixture.runtime.load(MODEL_A)
        fixture.entries[MODEL_A] = fixture.entries.getValue(MODEL_A).copy(sizeBytes = 4)

        assertFailsWith<ModelRuntimeException.SizeMismatch> { fixture.runtime.load(MODEL_A) }
    }

    /** Catches: keeping the old model after an update under the same id. */
    @Test
    fun anUpdatedModelUnderTheSameIdReplacesTheOldOne() {
        val fixture = RuntimeFixture(folder.root)
        val old = fixture.runtime.load(MODEL_A)
        File(folder.root, "a2.bin").writeBytes("hello".toByteArray())
        fixture.entries[MODEL_A] =
            fixture.entries.getValue(MODEL_A)
                .copy(fileName = "a2.bin", sizeBytes = 5, sha256 = Sha256(SHA_HELLO))

        val new = fixture.runtime.load(MODEL_A)

        assertNotSame(old, new)
        assertEquals(listOf("load:a", "close:a", "load:h"), fixture.engine.events)
    }
}
