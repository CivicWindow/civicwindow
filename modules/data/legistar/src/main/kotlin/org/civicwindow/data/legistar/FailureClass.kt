package org.civicwindow.data.legistar

/**
 * A named failure. [code] is the name in the design's error table.
 *
 * [isRetried] is the retry rule: a timeout, a network error, an incomplete reply, HTTP 429
 * and any status of 500 or more are retried. Nothing else is, HTTP 401 and 403 included.
 */
sealed interface FailureClass {
    val code: String
    val isRetried: Boolean
        get() = false

    /** The request timed out. */
    data object Timeout : FailureClass {
        override val code = "timeout"
        override val isRetried = true
    }

    /** The connection failed. */
    data object NetworkError : FailureClass {
        override val code = "network_error"
        override val isRetried = true
    }

    /** The reply was cut short. */
    data object IncompleteResponse : FailureClass {
        override val code = "incomplete_response"
        override val isRetried = true
    }

    /** A status other than 200, named http_ and the status. */
    data class Http(val status: Int) : FailureClass {
        override val code: String
            get() = "http_$status"
        override val isRetried: Boolean
            get() = status == 429 || status >= 500
    }

    /** An address, or a redirect target, that is not HTTPS. */
    data object NotHttps : FailureClass {
        override val code = "not_https"
    }

    /** A body larger than the entry's cap. */
    data object ResponseTooLarge : FailureClass {
        override val code = "response_too_large"
    }

    /** A reply that is not JSON. */
    data object BadData : FailureClass {
        override val code = "bad_data"
    }

    /** Not a list of objects, a page too long, or an ID that is not a positive whole number. */
    data object UnexpectedShape : FailureClass {
        override val code = "unexpected_shape"
    }

    /** A matter without an ID. */
    data object MissingField : FailureClass {
        override val code = "missing_field"
    }

    /** A matter ID seen twice. */
    data object DuplicateIds : FailureClass {
        override val code = "duplicate_ids"
    }

    /** IDs not in ascending order. */
    data object OrderViolation : FailureClass {
        override val code = "order_violation"
    }

    /**
     * An empty list in answer to a probe. The connector makes no probe, so it never returns
     * this: an empty page of matters is not a failure.
     */
    data object EmptyList : FailureClass {
        override val code = "empty_list"
    }

    /** A registry entry that is incomplete or unusable. */
    data object BadEntry : FailureClass {
        override val code = "bad_entry"
    }
}
