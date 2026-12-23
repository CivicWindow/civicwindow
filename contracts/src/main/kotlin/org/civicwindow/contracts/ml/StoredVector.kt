// DRAFT: not compiled.
package org.civicwindow.contracts.ml

/**
 * A record's vector with the pair of the model that made it. A vector cannot exist without
 * that pair. It is made from a record's title, never from an interest.
 */
class StoredVector(
    val record: RecordRef,
    val pair: ModelPair,
    val vector: FloatArray,
) {
    init {
        require(vector.isNotEmpty()) { "A vector is not empty." }
    }
}
