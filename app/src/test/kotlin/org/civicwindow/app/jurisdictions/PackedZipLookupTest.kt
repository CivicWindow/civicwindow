package org.civicwindow.app.jurisdictions

import kotlin.test.assertEquals
import kotlin.test.assertNotNull
import kotlinx.coroutines.test.runTest
import org.civicwindow.data.localstorage.readZipLookup
import org.junit.Test

/** Data's packed lookup file, as `app` reads it. */
class PackedZipLookupTest {
    @Test
    fun `reads the packed file with its eleven places`() {
        assertEquals(11, readZipLookup().places.size)
    }

    @Test
    fun `gives the three texts of the packed file word for word`() = runTest {
        val file = readZipLookup()

        val texts = assertNotNull(loadZipLookup().texts)

        assertEquals(file.limits, texts.limits)
        assertEquals(file.notice, texts.notice)
        assertEquals(file.credits, texts.credits)
    }
}
