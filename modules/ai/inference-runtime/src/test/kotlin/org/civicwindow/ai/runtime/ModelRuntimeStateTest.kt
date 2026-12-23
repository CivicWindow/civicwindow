package org.civicwindow.ai.runtime

import java.io.File
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertSame
import kotlin.test.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** The other states and failures. Uses the SUBSTITUTE engine. */
class ModelRuntimeStateTest {
    @get:Rule
    val folder = TemporaryFolder()

    @Test
    fun loadingTheLoadedModelAgainDoesNothing() {
        val fixture = RuntimeFixture(folder.root)

        val first = fixture.runtime.load(MODEL_A)
        val again = fixture.runtime.load(MODEL_A)

        assertSame(first, again)
        assertEquals(listOf("load:a"), fixture.engine.events)
    }

    @Test
    fun unloadingTwiceClosesOnce() {
        val fixture = RuntimeFixture(folder.root)
        fixture.runtime.load(MODEL_A)

        fixture.runtime.unload()
        fixture.runtime.unload()

        assertEquals(listOf("load:a", "close:a"), fixture.engine.events)
    }

    @Test
    fun aFailedEngineLoadLeavesNothingLoaded() {
        val fixture = RuntimeFixture(folder.root)
        fixture.runtime.load(MODEL_A)
        fixture.engine.failNextLoad = true

        assertFailsWith<ModelRuntimeException.LoadFailed> { fixture.runtime.load(MODEL_B) }

        assertNull(fixture.runtime.loadedModel)
        assertEquals(0, fixture.engine.open)
    }

    @Test
    fun aFailedCloseStopsTheNextLoad() {
        val fixture = RuntimeFixture(folder.root)
        fixture.runtime.load(MODEL_A)
        fixture.engine.failNextClose = true

        assertFailsWith<ModelRuntimeException.UnloadFailed> { fixture.runtime.load(MODEL_B) }

        assertNull(fixture.runtime.loadedModel)
        assertEquals(listOf("load:a", "close:a"), fixture.engine.events)
    }

    @Test
    fun eachRefusalHasItsOwnNameAndNeverReachesTheEngine() {
        val fixture = RuntimeFixture(folder.root)
        val a = fixture.entries.getValue(MODEL_A)

        assertFailsWith<ModelRuntimeException.NoManifestEntry> {
            fixture.runtime.load(ModelId("unknown"))
        }
        fixture.entries[MODEL_A] = a.copy(runtime = "another")
        assertFailsWith<ModelRuntimeException.IncompatibleModel> {
            fixture.runtime.load(MODEL_A)
        }
        fixture.entries[MODEL_A] = a.copy(sizeBytes = 4)
        assertFailsWith<ModelRuntimeException.SizeMismatch> { fixture.runtime.load(MODEL_A) }
        fixture.entries[MODEL_A] = a.copy(fileName = "none.bin")
        assertFailsWith<ModelRuntimeException.ModelFileMissing> {
            fixture.runtime.load(MODEL_A)
        }
        assertTrue(fixture.engine.events.isEmpty())
    }

    @Test
    fun aPathOutsideTheModelFolderIsRefused() {
        val models = folder.newFolder("models")
        val fixture = RuntimeFixture(models)
        File(folder.root, "outside.bin").writeBytes("abc".toByteArray())
        fixture.entries[MODEL_A] =
            fixture.entries.getValue(MODEL_A).copy(fileName = "../outside.bin")

        assertFailsWith<ModelRuntimeException.InvalidModelPath> {
            fixture.runtime.load(MODEL_A)
        }
        assertTrue(fixture.engine.events.isEmpty())
    }

    @Test
    fun runErrorsDoNotCarryTheEngineMessage() {
        val fixture = RuntimeFixture(folder.root)
        val model = fixture.runtime.load(MODEL_A)
        fixture.engine.failRunWith = "private interest text"

        val error =
            assertFailsWith<ModelRuntimeException.RunFailed> {
                fixture.runtime.run(model, fixture.input())
            }

        assertFalse(error.message.orEmpty().contains("private"))
        assertNull(error.cause)
    }

    @Test
    fun anEmptyInputListIsRefused() {
        val fixture = RuntimeFixture(folder.root)
        val model = fixture.runtime.load(MODEL_A)

        assertFailsWith<ModelRuntimeException.BadInput> {
            fixture.runtime.run(model, emptyList())
        }
    }

    @Test
    fun anEnginesBadInputKeepsItsNameAndTheModelStaysLoaded() {
        val fixture = RuntimeFixture(folder.root)
        val model = fixture.runtime.load(MODEL_A)
        fixture.engine.refuseInput = true

        assertFailsWith<ModelRuntimeException.BadInput> {
            fixture.runtime.run(model, fixture.input())
        }

        assertSame(model, fixture.runtime.loadedModel)
        assertEquals(listOf("load:a", "run:a"), fixture.engine.events)
    }

    @Test
    fun aSecondLoadWaitsWhileTheFirstIsLoading() {
        val fixture = RuntimeFixture(folder.root)
        fixture.engine.holdModel = 'a'

        val first = thread { fixture.runtime.load(MODEL_A) }
        assertTrue(fixture.engine.loadEntered.await(5, TimeUnit.SECONDS))
        val second = thread { fixture.runtime.load(MODEL_B) }
        val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(4)
        while (
            second.state != Thread.State.BLOCKED &&
            second.state != Thread.State.TERMINATED &&
            System.nanoTime() < deadline
        ) {
            Thread.sleep(5)
        }

        assertEquals(Thread.State.BLOCKED, second.state)
        assertEquals(listOf("load:a"), fixture.engine.events)

        fixture.engine.releaseLoad.countDown()
        first.join(5_000)
        second.join(5_000)

        assertEquals(listOf("load:a", "close:a", "load:h"), fixture.engine.events)
        assertEquals(1, fixture.engine.mostOpen)
    }
}
