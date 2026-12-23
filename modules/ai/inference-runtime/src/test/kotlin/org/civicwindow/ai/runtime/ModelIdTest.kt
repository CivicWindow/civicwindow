package org.civicwindow.ai.runtime

import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import org.junit.Test

/** The names a [ModelId] refuses. */
class ModelIdTest {
    @Test
    fun aBlankNameIsRefused() {
        for (name in listOf("", " ", " \t\n")) {
            assertFailsWith<ModelRuntimeException.InvalidModelId> { ModelId(name) }
        }
    }

    @Test
    fun aNameOverTheMaximumLengthIsRefused() {
        assertFailsWith<ModelRuntimeException.InvalidModelId> { ModelId("a".repeat(129)) }
    }

    @Test
    fun aNameOfTheMaximumLengthIsAccepted() {
        val name = "a".repeat(128)

        assertEquals(name, ModelId(name).value)
    }

    @Test
    fun aCharacterOutsideTheAllowedSetIsRefused() {
        for (name in listOf("a b", "a/b", "a\\b", "a:b", "é", "a\n")) {
            assertFailsWith<ModelRuntimeException.InvalidModelId> { ModelId(name) }
        }
    }

    @Test
    fun everyAllowedKindOfCharacterIsAccepted() {
        assertEquals("Az0._-", ModelId("Az0._-").value)
    }
}
