package org.civicwindow.ai.runtime

/**
 * A named, shaped block of numbers, in row-major order. The element types are the ones this
 * module expects; which ones each runtime needs for these models is not verified and is left to
 * the runtime choice. Arrays are not copied.
 */
sealed class Tensor(val name: String, val shape: List<Int>) {
    protected fun requireSize(size: Int) {
        require(shape.all { it >= 0 }) { "A tensor dimension is negative." }
        val expected = shape.fold(1L) { product, dimension -> product * dimension }
        require(expected == size.toLong()) {
            "The shape holds $expected elements, the data holds $size."
        }
    }
}

class FloatTensor(name: String, shape: List<Int>, val data: FloatArray) : Tensor(name, shape) {
    init {
        requireSize(data.size)
    }
}

class IntTensor(name: String, shape: List<Int>, val data: IntArray) : Tensor(name, shape) {
    init {
        requireSize(data.size)
    }
}

class LongTensor(name: String, shape: List<Int>, val data: LongArray) : Tensor(name, shape) {
    init {
        requireSize(data.size)
    }
}
