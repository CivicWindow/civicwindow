package org.civicwindow.ai.runtime

import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import org.junit.Test

/** What a [ModelEntry] and a [CompanionFile] refuse. */
class ModelEntryTest {
    private fun companion(name: String, fileName: String) =
        CompanionFile(name, fileName, 3, Sha256(SHA_ABC))

    private fun entry(vararg companions: CompanionFile) =
        ModelEntry(MODEL_A, "a.bin", 3, Sha256(SHA_ABC), "r", "1", companions.toList())

    /** Catches: no pattern, or one that lets the digest's separators through. */
    @Test
    fun aBadCompanionNameIsRefused() {
        val bad =
            listOf("", "Tokenizer", "_a", "-a", "a.b", "a:b", "a\n", "a b", "a".repeat(65))
        for (name in bad) {
            assertFailsWith<IllegalArgumentException> { companion(name, "c.bin") }
        }
    }

    /** Catches: a refuse-all check, or a pattern tighter than the rule. */
    @Test
    fun everyAllowedCompanionNameIsAccepted() {
        for (name in listOf("parameters", "0_-z", "a".repeat(64))) {
            assertEquals(name, companion(name, "c.bin").name)
        }
    }

    /** Catches: two companions of one name, of which the reserved one is a case. */
    @Test
    fun twoCompanionsWithOneNameAreRefused() {
        assertFailsWith<IllegalArgumentException> {
            entry(companion("parameters", "p.bin"), companion("parameters", "q.bin"))
        }
    }

    /** Catches: no check of file names between companions. */
    @Test
    fun twoCompanionsWithOneFileNameAreRefused() {
        assertFailsWith<IllegalArgumentException> {
            entry(companion("parameters", "p.bin"), companion("tokenizer", "p.bin"))
        }
    }

    /** Catches: comparing companion file names only among themselves. */
    @Test
    fun aCompanionFileNamedLikeTheModelIsRefused() {
        assertFailsWith<IllegalArgumentException> { entry(companion("tokenizer", "a.bin")) }
    }
}
