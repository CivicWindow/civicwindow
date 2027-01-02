package org.civicwindow.ai.matcher

import kotlin.test.assertEquals
import org.civicwindow.contracts.ml.ModelPair
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** Issue #38's ranked list, run through the real runtime with SUBSTITUTE model and index. */
class SemanticMatcherTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val interest = InterestInput("interest-example-1", "example interest")

    private val records = listOf("2001", "2002", "2003", "2004", "2005").map(::exampleRecord)

    /** Stored out of order, and 2003 before 2002, so a missing sort or tie rule fails. */
    private fun filled(): MatcherFixture {
        val fixture = MatcherFixture(folder.root)
        fixture.store(records[4], -0.07)
        fixture.store(records[2], 0.64)
        fixture.store(records[0], 0.82)
        fixture.store(records[3], 0.11)
        fixture.store(records[1], 0.64)
        return fixture
    }

    /**
     * The committed ml_result example, whitespace removed, with the substitute files'
     * hashes in place.
     */
    private fun example(hash: String) = contractExample("matcher_valid_five_ranked")
        .filterNot { it.isWhitespace() }
        .replace("1".repeat(64), hash)
        .replace("4".repeat(64), NO_COMPANIONS)

    @Test
    fun `ranks five records in score order, as the contract example has them`() {
        val fixture = filled()

        val result = fixture.matcher.rank(interest, records)

        val ids = checkNotNull(result.matches).map { it.record.id.removePrefix("record-") }
        assertEquals(listOf("2001", "2002", "2003", "2004", "2005"), ids)
        assertEquals(example(fixture.modelHash), okJson(result))
    }

    @Test
    fun `a vector made by another model file is not ranked`() {
        val fixture = MatcherFixture(folder.root)
        fixture.store(records[0], 0.2)
        fixture.store(records[1], 0.9, ModelPair("f".repeat(64), NO_COMPANIONS))

        val result = fixture.matcher.rank(interest, records.take(2))

        val ids = checkNotNull(result.matches).map { it.record.id.removePrefix("record-") }
        assertEquals(listOf("2001"), ids)
        assertEquals(1, result.unrankedCount)
    }

    @Test
    fun `a vector from the same model with other companion files is not ranked`() {
        val fixture = MatcherFixture(folder.root)
        fixture.store(records[0], 0.9, ModelPair(fixture.modelHash, "f".repeat(64)))

        val result = fixture.matcher.rank(interest, records.take(1))

        assertEquals(emptyList(), result.matches)
        assertEquals(1, result.unrankedCount)
    }
}
