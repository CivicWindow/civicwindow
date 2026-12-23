package org.civicwindow.ai.runtime

import java.nio.ByteBuffer
import java.security.MessageDigest

/** A SHA-256 value as 64 lowercase hexadecimal characters. */
@JvmInline
value class Sha256(val hex: String) {
    init {
        require(FORM.matches(hex)) { "A SHA-256 is 64 lowercase hexadecimal characters." }
    }

    companion object {
        private val FORM = Regex("[0-9a-f]{64}")

        /**
         * Hashes the bytes from the buffer's position to its limit. The buffer is not moved.
         * A mapped model is read where it is and is not copied into one array.
         */
        fun of(bytes: ByteBuffer): Sha256 {
            val digest = MessageDigest.getInstance("SHA-256")
            digest.update(bytes.duplicate())
            return Sha256(
                digest.digest().joinToString("") {
                    it.toUByte().toString(16).padStart(2, '0')
                },
            )
        }
    }
}
