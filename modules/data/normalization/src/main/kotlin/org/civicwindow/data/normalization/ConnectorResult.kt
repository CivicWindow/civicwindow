package org.civicwindow.data.normalization

// DRAFT (L330 Phase A). Written, never compiled. No network import.
//
// The input of the normalization step, defined and owned by this module. No connector produces it
// today: the caller fills it from the registry entry, the connector's records and failure, and its
// own clock. See NORMALIZATION_DESIGN.md.

/**
 * One record as a connector hands it on: the fields of the L327 civic record (v0.1). The four
 * required fields are nullable here so that a missing one can be refused by name.
 */
data class ConnectorRecord(
    val municipality: String? = null,
    val sourceId: String? = null,
    val sourceLink: String? = null,
    val retrievedAt: String? = null,
    val officialPageLink: String? = null,
    val contentHash: String? = null,
    val jurisdictionKind: String? = null,
    val bodyName: String? = null,
    val meetingDate: String? = null,
    val itemIdentifier: String? = null,
    val title: String? = null,
    val text: String? = null,
)

/**
 * The end of one retrieval from one source. `sourceKey` is the registry entry's `client` value.
 * `jurisdictionName` checks each record and is not stored. `failureClass` is the connector's, or
 * null when it reported no failure.
 */
data class ConnectorResult(
    val sourceKey: String,
    val jurisdictionName: String,
    val finishedAt: String,
    val records: List<ConnectorRecord>,
    val jurisdictionKind: String? = null,
    val failureClass: String? = null,
)
