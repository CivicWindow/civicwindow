package org.civicwindow.ai.classifier

/** The parts supplied to the classifier that can throw. */
enum class Port { ASSETS_READER, TOKENIZER }

/**
 * A failure of a supplied part. It holds the cause's type only: no message and no cause
 * object, so nothing of a record can travel with it.
 */
data class PortFailure(val port: Port, val causeType: String)

/** Where failures are noted. The default notes nothing. */
fun interface FailureRecorder {
    fun record(failure: PortFailure)
}

/** Carries a [PortFailure] out of a batch. */
internal class PortException(val failure: PortFailure) : Exception()

/**
 * Runs a call into a supplied part. Any exception becomes a [PortException]; a JVM Error is
 * not caught.
 */
internal fun <T> guarded(port: Port, call: () -> T): T =
    try {
        call()
    } catch (error: Exception) {
        if (error is InterruptedException) {
            Thread.currentThread().interrupt()
        }
        throw PortException(PortFailure(port, error.javaClass.simpleName))
    }
