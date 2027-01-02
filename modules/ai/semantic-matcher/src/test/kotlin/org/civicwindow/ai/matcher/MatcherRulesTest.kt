package org.civicwindow.ai.matcher

import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNotEquals
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue
import org.civicwindow.ai.runtime.LongTensor
import org.civicwindow.ai.runtime.ModelId
import org.civicwindow.ai.runtime.ModelRuntimeException
import org.civicwindow.contracts.ml.MatcherResult
import org.civicwindow.contracts.ml.ModelPair
import org.civicwindow.contracts.ml.RECORD_ID_MAX_CODE_POINTS
import org.civicwindow.contracts.ml.RecordRef
import org.civicwindow.contracts.ml.ResultStatus
import org.civicwindow.contracts.ml.StoredVector
import org.civicwindow.contracts.ml.VectorDimensionMismatch
import org.civicwindow.contracts.ml.VectorIndex
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** The matcher's rule tests. Thresholds here are TEST values. SUBSTITUTE model and index. */
class MatcherRulesTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val id = ModelId("example-matcher")
    private val interest = InterestInput("interest-example-1", "example interest")
    private val records = listOf("2001", "2002", "2003", "2004", "2005").map(::exampleRecord)
    private val texts = records.map { RecordText(it, "record words") }

    private fun fixture(
        modelText: String = "substitute matcher",
        output: FloatArray = floatArrayOf(1f, 0f),
        reader: MatcherAssetsReader? = null,
        failingIndex: VectorIndex? = null,
        batchSize: Int = DEFAULT_BATCH_SIZE,
        beforeRun: () -> Unit = {},
        unloadFailures: Int = 0,
        nextOutput: () -> FloatArray = { output }
    ): MatcherFixture {
        val tokenizer =
            TextTokenizer { listOf(LongTensor("ids", listOf(1, 1), longArrayOf(1))) }
        return MatcherFixture(
            folder.newFolder(),
            tokenizer = tokenizer,
            reader = reader ?: MatcherAssetsReader { MatcherAssets(tokenizer) },
            failingIndex = failingIndex,
            modelText = modelText,
            output = output,
            batchSize = batchSize,
            beforeRun = beforeRun,
            unloadFailures = unloadFailures,
            nextOutput = nextOutput
        )
    }

    // Ids built from char codes, so that no escape is in the file. U+1F600 is the valid pair
    // 0xD83D 0xDE00 (one code point, two units); U+FF61 is the one unit 0xFF61.
    private val smile = String(charArrayOf(Char(0xD83D), Char(0xDE00)))
    private val fullStop = Char(0xFF61).toString()

    /** The status of a rank call for one stored record with [id], and the model runs made. */
    private fun rankOne(id: String): Pair<ResultStatus, Int> {
        var runs = 0
        val fixture = fixture(beforeRun = { runs++ })
        val record = RecordRef(id)
        fixture.store(record, 0.5)
        return fixture.matcher.rank(interest, listOf(record)).status to runs
    }

    /** The order of two records with equal scores, given as [first] then [second]. */
    private fun tieOrder(first: String, second: String): List<String> {
        val fixture = fixture()
        val refs = listOf(RecordRef(first), RecordRef(second))
        refs.forEach { fixture.store(it, 0.5) }
        val result = fixture.matcher.rank(interest, refs)
        assertEquals(ResultStatus.OK, result.status)
        return checkNotNull(result.matches).map { it.record.id }
    }

    @Test
    fun `each runtime failure has its status`() {
        val table =
            listOf(
                ModelRuntimeException.InvalidModelId("x") to ResultStatus.MODEL_MISSING,
                ModelRuntimeException.ManifestUnavailable(id, "X") to
                    ResultStatus.MODEL_LOAD_FAILED,
                ModelRuntimeException.NoManifestEntry(id) to ResultStatus.MODEL_MISSING,
                ModelRuntimeException.InvalidModelPath(id) to ResultStatus.MODEL_MISSING,
                ModelRuntimeException.ModelFileMissing(id) to ResultStatus.MODEL_MISSING,
                ModelRuntimeException.SizeMismatch(id) to ResultStatus.MODEL_HASH_MISMATCH,
                ModelRuntimeException.HashMismatch(id) to ResultStatus.MODEL_HASH_MISMATCH,
                ModelRuntimeException.IncompatibleModel(id, "other") to
                    ResultStatus.MODEL_INCOMPATIBLE,
                ModelRuntimeException.LoadFailed(id, "X") to ResultStatus.MODEL_LOAD_FAILED,
                ModelRuntimeException.UnloadFailed(id, Exception()) to
                    ResultStatus.MODEL_LOAD_FAILED,
                ModelRuntimeException.ModelNotLoaded(id) to ResultStatus.INFERENCE_FAILED,
                ModelRuntimeException.BadInput("x") to ResultStatus.INPUT_INVALID,
                ModelRuntimeException.RunFailed(id, "X") to ResultStatus.INFERENCE_FAILED
            )

        for ((failure, status) in table) {
            assertEquals(status, statusOf(failure), failure::class.simpleName)
        }
    }

    /**
     * Calls [Ranking.clamped] directly: vectors that a [VectorIndex] accepts give none of
     * these values, so the matcher cannot be used to test the tolerance.
     */
    @Test
    fun `a cosine within the tolerance is written as the bound, and one past it is refused`() {
        assertEquals(1.0, Ranking.clamped(1.0 + 5e-5))
        assertEquals(-1.0, Ranking.clamped(-1.0 - 5e-5))
        assertNull(Ranking.clamped(1.0 + 2e-4))
        assertNull(Ranking.clamped(Double.NaN))
        val scored = listOf(records[0] to checkNotNull(Ranking.clamped(1.0 + 5e-5)))
        assertEquals(1, Ranking.ranked(scored, null).single().rank)
    }

    @Test
    fun `a non-finite output gives inference failed and no matches`() {
        val values = listOf(Float.NaN, Float.POSITIVE_INFINITY, Float.NEGATIVE_INFINITY)
        for (value in values) {
            val broken = fixture(output = floatArrayOf(value, 0f))

            val result = broken.matcher.rank(interest, records)

            assertEquals(ResultStatus.INFERENCE_FAILED, result.status)
            assertNull(result.matches)
        }
    }

    /** No vector is stored here: with one, the score alone would already give this status. */
    @Test
    fun `an all-zero output for the interest gives inference failed and no matches`() {
        for (zero in listOf(0f, -0f)) {
            val fixture = fixture(output = floatArrayOf(zero, 0f))

            val result = fixture.matcher.rank(interest, records)

            assertEquals(ResultStatus.INFERENCE_FAILED, result.status)
            assertNotNull(result.model)
            assertNull(result.matches)
        }
    }

    @Test
    fun `a record with an all-zero output is left out and the other is stored`() {
        var runs = 0
        val fixture =
            fixture(
                nextOutput = {
                    runs++
                    if (runs == 1) floatArrayOf(0f, 0f) else floatArrayOf(1f, 0f)
                }
            )

        val status = fixture.matcher.index(texts.take(2))

        assertEquals(ResultStatus.INFERENCE_FAILED, status)
        assertEquals(2, runs)
        assertEquals(listOf("record-2002"), fixture.index.stored.map { it.record.id })
    }

    @Test
    fun `orders scores that are equal once written by record id`() {
        val fixture = fixture()
        fixture.store(records[1], 0.6400003)
        fixture.store(records[0], 0.6400000)

        val matches = checkNotNull(fixture.matcher.rank(interest, records.take(2)).matches)

        assertEquals(listOf("record-2001", "record-2002"), matches.map { it.record.id })
        assertEquals(listOf(0.64, 0.64), matches.map { it.score })
    }

    @Test
    fun `with a threshold, a match is uncertain exactly when its score is below it`() {
        val reader =
            MatcherAssetsReader {
                MatcherAssets(
                    { listOf(LongTensor("ids", listOf(1, 1), longArrayOf(1))) },
                    0.5
                )
            }
        val fixture = fixture(reader = reader)
        fixture.store(records[0], 0.5)
        fixture.store(records[1], 0.49)

        val matches = checkNotNull(fixture.matcher.rank(interest, records.take(2)).matches)

        assertEquals(listOf(false, true), matches.map { it.uncertain })
    }

    @Test
    fun `two model files give two model identities in the result`() {
        val first = fixture()
        val second = fixture(modelText = "another substitute matcher")

        assertNotEquals(first.modelHash, second.modelHash)
        assertEquals(first.pair, first.matcher.rank(interest, records).model?.pair)
        assertEquals(second.pair, second.matcher.rank(interest, records).model?.pair)
    }

    @Test
    fun `a record without a vector is counted as unranked`() {
        val fixture = fixture()
        fixture.store(records[0], 0.2)

        val result = fixture.matcher.rank(interest, records.take(2))

        assertEquals(1, result.matches?.size)
        assertEquals(1, result.unrankedCount)
    }

    @Test
    fun `a record given twice counts once in the unranked count`() {
        val fixture = fixture()
        fixture.store(records[0], 0.5)
        val twice = records.take(2) + records.take(2)

        val result = fixture.matcher.rank(interest, twice)

        val ids = checkNotNull(result.matches).map { it.record.id }
        assertEquals(listOf("record-2001"), ids)
        assertEquals(1, result.unrankedCount)
    }

    /** The index here is a SUBSTITUTE that gives back every vector it has, asked for or not. */
    @Test
    fun `a vector of a record that was not asked for is not ranked`() {
        val stored = mutableListOf<StoredVector>()
        val index =
            object : VectorIndex {
                override fun vectors(
                    pair: ModelPair,
                    records: List<RecordRef>
                ): List<StoredVector> = stored

                override fun put(vectors: List<StoredVector>) = Unit

                override fun deleteForRecord(record: RecordRef) = Unit

                override fun deleteAll() = Unit
            }
        val fixture = fixture(failingIndex = index)
        records.take(2).forEach {
            stored += StoredVector(it, fixture.pair, floatArrayOf(1f, 0f))
        }

        val result = fixture.matcher.rank(interest, records.take(1))

        val ids = checkNotNull(result.matches).map { it.record.id }
        assertEquals(listOf("record-2001"), ids)
        assertNull(result.unrankedCount)
    }

    /** The cut is by score. A record beyond it is in neither the list nor the count. */
    @Test
    fun `lists the 1000 closest and counts only the records without a vector as unranked`() {
        val fixture = fixture()
        // The higher the number, the closer the record. The farthest are stored first.
        val stored = (1..1002).map { exampleRecord("$it") }
        stored.forEachIndexed { position, record ->
            fixture.store(record, (position + 1) / 2000.0)
        }
        val withoutVector = exampleRecord("5000")

        val result = fixture.matcher.rank(interest, stored + withoutVector)

        val matches = checkNotNull(result.matches)
        assertEquals((1002 downTo 3).map { "record-$it" }, matches.map { it.record.id })
        assertEquals((1..1000).toList(), matches.map { it.rank })
        assertEquals(1, result.unrankedCount)
    }

    /**
     * Proves only that the matcher holds no vector cache: what the index no longer has is
     * not ranked. The cascade of a deleted record belongs to the storage layer.
     */
    @Test
    fun `a record deleted from the index is unranked, and deleting all leaves nothing`() {
        val fixture = fixture()
        fixture.matcher.index(texts.take(2))

        fixture.index.deleteForRecord(records[0])
        val afterOne = fixture.matcher.rank(interest, records.take(2))
        fixture.index.deleteAll()
        val afterAll = fixture.matcher.rank(interest, records.take(2))

        val ids = checkNotNull(afterOne.matches).map { it.record.id }
        assertEquals(listOf("record-2002"), ids)
        assertEquals(1, afterOne.unrankedCount)
        assertEquals(emptyList(), afterAll.matches)
        assertEquals(2, afterAll.unrankedCount)
    }

    @Test
    fun `a dimension mismatch from the index gives index failed`() {
        val index =
            object : VectorIndex {
                override fun vectors(
                    pair: ModelPair,
                    records: List<RecordRef>
                ): List<StoredVector> = throw VectorDimensionMismatch(2, 3)

                override fun put(vectors: List<StoredVector>): Unit =
                    throw VectorDimensionMismatch(2, 3)

                override fun deleteForRecord(record: RecordRef) = Unit

                override fun deleteAll() = Unit
            }
        val fixture = fixture(failingIndex = index)

        val result = fixture.matcher.rank(interest, records)

        assertEquals(ResultStatus.INDEX_FAILED, result.status)
        assertNotNull(result.model)
        assertNull(result.matches)
        assertNull(result.unrankedCount)
        assertEquals(ResultStatus.INDEX_FAILED, fixture.matcher.index(texts.take(1)))
        assertEquals("expected=2 actual=3", VectorDimensionMismatch(2, 3).message)
    }

    @Test
    fun `a load failure thrown by a run gives inference failed and still names the model`() {
        val failing = fixture(beforeRun = { throw ModelRuntimeException.LoadFailed(id, "X") })

        val result = failing.matcher.rank(interest, records)

        assertEquals(ResultStatus.INFERENCE_FAILED, result.status)
        assertNotNull(result.model)
    }

    @Test
    fun `a record that fails to run is left out and the others are stored`() {
        var runs = 0
        val fixture =
            fixture(
                beforeRun = {
                    runs++
                    if (runs == 3) throw ModelRuntimeException.RunFailed(id, "X")
                }
            )

        val status = fixture.matcher.index(texts)
        val result = fixture.matcher.rank(interest, records)

        assertEquals(ResultStatus.INFERENCE_FAILED, status)
        assertEquals(4, fixture.index.stored.size)
        assertEquals(4, result.matches?.size)
        assertEquals(1, result.unrankedCount)
    }

    @Test
    fun `the batch size is 32 by default and a call over the batch size throws`() {
        assertEquals(32, fixture().matcher.batchSize)
        val small = fixture(batchSize = 1)

        assertFailsWith<IllegalArgumentException> { small.matcher.index(texts.take(2)) }
    }

    /** The limit is kept, not split; a full batch holds the model once. */
    @Test
    fun `runs 32 records in one hold of the model and refuses 33 with no run`() {
        val many = (1..33).map { RecordText(exampleRecord("${3000 + it}"), "record words") }
        var runs = 0
        val full = fixture(beforeRun = { runs++ })

        assertEquals(ResultStatus.OK, full.matcher.index(many.take(32)))
        assertEquals(1, full.runtime.withModelCalls)
        assertEquals(32, runs)

        var refusedRuns = 0
        val over = fixture(beforeRun = { refusedRuns++ })
        assertFailsWith<IllegalArgumentException> { over.matcher.index(many) }
        assertEquals(0, over.runtime.withModelCalls)
        assertEquals(0, refusedRuns)
    }

    /** Half-even, from the double's exact binary value. */
    @Test
    fun `rounds half to even and orders scores that are then equal by record id`() {
        assertEquals(0.007812, Ranking.written(0.0078125))
        assertEquals(0.007812, Ranking.written(0.0078125f.toDouble()))

        // Given in the reverse of the tie order; the higher raw score is the later id.
        val scored =
            listOf(
                records[1] to checkNotNull(Ranking.clamped(0.6400004)),
                records[0] to checkNotNull(Ranking.clamped(0.6400001))
            )
        val ranked = Ranking.ranked(scored, null)

        assertEquals(listOf("record-2001", "record-2002"), ranked.map { it.record.id })
        assertEquals(listOf(1, 2), ranked.map { it.rank })
    }

    /** One retry after UnloadFailed, which can succeed. */
    @Test
    fun `a failed unload is retried once and the retry can succeed`() {
        val fixture = fixture(unloadFailures = 1)
        fixture.store(records[0], 0.5)

        val result = fixture.matcher.rank(interest, records.take(1))

        assertEquals(ResultStatus.OK, result.status)
        assertEquals(2, fixture.runtime.withModelCalls)
    }

    /** A second UnloadFailed is model_load_failed, after exactly two attempts. */
    @Test
    fun `a failed unload on the retry too gives model load failed`() {
        val fixture = fixture(unloadFailures = 2)
        fixture.store(records[0], 0.5)

        val result = fixture.matcher.rank(interest, records.take(1))

        assertEquals(ResultStatus.MODEL_LOAD_FAILED, result.status)
        assertNull(result.model)
        assertEquals(2, fixture.runtime.withModelCalls)
    }

    /** Equal scores by UTF-16 code unit. */
    @Test
    fun `orders equal scores by the UTF-16 code units of the record ids`() {
        assertEquals(listOf("B", "a"), tieOrder("a", "B"))
        // 0xD83D is below 0xFF61, so the pair comes first. By code point it would come last.
        // This is also the pass case for unpaired surrogates: a valid pair is not refused.
        assertEquals(listOf(smile, fullStop), tieOrder(fullStop, smile))
    }

    /** L is the schema's 256, and an id outside 1 to L is refused before a run. */
    @Test
    fun `an empty or too long record id gives input invalid before any run`() {
        val refused = ResultStatus.INPUT_INVALID to 0
        assertEquals(256, RECORD_ID_MAX_CODE_POINTS)

        assertEquals(refused, rankOne(""))
        assertEquals(refused, rankOne("x".repeat(RECORD_ID_MAX_CODE_POINTS + 1)))
        assertEquals(ResultStatus.OK, rankOne("x".repeat(RECORD_ID_MAX_CODE_POINTS)).first)
    }

    /** L counts code points, as the schema does, not UTF-16 units. */
    @Test
    fun `the record id limit counts a character outside the BMP as one`() {
        // 256 of them are 512 units and pass; 257 are refused.
        val atLimit = smile.repeat(RECORD_ID_MAX_CODE_POINTS)
        val pastLimit = smile.repeat(RECORD_ID_MAX_CODE_POINTS + 1)

        assertEquals(ResultStatus.OK, rankOne(atLimit).first)
        assertEquals(ResultStatus.INPUT_INVALID to 0, rankOne(pastLimit))
    }

    /** An unpaired surrogate is refused before any run. */
    @Test
    fun `a record id with an unpaired surrogate gives input invalid before any run`() {
        val refused = ResultStatus.INPUT_INVALID to 0

        assertEquals(refused, rankOne(Char(0xD800).toString()))
        assertEquals(refused, rankOne(String(charArrayOf(Char(0xDE00), 'a'))))
    }

    /** index() skips only the record whose id is refused. */
    @Test
    fun `index skips only the records with a refused id`() {
        val fixture = fixture()
        val empty = RecordText(RecordRef(""), "record words")
        val lone = RecordText(RecordRef(Char(0xD800).toString()), "record words")

        val status = fixture.matcher.index(listOf(texts[0], empty, lone, texts[1]))

        assertEquals(ResultStatus.INPUT_INVALID, status)
        val ids = fixture.index.stored.map { it.record.id }
        assertEquals(listOf("record-2001", "record-2002"), ids)
    }

    /** A value class in collections; equal ids are equal, different ids not. */
    @Test
    fun `a record ref is equal by its id in a list, a set and a map`() {
        val one = RecordRef("record-2001")
        val same = RecordRef("record-2001")
        val other = RecordRef("record-2002")

        assertEquals(one, same)
        assertNotEquals(one, other)
        assertTrue(same in listOf(one))
        assertFalse(other in listOf(one))
        assertEquals(setOf(one), setOf(one, same))
        assertEquals(2, setOf(one, same, other).size)
        val byRecord = mapOf(one to "first")
        assertEquals("first", byRecord[same])
        assertNull(byRecord[other])
    }

    /** An ok result with every record ranked has no count; a failure can't hold one. */
    @Test
    fun `a result with every record ranked has no count, and a failed one cannot hold one`() {
        val fixture = fixture()
        records.take(2).forEach { fixture.store(it, 0.5) }

        val result = fixture.matcher.rank(interest, records.take(2))

        assertEquals(ResultStatus.OK, result.status)
        assertNull(result.unrankedCount)
        assertFailsWith<IllegalArgumentException> {
            MatcherResult(ResultStatus.INDEX_FAILED, interest.interestId, unrankedCount = 1)
        }
    }

    /** A status is read only from its exact wire name. */
    @Test
    fun `reads a status from its exact wire name only and refuses any other`() {
        for (status in ResultStatus.values()) {
            assertEquals(status, ResultStatus.fromWire(status.wireName))
        }
        for (unknown in listOf("", "OK", "Ok", "ok ", "unknown_status")) {
            assertFailsWith<IllegalArgumentException> { ResultStatus.fromWire(unknown) }
        }
    }
}
