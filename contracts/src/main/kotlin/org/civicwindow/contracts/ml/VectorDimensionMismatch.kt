// DRAFT: not reviewed yet.
package org.civicwindow.contracts.ml

/**
 * A [VectorIndex] throws this when a stored or queried vector's length differs from the
 * length recorded for its model pair. The message holds only the two numbers, never a
 * vector's values.
 */
class VectorDimensionMismatch(val expected: Int, val actual: Int) :
    Exception("expected=$expected actual=$actual")
