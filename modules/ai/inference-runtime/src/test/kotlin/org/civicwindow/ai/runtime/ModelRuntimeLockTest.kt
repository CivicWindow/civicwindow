package org.civicwindow.ai.runtime

import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread
import kotlin.test.assertEquals
import kotlin.test.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/**
 * The one lock, with threads held inside the SUBSTITUTE engine. A held-off thread is BLOCKED on
 * the monitor. The load against load case is in [ModelRuntimeStateTest].
 */
class ModelRuntimeLockTest {
    @get:Rule
    val folder = TemporaryFolder()

    /** Catches: no lock in run(), or no lock in unload(). */
    @Test
    fun unloadAndLoadWaitWhileARunIsInProgress() {
        val fixture = RuntimeFixture(folder.root)
        val model = fixture.runtime.load(MODEL_A)
        fixture.engine.holdRun = true

        val running = thread { fixture.runtime.run(model, fixture.input()) }
        assertTrue(fixture.engine.runEntered.await(5, TimeUnit.SECONDS))
        val unloading = thread { fixture.runtime.unload() }
        assertEquals(Thread.State.BLOCKED, settledState(unloading))
        val loading = thread { fixture.runtime.load(MODEL_B) }
        assertEquals(Thread.State.BLOCKED, settledState(loading))
        assertEquals(listOf("load:a", "run:a"), fixture.engine.events)

        fixture.engine.releaseRun.countDown()
        running.join(5_000)
        unloading.join(5_000)
        loading.join(5_000)

        assertEquals(1, fixture.engine.mostOpen)
        assertTrue("close:a" in fixture.engine.events)
    }

    /** Catches: companions() taking no lock. */
    @Test
    fun companionsWaitsWhileARunIsInProgress() {
        val fixture = RuntimeFixture(folder.root)
        fixture.addCompanion()
        val model = fixture.runtime.load(MODEL_A)
        fixture.engine.holdRun = true

        val running = thread { fixture.runtime.run(model, fixture.input()) }
        assertTrue(fixture.engine.runEntered.await(5, TimeUnit.SECONDS))
        val asking = thread { fixture.runtime.companions(MODEL_A) }
        assertEquals(Thread.State.BLOCKED, settledState(asking))

        fixture.engine.releaseRun.countDown()
        running.join(5_000)
        asking.join(5_000)

        assertEquals(Thread.State.TERMINATED, asking.state)
    }

    /** Catches: withModel loading and then running its block outside the lock. */
    @Test
    fun anotherCallersLoadWaitsForTheWholeWithModelBlock() {
        val fixture = RuntimeFixture(folder.root)
        val entered = CountDownLatch(1)
        val finish = CountDownLatch(1)
        var output = 0

        val batch =
            thread {
                fixture.runtime.withModel(MODEL_A) { model ->
                    entered.countDown()
                    finish.await(10, TimeUnit.SECONDS)
                    output = fixture.firstOutput(model)
                }
            }
        assertTrue(entered.await(5, TimeUnit.SECONDS))
        val other = thread { fixture.runtime.load(MODEL_B) }
        assertEquals(Thread.State.BLOCKED, settledState(other))
        assertEquals(listOf("load:a"), fixture.engine.events)

        finish.countDown()
        batch.join(5_000)
        other.join(5_000)

        assertEquals('a'.code, output)
        assertEquals(listOf("load:a", "run:a", "close:a", "load:h"), fixture.engine.events)
    }
}
