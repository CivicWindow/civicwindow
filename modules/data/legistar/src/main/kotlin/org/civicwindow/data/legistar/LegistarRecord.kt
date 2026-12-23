package org.civicwindow.data.legistar

/**
 * One matter as a civic record, holding only the four fields that real runs showed.
 *
 * Every other property of the civic record schema has no source yet, so this type has no
 * member for it. That includes the official page link: it is absent, not empty and not null.
 */
data class LegistarRecord(
    /** The name from the registry entry, not from the reply. */
    val municipality: String,
    /** The matter ID as text. */
    val sourceId: String,
    /** The address of the record in the API. It is not a public web page. */
    val sourceLink: String,
    /** UTC to the second, read after the reply that held the matter. */
    val retrievedAt: String
)
