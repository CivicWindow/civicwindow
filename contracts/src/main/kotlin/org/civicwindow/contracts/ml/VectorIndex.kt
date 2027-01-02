package org.civicwindow.contracts.ml

/**
 * The local store of record vectors. The storage layer is to implement it; the semantic
 * matcher is its writer and reader.
 *
 * - A vector is stored with the pair of the model that made it, and is returned only for that
 *   pair. Vectors of different pairs are never mixed.
 * - A vector is deleted with its record. That cascade is the store's. The matcher must not
 *   assume that a vector outlives its record.
 * - A record id names one version of a record, with one fixed title and text ([RecordRef]). A
 *   changed title or text comes under a new id, so a stored vector always belongs to the title
 *   and text its id names.
 * - **Interest vectors are never stored.** The matcher embeds the interest each time.
 *
 * Calls block, so callers must not call from the main thread.
 */
interface VectorIndex {
    /**
     * The stored vectors of [records] made by [pair], and no others. A record without one is
     * left out. There is no call that returns vectors without naming a pair.
     *
     * Each record is returned at most once, even if it was asked for twice. No order is
     * promised.
     *
     * @throws VectorDimensionMismatch when a stored vector's length differs from the length
     *   recorded for [pair].
     */
    fun vectors(pair: ModelPair, records: List<RecordRef>): List<StoredVector>

    /**
     * Stores vectors, each under its own pair. All of them are stored or, when this throws,
     * none.
     *
     * - An empty list changes nothing and does not throw.
     * - A vector for a record and pair already stored replaces the stored one. If [vectors]
     *   holds the same record and pair more than once, the last one is stored.
     * - Every vector in [vectors] is checked, also one that a later one would replace. So a bad
     *   earlier duplicate fails the whole call.
     * - The first vector stored for a pair sets that pair's length. While none is stored for
     *   the pair, there is no length to compare with.
     * - A record can be deleted while its vector is being made. It is then no longer in the
     *   record store, and the call is refused. The caller reads the current records again
     *   before it retries.
     *
     * A vector is made from the record's title only. The refusal of a record with neither a
     * title nor text is the store's own check: it does not allow a vector made from a text, and
     * the store cannot see what a vector was made from.
     *
     * @throws IllegalArgumentException when a record is not in the record store, or has neither
     *   a title nor text there, or when a vector has a non-finite value or only zeros. Nothing
     *   is written. [StoredVector] itself refuses only an empty vector.
     * @throws VectorDimensionMismatch when a vector's length differs from the length recorded
     *   for its pair. Nothing is written.
     */
    fun put(vectors: List<StoredVector>)

    /**
     * Deletes every vector of [record], under every pair. A record that the store does not
     * hold, or that has no vector, changes nothing, and the call does not throw.
     */
    fun deleteForRecord(record: RecordRef)

    /**
     * Deletes every vector, under every pair, and leaves the records. It serves "delete my
     * data".
     */
    fun deleteAll()
}
