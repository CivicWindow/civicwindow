package org.civicwindow.ai.runtime

import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNull
import kotlin.test.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** Ticket cases 1 and 2. Uses the SUBSTITUTE engine: no model runs. */
class ModelRuntimeLoadTest {
    @get:Rule
    val folder = TemporaryFolder()

    @Test
    fun loadsRunsOneInputAndUnloads() {
        val fixture = RuntimeFixture(folder.root)

        val model = fixture.runtime.load(MODEL_A)
        assertEquals(Sha256(SHA_ABC), model.sha256)
        assertEquals('a'.code, fixture.firstOutput(model))

        fixture.runtime.unload()

        assertNull(fixture.runtime.loadedModel)
        assertEquals(0, fixture.engine.open)
        assertEquals(listOf("load:a", "run:a", "close:a"), fixture.engine.events)
        assertFailsWith<ModelRuntimeException.ModelNotLoaded> {
            fixture.runtime.run(model, fixture.input())
        }
    }

    @Test
    fun theEngineGetsTheHashedBytesInAReadOnlyBuffer() {
        val fixture = RuntimeFixture(folder.root)

        fixture.runtime.load(MODEL_B)

        assertContentEquals("hello".toByteArray(), fixture.engine.lastBytes)
        assertTrue(fixture.engine.lastBufferWasReadOnly)
    }

    @Test
    fun secondLoadReleasesTheFirstBeforeLoading() {
        val fixture = RuntimeFixture(folder.root)

        fixture.runtime.load(MODEL_A)
        val second = fixture.runtime.load(MODEL_B)

        assertEquals(listOf("load:a", "close:a", "load:h"), fixture.engine.events)
        assertEquals(1, fixture.engine.mostOpen)
        assertEquals(1, fixture.engine.open)
        assertEquals('h'.code, fixture.firstOutput(second))
    }

    @Test
    fun aStaleModelNeverRunsOnTheModelThatReplacedIt() {
        val fixture = RuntimeFixture(folder.root)

        val first = fixture.runtime.load(MODEL_A)
        fixture.runtime.load(MODEL_B)

        assertFailsWith<ModelRuntimeException.ModelNotLoaded> {
            fixture.runtime.run(first, fixture.input())
        }
        assertEquals(listOf("load:a", "close:a", "load:h"), fixture.engine.events)
    }
}
