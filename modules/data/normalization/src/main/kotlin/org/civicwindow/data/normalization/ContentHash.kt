package org.civicwindow.data.normalization

import java.security.MessageDigest

// DRAFT (L330 Phase A). Written, never compiled. No network import.
//
// The content hash computed when a source gives none. It is a hash of selected stored fields, not
// of the source's content (NORMALIZATION_DESIGN.md, open input 1). The test vectors are in
// fixtures/normalization_hash_vectors.json.

/**
 * The bytes that are hashed: municipality, source_id, source_link, item_identifier, title and text,
 * in that order, each present field as `name=<UTF-8 byte length>:<bytes>` and a line feed. An
 * absent field adds nothing, so absent and empty differ.
 */
fun hashPreimage(
    municipality: String,
    sourceId: String,
    sourceLink: String,
    itemIdentifier: String?,
    title: String?,
    text: String?,
): ByteArray {
    val fields = listOf(
        "municipality" to municipality,
        "source_id" to sourceId,
        "source_link" to sourceLink,
        "item_identifier" to itemIdentifier,
        "title" to title,
        "text" to text,
    )
    val preimage = StringBuilder()
    for ((name, value) in fields) {
        if (value != null) {
            val length = value.toByteArray(Charsets.UTF_8).size
            preimage.append(name).append('=').append(length).append(':').append(value).append('\n')
        }
    }
    return preimage.toString().toByteArray(Charsets.UTF_8)
}

/** The SHA-256 of [hashPreimage] as 64 lowercase hexadecimal characters. */
fun contentHashOf(
    municipality: String,
    sourceId: String,
    sourceLink: String,
    itemIdentifier: String?,
    title: String?,
    text: String?,
): String {
    val preimage = hashPreimage(municipality, sourceId, sourceLink, itemIdentifier, title, text)
    return MessageDigest.getInstance("SHA-256")
        .digest(preimage)
        .joinToString("") { "%02x".format(it) }
}
