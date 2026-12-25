package org.civicwindow.data.statelegislative

// Not compiled by any role build until BLD-1 and this module's build file are both merged.
// No network import.
//
// The failure classes, the same names as open_states_model.py. An error's message is its class
// name only: no key, address, header or reply text ever enters it.

object FailureClass {
    const val NO_KEY = "no_key"
    const val REDIRECT_REFUSED = "redirect_refused"
    const val NETWORK_ERROR = "network_error"
    const val BAD_DATA = "bad_data"
    const val UNEXPECTED_SHAPE = "unexpected_shape"
    const val MISSING_FIELD = "missing_field"
    const val DUPLICATE_IDS = "duplicate_ids"

    /**
     * An id with whitespace, or an identifier with whitespace other than single inner spaces;
     * never stripped.
     */
    const val IDENTIFIER_WHITESPACE = "identifier_whitespace"

    /** OP-1 (CONNECTOR_DESIGN.md): a title the L327 pattern refuses; never repaired. */
    const val TITLE_SHAPE = "title_shape"

    /** WAITS input 48: the bulk column map is empty until L325 reads the CSV headers. */
    const val BULK_UNMAPPED = "bulk_unmapped"
    const val BAD_ENTRY = "bad_entry"

    const val LIMITED_STATUS = 429

    fun http(status: Int): String = "http_$status"
}

/** A failure the rules name. The message is the class name and nothing else. */
class OpenStatesException(val failureClass: String) : Exception(failureClass)

/** Thrown by a transport when no reply arrived. The connector never reads its message. */
class TransportException : Exception("transport")
