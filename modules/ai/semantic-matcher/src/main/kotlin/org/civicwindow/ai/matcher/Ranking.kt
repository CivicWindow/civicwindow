package org.civicwindow.ai.matcher

import java.math.BigDecimal
import java.math.RoundingMode
import kotlin.math.sqrt
import org.civicwindow.contracts.ml.MatchResult
import org.civicwindow.contracts.ml.RecordRef
import org.civicwindow.contracts.ml.isUncertain

/** Cosine scores and their order (the ML result contract). */
internal object Ranking {
    private const val WRITTEN_DECIMALS = 6
    private const val CLAMP_TOLERANCE = 1e-4
    private const val MOST_MATCHES = 1000

    /**
     * The number as a result writes it: six decimals, half-even, applied to the double widened
     * from the float32. 0.0078125 is exactly a tie and writes 0.007812.
     */
    fun written(value: Double): Double =
        BigDecimal(value).setScale(WRITTEN_DECIMALS, RoundingMode.HALF_EVEN).toDouble()

    /**
     * The written form of a cosine, or null when it is not finite or past [-1, 1] by more
     * than the tolerance. Within the tolerance it is set to the bound.
     */
    fun clamped(cosine: Double): Double? {
        val limit = 1.0 + CLAMP_TOLERANCE
        return if (cosine.isFinite() && cosine in -limit..limit) {
            written(cosine.coerceIn(-1.0, 1.0))
        } else {
            null
        }
    }

    /** The written score of two vectors, or null when no score can be stated. */
    fun score(first: FloatArray, second: FloatArray): Double? {
        if (first.size != second.size) {
            return null
        }
        var product = 0.0
        var firstSquares = 0.0
        var secondSquares = 0.0
        for (i in first.indices) {
            val a = first[i].toDouble()
            val b = second[i].toDouble()
            product += a * b
            firstSquares += a * a
            secondSquares += b * b
        }
        return clamped(product / (sqrt(firstSquares) * sqrt(secondSquares)))
    }

    /**
     * Highest score first; equal scores by record id in UTF-16 code-unit order
     * (`String.compareTo`), the order of the ML result contract. A deterministic tiebreak
     * only: nothing reads meaning into an id. Ranks start at 1.
     */
    fun ranked(scored: List<Pair<RecordRef, Double>>, threshold: Double?): List<MatchResult> {
        val cut = threshold?.let { written(it) }
        val order =
            Comparator<Pair<RecordRef, Double>> { a, b ->
                val byScore = b.second.compareTo(a.second)
                if (byScore != 0) byScore else a.first.id.compareTo(b.first.id)
            }
        return scored
            .sortedWith(order)
            .take(MOST_MATCHES)
            .mapIndexed { position, (record, score) ->
                val uncertain = cut?.let { isUncertain(score, it) }
                MatchResult(record, score, position + 1, cut, uncertain)
            }
    }
}
