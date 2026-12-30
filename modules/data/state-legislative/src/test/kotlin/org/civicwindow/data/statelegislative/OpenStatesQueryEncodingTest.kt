package org.civicwindow.data.statelegislative

import kotlin.coroutines.Continuation
import kotlin.coroutines.EmptyCoroutineContext
import kotlin.coroutines.startCoroutine
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

// Pins the address text the client asks for, so a change to encode() can be shown to keep it.
// Uses JUnit and the standard library only.

private const val HEAD = "https://v3.openstates.org/bills?jurisdiction="
private const val TAIL = "&session=s&page=1&per_page=5"
private const val CLOCK = "2026-12-01T10:00:00Z"
private const val NO_BILLS = """{"results":[],"pagination":{"max_page":1}}"""

private class RecordingTransport : HttpTransport {
    val urls = mutableListOf<String>()

    override suspend fun send(request: HttpRequest): HttpReply {
        urls.add(request.url)
        return HttpReply(200, NO_BILLS.toByteArray(Charsets.UTF_8))
    }
}

/** Runs a block that never suspends, with the standard library only. */
private fun <T> runNow(block: suspend () -> T): T {
    var outcome: Result<T>? = null
    block.startCoroutine(Continuation(EmptyCoroutineContext) { outcome = it })
    return outcome!!.getOrThrow()
}

/** The one address asked for a jurisdiction and session. */
private fun address(jurisdiction: String, session: String = "s"): String {
    val transport = RecordingTransport()
    val entry = OpenStatesEntry("Synthetic State", jurisdiction, session, 5)
    val client = OpenStatesClient(entry, { "placeholder-for-tests-only" }, transport, { CLOCK })
    val result = runNow { client.collect(5) }
    assertNull(result.failureClass)
    return transport.urls.single()
}

class OpenStatesQueryEncodingTest {
    @Test
    fun aSpaceIsPercentTwentyNotPlus() {
        assertEquals(
            HEAD + "New%20York&session=2025%202026&page=1&per_page=5",
            address("New York", "2025 2026")
        )
    }

    @Test
    fun reservedCharactersAreEncodedAndCannotAddAParameter() {
        val reserved = ":/?#[]@!\$&'()+,;=%"
        val encoded = "%3A%2F%3F%23%5B%5D%40%21%24%26%27%28%29%2B%2C%3B%3D%25"
        assertEquals(HEAD + "a" + encoded + TAIL, address("a$reserved"))
        assertEquals(HEAD + "a%26apikey%3Dx" + TAIL, address("a&apikey=x"))
    }

    /** Java's text, not the model's: Python's `quote` keeps `~` and writes `*` as `%2A`. */
    @Test
    fun tildeAndStarAreAsJavaWritesThem() {
        assertEquals(HEAD + "a%7Eb*c-d.e_f" + TAIL, address("a~b*c-d.e_f"))
    }

    @Test
    fun nonAsciiNamesAreUtf8Escapes() {
        val cases = listOf(
            "Qu" + 0xE9.toChar() + "bec" to "Qu%C3%A9bec",
            "Do" + 0xF1.toChar() + "a Ana" to "Do%C3%B1a%20Ana",
            "Hawai" + 0x2BB.toChar() + "i" to "Hawai%CA%BBi",
            "" + 0x65E5.toChar() + 0x672C.toChar() to "%E6%97%A5%E6%9C%AC",
            "a" + String(Character.toChars(0x1F600)) to "a%F0%9F%98%80"
        )
        for ((name, encoded) in cases) {
            assertEquals(HEAD + encoded + TAIL, address(name))
        }
    }
}
