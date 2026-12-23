// DRAFT: not reviewed yet.
package org.civicwindow.contracts.ml

/**
 * What produced a vector or a result: the SHA-256 of the model file and the one over its
 * companion files (tokenizer and parameters). Two vectors are comparable only when both match.
 */
data class ModelPair(val modelSha256: String, val companionsSha256: String) {
    init {
        require(HASH.matches(modelSha256) && HASH.matches(companionsSha256)) {
            "A SHA-256 is 64 lowercase hexadecimal characters."
        }
    }

    private companion object {
        val HASH = Regex("[0-9a-f]{64}")
    }
}
